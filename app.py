"""Interface Streamlit : le décideur pilote tout le processus BI sans écrire de code.
Lancement :  streamlit run app.py
Ce fichier ne contient que l'affichage ; la logique est dans db.py, etl.py, olap.py, olap_atoti.py, ml.py."""
import io
import os

import pandas as pd
import streamlit as st

import db
import etl
import graphiques
import ml
import olap

st.set_page_config(page_title="BI Cinéma", page_icon="🎬", layout="wide")
DOSSIER_DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

# ---------------------------------------------------------------- mémoire de la session
etat = st.session_state
etat.setdefault("cfg", dict(db.CONFIG_DEFAUT))
etat.setdefault("dossier", DOSSIER_DATA)
etat.setdefault("version", 0)         # augmente après chaque ETL pour rafraîchir les données
etat.setdefault("journal", [])
etat.setdefault("position", 0)        # niveau courant dans la hiérarchie OLAP


# ---------------------------------------------------------------- fonctions communes
@st.cache_data(show_spinner="Lecture de l'entrepôt...")
def cube_en_cache(cfg, version):
    return olap.charger_cube(dict(cfg))


@st.cache_data(show_spinner="Lecture du fichier...")
def apercu_en_cache(dossier, fichier, modifie_le):
    return etl.apercu(dossier, fichier)


@st.cache_resource(show_spinner="Démarrage d'Atoti (jusqu'à une minute)...")
def atoti_en_cache(cfg, version):
    from olap_atoti import MoteurAtoti
    return MoteurAtoti(olap.charger_cube(dict(cfg)))


def cle_cfg():
    return tuple(sorted(etat.cfg.items()))


def obtenir_cube():
    """Retourne le cube, ou affiche un message clair et arrête la page."""
    try:
        df = cube_en_cache(cle_cfg(), etat.version)
    except Exception:
        ok, message = db.tester_connexion(etat.cfg)
        st.error("L'entrepôt n'est pas encore créé : lancez l'ETL (page 3)." if ok else message)
        st.stop()
    if df.empty:
        st.warning("L'entrepôt est vide : lancez l'ETL (page 3).")
        st.stop()
    return df


def nombre(v, decimales=0):
    return f"{v:,.{decimales}f}".replace(",", " ").replace(".", ",")


def afficher_indicateurs(df):
    connus = df.dropna(subset=["benefice_m"])
    c = st.columns(5)
    c[0].metric("Films", nombre(len(df)))
    c[1].metric("Recettes", nombre(df["recettes_m"].sum() / 1000, 1) + " Md$")
    c[2].metric("Budget", nombre(df["budget_m"].sum() / 1000, 1) + " Md$")
    budget = connus["budget_m"].sum()
    c[3].metric("Recettes pour 1 $ investi", nombre(connus["recettes_m"].sum() / budget, 2) + " $" if budget else "-")
    c[4].metric("Oscars", nombre(df["nb_oscars"].sum()))


def boutons_export(df, nom):
    excel = io.BytesIO()
    df.to_excel(excel, index=False)
    a, b, _ = st.columns([1, 1, 4])
    a.download_button("Exporter en CSV", df.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
                      f"{nom}.csv", "text/csv", key=f"csv_{nom}")
    b.download_button("Exporter en Excel", excel.getvalue(), f"{nom}.xlsx", key=f"xlsx_{nom}")


def executer_etl():
    """Lance l'ETL avec barre de progression et journal. Retourne les statistiques, ou None si échec."""
    barre = st.progress(0.0, text="Démarrage...")
    zone = st.empty()
    etat.journal = []

    def ecrire(texte):
        etat.journal.append(texte)
        zone.code("\n".join(etat.journal))

    try:
        stats = etl.lancer_etl(etat.cfg, etat.dossier, lambda f, t: barre.progress(min(f, 1.0), text=t), ecrire)
    except Exception as e:
        ecrire(f"[erreur] {e}")
        st.error(str(e))
        return None
    etat.version += 1
    st.success(f"{stats['chargees']} films chargés, {stats['rejetees']} lignes rejetées, "
               f"durée {nombre(stats['duree'], 2)} s.")
    return stats


