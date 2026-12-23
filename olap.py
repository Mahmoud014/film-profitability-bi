"""Analyse OLAP : définition du cube, et moteur de calcul pandas (roll-up, drill-down, slice, dice)."""
import pandas as pd

import db

# Le « cube » : la table de faits jointe à ses six dimensions
REQUETE_CUBE = """
SELECT d.decennie::text                              AS decennie,
       d.annee::text                                 AS annee,
       d.annee || '-T' || d.trimestre                AS trimestre,
       to_char(d.date_complete, 'YYYY-MM')           AS mois,
       to_char(d.date_complete, 'MM') || ' ' || d.nom_mois AS mois_sortie,
       g.famille, g.genre, c.public_vise, c.certificat, p.continent, p.pays, l.langue,
       b.tranche                                     AS tranche_budget,
       f.film_id, f.titre, f.nb_films, f.budget_usd, f.recettes_usd, f.benefice_usd,
       f.duree_min, f.nb_nominations, f.nb_oscars
FROM fait_film f
JOIN dim_date       d ON d.id_date       = f.id_date
JOIN dim_genre      g ON g.id_genre      = f.id_genre
JOIN dim_certificat c ON c.id_certificat = f.id_certificat
JOIN dim_pays       p ON p.id_pays       = f.id_pays
JOIN dim_langue     l ON l.id_langue     = f.id_langue
JOIN dim_budget     b ON b.id_budget     = f.id_budget
ORDER BY f.film_id
"""

# Hiérarchies, du niveau le plus agrégé au plus détaillé
HIERARCHIES = {
    "Date de sortie": ["decennie", "annee", "trimestre", "mois"],
    "Genre": ["famille", "genre"],
    "Pays": ["continent", "pays"],
    "Public": ["public_vise", "certificat"],
    "Langue": ["langue"],
    "Budget": ["tranche_budget"],
    "Saisonnalité": ["mois_sortie"],
}
LIBELLES = {"decennie": "Décennie", "annee": "Année", "trimestre": "Trimestre", "mois": "Mois",
            "famille": "Famille de genres", "genre": "Genre", "continent": "Continent", "pays": "Pays",
            "public_vise": "Public visé", "certificat": "Certificat", "langue": "Langue",
            "tranche_budget": "Tranche de budget", "mois_sortie": "Mois de sortie (toutes années)"}

# Mesure affichée -> (colonne, agrégation)
MESURES = {
    "Nombre de films": ("nb_films", "sum"),
    "Recettes totales (M$)": ("recettes_m", "sum"),
    "Recettes moyennes par film (M$)": ("recettes_m", "mean"),
    "Budget total (M$)": ("budget_m", "sum"),
    "Bénéfice total (M$)": ("benefice_m", "sum"),
    "Bénéfice moyen par film (M$)": ("benefice_m", "mean"),
    "Oscars gagnés": ("nb_oscars", "sum"),
    "Nominations aux Oscars": ("nb_nominations", "sum"),
    "Durée moyenne (min)": ("duree_min", "mean"),
}


def charger_cube(cfg):
    """Lit le cube dans PostgreSQL et ajoute les montants en millions de dollars."""
    df = db.lire_sql(cfg, REQUETE_CUBE)
    for col in ("nb_films", "budget_usd", "recettes_usd", "benefice_usd", "duree_min", "nb_nominations", "nb_oscars"):
        df[col] = pd.to_numeric(df[col]).astype(float)      # None devient NaN, ignoré par les calculs
    for col in ("budget", "recettes", "benefice"):
        df[col + "_m"] = df[col + "_usd"] / 1e6
    return df


# ====================================================================== OPÉRATIONS OLAP
def rollup(hierarchie, position):
    """ROLL-UP : remonter d'un niveau (moins de détail)."""
    return max(position - 1, 0)


def drilldown(hierarchie, position):
    """DRILL-DOWN : descendre d'un niveau (plus de détail)."""
    return min(position + 1, len(HIERARCHIES[hierarchie]) - 1)


def chemin(hierarchie, position):
    """Niveaux affichés, du sommet jusqu'à la position : ['decennie', 'annee'] par exemple."""
    return HIERARCHIES[hierarchie][:position + 1]


def slice_(df, niveau, valeur):
    """SLICE : fixer UNE valeur sur UNE dimension."""
    return df[df[niveau] == valeur]


def dice(df, criteres):
    """DICE : garder un sous-ensemble de valeurs sur PLUSIEURS dimensions."""
    for niveau, valeurs in criteres.items():
        if valeurs:
            df = df[df[niveau].isin(valeurs)]
    return df


def _agreger(objet, agregation):
    # min_count=1 : la somme de valeurs toutes inconnues reste inconnue, elle ne vaut pas 0
    return objet.sum(min_count=1) if agregation == "sum" else objet.mean()


def tableau_croise(df, mesure, lignes, colonne=None):
    """Tableau croisé : mesure par niveaux de ligne (et de colonne), avec totaux."""
    col, agregation = MESURES[mesure]
    total_lignes = _agreger(df.groupby(lignes)[col], agregation)
    total = _agreger(df[col], agregation)
    if colonne is None:
        return assembler(mesure, total_lignes, total)
    grille = _agreger(df.groupby(lignes + [colonne])[col], agregation).unstack(colonne)
    total_colonnes = _agreger(df.groupby(colonne)[col], agregation)
    return assembler(mesure, total_lignes, total, grille, total_colonnes)


def assembler(mesure, total_lignes, total, grille=None, total_colonnes=None):
    """Met en forme le résultat (commun aux moteurs pandas et Atoti)."""
    if grille is None:
        table = total_lignes.to_frame(mesure)
        pied = {mesure: total}
    else:
        table = grille.copy()
        table["Total"] = total_lignes
        pied = {**total_colonnes.to_dict(), "Total": total}
    table.columns = [str(c) for c in table.columns]
    niveaux = list(table.index.names)
    table = table.reset_index()
    ligne_total = {n: "" for n in niveaux}
    ligne_total[niveaux[0]] = "Total"
    ligne_total.update({str(k): v for k, v in pied.items()})
    table = pd.concat([table, pd.DataFrame([ligne_total])], ignore_index=True)
    return table.rename(columns=LIBELLES).round(1)