# ================================================================ 1. CONFIGURATION
def page_configuration():
    st.header("Connexion à PostgreSQL")
    a, b = st.columns(2)
    saisie = {"host": a.text_input("Hôte", etat.cfg["host"]),
              "port": b.text_input("Port", etat.cfg["port"]),
              "dbname": a.text_input("Base de données", etat.cfg["dbname"]),
              "user": b.text_input("Utilisateur", etat.cfg["user"]),
              "password": a.text_input("Mot de passe", etat.cfg["password"], type="password")}
    etat.cfg = saisie
    a, b, _ = st.columns([1, 1, 3])
    if a.button("Tester la connexion", type="primary"):
        ok, message = db.tester_connexion(etat.cfg)
        (st.success if ok else st.error)(message)
    if b.button("Créer la base"):
        ok, message = db.creer_base(etat.cfg)
        (st.success if ok else st.error)(message)


# ================================================================ 2. SOURCES
def page_sources():
    st.header("Sources de données")
    etat.dossier = st.text_input("Dossier des fichiers sources", etat.dossier)
    try:
        fichiers = etl.lister_fichiers(etat.dossier)
        if not fichiers:
            st.warning("Aucun fichier CSV ou Excel dans ce dossier.")
            return
        defaut = fichiers.index(etl.FICHIER_FILMS) if etl.FICHIER_FILMS in fichiers else 0
        fichier = st.selectbox("Fichier", fichiers, index=defaut)
        feuilles = apercu_en_cache(etat.dossier, fichier, os.path.getmtime(os.path.join(etat.dossier, fichier)))
    except (etl.ErreurETL, OSError) as e:
        st.error(str(e))
        return
    feuille = st.selectbox("Feuille", list(feuilles)) if len(feuilles) > 1 else list(feuilles)[0]
    df = feuilles[feuille]
    a, b = st.columns(2)
    a.metric("Nombre de lignes", nombre(len(df)))
    b.metric("Nombre de colonnes", df.shape[1])
    st.subheader("10 premières lignes")
    st.dataframe(df.head(10).astype(str))
    st.caption("L'ETL utilise Projet11.xlsx (feuilles Films, Certificate, Genre) et les fichiers ref_*.csv et corrections.csv.")


# ================================================================ 3. ETL
def page_etl():
    st.header("Chargement de l'entrepôt (ETL)")
    st.write("Les six dimensions sont chargées d'abord, puis la table de faits. "
             "En cas d'erreur, l'ancien contenu de l'entrepôt est conservé.")
    if st.button("Lancer l'ETL", type="primary"):
        executer_etl()
    elif etat.journal:
        st.caption("Journal de la dernière exécution")
        st.code("\n".join(etat.journal))


# ================================================================ 4. TABLEAU DE BORD
def filtrer(cube):
    a, b, c, d = st.columns(4)
    annees = cube["annee"].astype(int)
    mini, maxi = int(annees.min()), int(annees.max())
    debut, fin = a.slider("Période", mini, maxi, (mini, maxi))
    criteres = {"famille": b.multiselect("Famille de genres", sorted(cube["famille"].unique()), placeholder="Toutes"),
                "continent": c.multiselect("Continent", sorted(cube["continent"].unique()), placeholder="Tous"),
                "public_vise": d.multiselect("Public visé", sorted(cube["public_vise"].unique()), placeholder="Tous")}
    return olap.dice(cube[annees.between(debut, fin)], criteres)


def afficher_graphiques(df):
    if df["recettes_m"].notna().sum() == 0 or df["benefice_m"].notna().sum() == 0:
        st.warning("Budget ou recettes inconnus pour tous ces films : élargissez les filtres.")
        return
    paires = [(graphiques.courbe_annees, graphiques.histogramme_durees),
              (graphiques.barres_genres, graphiques.top_films),
              (graphiques.barres_rentabilite, graphiques.barres_mois)]
    for gauche, droite in paires:
        a, b = st.columns(2)
        a.pyplot(gauche(df))
        b.pyplot(droite(df))


def page_tableau_de_bord():
    st.header("Tableau de bord")
    df = filtrer(obtenir_cube())
    if df.empty:
        st.warning("Aucun film pour ces filtres.")
        return
    afficher_indicateurs(df)
    afficher_graphiques(df)
    with st.expander("Données filtrées"):
        detail = df[["titre", "annee", "genre", "pays", "certificat", "budget_m", "recettes_m", "benefice_m",
                     "duree_min", "nb_oscars"]]
        st.dataframe(detail)
        boutons_export(detail, "films_filtres")


# ================================================================ 5. OLAP
def page_olap():
    st.header("Analyse OLAP")
    cube = obtenir_cube()
    moteur = st.radio("Moteur de calcul", ["Pandas", "Atoti"], horizontal=True)
    atoti = None
    if moteur == "Atoti":
        try:
            atoti = atoti_en_cache(cle_cfg(), etat.version)
            st.caption(f"Cube Atoti actif. Interface web du cube : {atoti.lien}")
        except Exception as e:
            st.warning(f"Atoti n'est pas disponible, calcul avec pandas. Détail : {type(e).__name__} : {str(e)[:200]}")

    a, b, c = st.columns(3)
    mesure = a.selectbox("Mesure", list(olap.MESURES), index=1)
    hierarchie = b.selectbox("Dimension en lignes", list(olap.HIERARCHIES), index=1)
    if etat.get("hierarchie_precedente") != hierarchie:       # nouvelle dimension : on repart du sommet
        etat.position, etat.hierarchie_precedente = 0, hierarchie
    niveaux = olap.HIERARCHIES[hierarchie]
    possibles = [n for h, liste in olap.HIERARCHIES.items() if h != hierarchie for n in liste]
    colonne = c.selectbox("Niveau en colonnes", [None] + possibles,
                          format_func=lambda n: "(aucun)" if n is None else olap.LIBELLES[n])

    def deplacer(operation):
        etat.position = operation(hierarchie, etat.position)

    a, b, c = st.columns([1, 1, 4])
    a.button("▲ Roll-up", on_click=deplacer, args=(olap.rollup,), disabled=etat.position == 0)
    b.button("▼ Drill-down", on_click=deplacer, args=(olap.drilldown,), disabled=etat.position == len(niveaux) - 1)
    c.markdown("Niveau : " + " > ".join(f"**{olap.LIBELLES[n]}**" if i == etat.position else olap.LIBELLES[n]
                                        for i, n in enumerate(niveaux)))

    gauche, droite = st.columns(2)
    with gauche.expander("Slice : fixer une valeur sur une dimension", expanded=True):
        tous = [n for liste in olap.HIERARCHIES.values() for n in liste]
        niveau = st.selectbox("Niveau", [None] + tous,
                              format_func=lambda n: "(aucun)" if n is None else olap.LIBELLES[n])
        tranche = (niveau, st.selectbox("Valeur", sorted(cube[niveau].unique()))) if niveau else None
    with droite.expander("Dice : garder plusieurs valeurs sur plusieurs dimensions", expanded=True):
        criteres = {n: st.multiselect(olap.LIBELLES[n], sorted(cube[n].unique()), key=f"dice_{n}", placeholder="Toutes")
                    for n in ("decennie", "famille", "continent")}

    selection = olap.dice(olap.slice_(cube, *tranche) if tranche else cube, criteres)
    if selection.empty:
        st.warning("Aucun film ne correspond à cette sélection.")
        return
    lignes = olap.chemin(hierarchie, etat.position)
    try:
        if atoti:
            resultat = atoti.tableau_croise(mesure, lignes, colonne, tranche, criteres)
        else:
            resultat = olap.tableau_croise(selection, mesure, lignes, colonne)
    except Exception as e:
        st.error(f"Calcul impossible : {e}")
        return
    st.subheader(mesure)
    st.caption(f"{len(selection)} films sélectionnés")
    st.dataframe(resultat, hide_index=True)
    boutons_export(resultat, "analyse_olap")


# ================================================================ 6. AUTOMATISATION
def page_tout_executer():
    st.header("Exécuter tout le processus")
    st.write("Un seul clic : test de connexion, ETL, puis actualisation du tableau de bord.")
    if not st.button("Exécuter tout le processus", type="primary"):
        return
    st.subheader("Étape 1 sur 3 : connexion")
    ok, message = db.creer_base(etat.cfg)         # crée la base au premier lancement
    if ok:
        ok, message = db.tester_connexion(etat.cfg)
    (st.success if ok else st.error)(message)
    if not ok:
        return
    st.subheader("Étape 2 sur 3 : ETL")
    if executer_etl() is None:
        return
    st.subheader("Étape 3 sur 3 : tableau de bord")
    df = obtenir_cube()
    afficher_indicateurs(df)
    afficher_graphiques(df)
    st.success("Processus terminé. Le tableau de bord avec filtres est en page 4.")


# ================================================================ 7. PRÉVISION
def page_prevision():
    st.header("Prévision")
    cube = obtenir_cube()
    cible = st.selectbox("Mesure à prévoir", list(ml.CIBLES))
    if st.button("Entraîner le modèle", type="primary"):
        try:
            with st.spinner("Entraînement..."):
                etat.ml = ml.entrainer(cube, cible)
        except Exception as e:
            st.error(f"Entraînement impossible : {e}")
    r = etat.get("ml")
    if not r or r["cible"] != cible:
        return
    st.write(f"Apprentissage sur {r['n_app']} films, test sur {r['n_test']} films jamais vus par le modèle.")
    st.dataframe(r["scores"])
    a, b = st.columns(2)
    a.pyplot(graphiques.reel_prevu(r))
    b.pyplot(graphiques.importances(r))
    st.subheader("Simuler un film")
    a, b, c = st.columns(3)
    budget = a.number_input("Budget (M$)", 1.0, 400.0, 50.0)
    annee = b.number_input("Année", 1980, 2016, 2016)
    duree = c.number_input("Durée (min)", 70, 240, 120)
    famille = a.selectbox("Famille de genres", sorted(cube["famille"].unique()))
    public = b.selectbox("Public visé", sorted(cube["public_vise"].unique()))
    continent = c.selectbox("Continent", sorted(cube["continent"].unique()))
    st.metric(f"Prévision : {cible}", nombre(ml.simuler(r, budget, annee, duree, famille, public, continent), 1))


# ================================================================ 8. HISTORIQUE
def page_historique():
    st.header("Historique des exécutions de l'ETL")
    try:
        h = db.lire_sql(etat.cfg, "SELECT * FROM etl_historique ORDER BY id_execution DESC")
    except Exception:
        st.error("Historique indisponible : vérifiez la connexion (page 1) et lancez l'ETL (page 3).")
        return
    h["duree_s"] = pd.to_numeric(h["duree_s"])
    st.dataframe(h, hide_index=True)
    boutons_export(h, "historique_etl")


PAGES = {"1. Configuration": page_configuration, "2. Sources de données": page_sources, "3. ETL": page_etl,
         "4. Tableau de bord": page_tableau_de_bord, "5. Analyse OLAP": page_olap,
         "6. Tout exécuter": page_tout_executer, "7. Prévision": page_prevision,
         "8. Historique": page_historique}
st.sidebar.title("BI Cinéma")
PAGES[st.sidebar.radio("Étapes", list(PAGES))]()
