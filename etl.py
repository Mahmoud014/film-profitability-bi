"""ETL du projet : Projet11.xlsx + 4 fichiers CSV -> schéma en étoile PostgreSQL (pygrametl)."""
import os
import time

import pandas as pd
import pygrametl
from pygrametl.tables import CachedDimension, FactTable

import db

DOSSIER = os.path.dirname(os.path.abspath(__file__))
FICHIER_SQL = os.path.join(DOSSIER, "sql", "create_dw.sql")
FICHIER_FILMS = "Projet11.xlsx"
REFERENTIELS = {"pays": "ref_pays.csv", "langue": "ref_langue.csv", "genre": "ref_genre.csv",
                "corrections": "corrections.csv"}

COLONNES = {
    "Films": ["FilmID", "Title", "ReleaseDate", "CountryID", "LanguageID", "GenreID", "RunTimeMinutes",
              "CertificateID", "BudgetDollars", "BoxOfficeDollars", "OscarNominations", "OscarWins"],
    "Certificate": ["CertificateID", "Certificate"],
    "Genre": ["GenreID", "Genre"],
    "pays": ["CountryID", "pays", "continent"],
    "langue": ["LanguageID", "langue"],
    "genre": ["GenreID", "genre_fr", "famille"],
    "corrections": ["FilmID", "colonne", "valeur_source", "valeur_corrigee"],
}
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]
PUBLIC = {"U": "Tout public", "PG": "Tout public", "12": "Adolescents", "12A": "Adolescents",
          "15": "Adolescents", "18": "Adultes"}
# (libellé, borne incluse, borne exclue) en dollars
TRANCHES = [("1. Moins de 5 M$", 0, 5_000_000), ("2. 5 à 20 M$", 5_000_000, 20_000_000),
            ("3. 20 à 60 M$", 20_000_000, 60_000_000), ("4. 60 à 150 M$", 60_000_000, 150_000_000),
            ("5. 150 M$ et plus", 150_000_000, None), ("Budget inconnu", None, None)]


class ErreurETL(Exception):
    """Erreur dont le message peut être affiché tel quel à l'utilisateur."""


# ====================================================================== EXTRACTION
def lister_fichiers(dossier):
    """Liste les fichiers CSV / Excel d'un dossier."""
    if not os.path.isdir(dossier):
        raise ErreurETL(f"Dossier introuvable : {dossier}")
    return sorted(f for f in os.listdir(dossier)
                  if f.lower().endswith((".csv", ".xlsx")) and not f.startswith("~$"))


def lire_csv(chemin):
    """Lit un CSV en détectant l'encodage et le séparateur (les fichiers P1 à P11 sont hétérogènes)."""
    with open(chemin, "rb") as f:
        debut = f.read(4)
    encodages = ["utf-16"] if debut[:2] in (b"\xff\xfe", b"\xfe\xff") else ["utf-8-sig", "latin-1"]
    for encodage in encodages:
        try:
            with open(chemin, encoding=encodage) as f:
                entete = f.readline()
            separateur = max([",", ";", "\t"], key=entete.count)
            return pd.read_csv(chemin, sep=separateur, encoding=encodage, low_memory=False)
        except UnicodeDecodeError:
            continue
    raise ErreurETL(f"Encodage non reconnu : {chemin}")


def apercu(dossier, fichier):
    """Retourne {nom de feuille : DataFrame} pour n'importe quel fichier source."""
    chemin = os.path.join(dossier, fichier)
    if not os.path.isfile(chemin):
        raise ErreurETL(f"Fichier introuvable : {chemin}")
    try:
        if fichier.lower().endswith(".xlsx"):
            return pd.read_excel(chemin, sheet_name=None)
        return {fichier: lire_csv(chemin)}
    except ErreurETL:
        raise
    except Exception as e:
        raise ErreurETL(f"Lecture impossible de {fichier} : {e}")


def extraire(dossier):
    """Lit les sources utiles au projet et vérifie leurs colonnes."""
    classeur = apercu(dossier, FICHIER_FILMS)
    sources = {}
    for feuille in ("Films", "Certificate", "Genre"):
        if feuille not in classeur:
            raise ErreurETL(f"{FICHIER_FILMS} : la feuille « {feuille} » est absente.")
        sources[feuille] = classeur[feuille]
    for nom, fichier in REFERENTIELS.items():
        sources[nom] = apercu(dossier, fichier)[fichier]
    for nom, df in sources.items():
        manquantes = [c for c in COLONNES[nom] if c not in df.columns]
        if manquantes:
            raise ErreurETL(f"Source « {nom} » : colonne(s) manquante(s) {manquantes}")
    return sources


# ====================================================================== TRANSFORMATION
def entier(v):
    """Convertit en entier Python, ou None si la valeur est absente (None devient NULL en SQL)."""
    return None if pd.isna(v) else int(round(float(v)))


def tranche_budget(budget):
    if budget is None:
        return "Budget inconnu"
    for libelle, mini, maxi in TRANCHES[:-1]:
        if budget >= mini and (maxi is None or budget < maxi):
            return libelle


def nettoyer_films(films, corrections):
    """Applique les règles de qualité. Retourne (films propres, bilan du nettoyage)."""
    df = films.copy()
    df["Title"] = df["Title"].astype(str).str.strip()
    df["ReleaseDate"] = pd.to_datetime(df["ReleaseDate"], errors="coerce")
    bilan = {}

    # Règle 1 : un film sans identifiant, date ou durée ne peut pas être analysé -> rejet
    valide = df["FilmID"].notna() & df["ReleaseDate"].notna() & df["RunTimeMinutes"].notna()
    bilan["invalides"] = int((~valide).sum())
    df = df[valide]

    # Règle 2 : même titre + même date de sortie = doublon -> on garde le premier FilmID
    df = df.sort_values("FilmID")
    doublon = df.duplicated(["Title", "ReleaseDate"])
    bilan["doublons"] = df.loc[doublon, "Title"].tolist()
    df = df[~doublon].copy()

    # Règle 3 : plus d'Oscars que de nominations est impossible -> valeurs inversées
    inverse = df["OscarWins"] > df["OscarNominations"]
    bilan["oscars_inverses"] = df.loc[inverse, "Title"].tolist()
    nominations = df.loc[inverse, "OscarNominations"].copy()
    df.loc[inverse, "OscarNominations"] = df.loc[inverse, "OscarWins"]
    df.loc[inverse, "OscarWins"] = nominations

    # Règle 4 : erreurs de saisie vérifiées, listées dans corrections.csv
    bilan["corrections"] = 0
    for c in corrections.to_dict("records"):
        cible = (df["FilmID"] == c["FilmID"]) & (df[c["colonne"]].round() == c["valeur_source"])
        df.loc[cible, c["colonne"]] = float(c["valeur_corrigee"])
        bilan["corrections"] += int(cible.sum())

    # Règle 5 : valeurs manquantes -> NULL pour les mesures, membre « Inconnu » pour le pays
    bilan["pays_manquant"] = int(df["CountryID"].isna().sum())
    df["CountryID"] = df["CountryID"].fillna(-1)
    bilan["budget_manquant"] = int(df["BudgetDollars"].isna().sum())
    bilan["recettes_manquantes"] = int(df["BoxOfficeDollars"].isna().sum())
    return df, bilan


# ====================================================================== CHARGEMENT
def lancer_etl(cfg, dossier, progression=None, journal=None):
    """Exécute l'ETL complet. Tout est chargé dans UNE transaction :
    en cas d'erreur, l'ancien contenu de l'entrepôt est conservé."""
    progression = progression or (lambda fraction, texte: None)
    journal = journal or (lambda texte: None)
    debut = time.time()
    stats = {"lues": 0, "chargees": 0, "rejetees": 0}
    conn = None
    try:
        # ---------------------------------------------------------- 1. extraction
        progression(0.05, "Lecture des fichiers sources")
        src = extraire(dossier)
        for nom, df in src.items():
            journal(f"[extraction] {nom} : {len(df)} lignes x {df.shape[1]} colonnes")
        stats["lues"] = len(src["Films"])

        # ---------------------------------------------------------- 2. transformation
        progression(0.15, "Nettoyage des données")
        films, bilan = nettoyer_films(src["Films"], src["corrections"])
        stats["rejetees"] = stats["lues"] - len(films)
        journal(f"[nettoyage] lignes invalides : {bilan['invalides']}")
        journal(f"[nettoyage] doublons écartés : {len(bilan['doublons'])} {bilan['doublons']}")
        journal(f"[nettoyage] Oscars / nominations inversés corrigés : {bilan['oscars_inverses']}")
        journal(f"[nettoyage] erreurs de saisie corrigées (corrections.csv) : {bilan['corrections']}")
        journal(f"[nettoyage] budget inconnu : {bilan['budget_manquant']} | recettes inconnues : "
                f"{bilan['recettes_manquantes']} | pays inconnu : {bilan['pays_manquant']}")

        # ---------------------------------------------------------- 3. préparation de l'entrepôt
        progression(0.25, "Préparation de l'entrepôt")
        try:
            conn = db.connecter(cfg)
        except Exception as e:
            raise ErreurETL(db.message_erreur(e, cfg))
        cur = conn.cursor()
        with open(FICHIER_SQL, encoding="utf-8") as f:
            cur.execute(f.read())
        conn.commit()
        cur.execute(f"SET search_path TO {db.SCHEMA}")
        conn.commit()
        cur.execute("TRUNCATE fait_film, dim_date, dim_genre, dim_certificat, dim_pays, dim_langue, dim_budget")
        journal("[entrepôt] tables prêtes, rechargement complet")

        # targetconnection est indiqué partout : sinon pygrametl garde la connexion
        # de la première exécution et un deuxième ETL échoue dans la même application
        dw = pygrametl.ConnectionWrapper(connection=conn)

        def dimension(nom, cle, attributs, recherche):
            return CachedDimension(name=nom, key=cle, attributes=attributs, lookupatts=recherche,
                                   targetconnection=dw)

        dim_date = dimension("dim_date", "id_date", ["date_complete", "jour", "mois", "nom_mois",
                             "trimestre", "annee", "decennie"], ["date_complete"])
        dim_genre = dimension("dim_genre", "id_genre", ["code_source", "genre", "famille"], ["code_source"])
        dim_certificat = dimension("dim_certificat", "id_certificat",
                                   ["code_source", "certificat", "public_vise"], ["code_source"])
        dim_pays = dimension("dim_pays", "id_pays", ["code_source", "pays", "continent"], ["code_source"])
        dim_langue = dimension("dim_langue", "id_langue", ["code_source", "langue"], ["code_source"])
        dim_budget = dimension("dim_budget", "id_budget", ["tranche", "budget_min", "budget_max"], ["tranche"])
        cles = ["film_id", "id_date", "id_genre", "id_certificat", "id_pays", "id_langue", "id_budget"]
        fait_film = FactTable(
            name="fait_film", keyrefs=cles,
            measures=["titre", "nb_films", "budget_usd", "recettes_usd", "benefice_usd", "duree_min",
                      "nb_nominations", "nb_oscars"],
            targetconnection=dw)

        # ---------------------------------------------------------- 4. dimensions
        progression(0.35, "Chargement des dimensions")
        genres = src["Genre"].merge(src["genre"], on="GenreID", how="left")
        for r in genres.to_dict("records"):
            connu = pd.notna(r["genre_fr"])
            dim_genre.ensure({"code_source": int(r["GenreID"]), "genre": r["genre_fr"] if connu else str(r["Genre"]),
                              "famille": r["famille"] if connu else "Autre"})
        for r in src["Certificate"].to_dict("records"):
            c = str(r["Certificate"]).strip()
            dim_certificat.ensure({"code_source": int(r["CertificateID"]),
                                   "certificat": "Inconnu" if c == "Unknown" else c,
                                   "public_vise": PUBLIC.get(c, "Inconnu")})
        for r in src["pays"].to_dict("records"):
            dim_pays.ensure({"code_source": int(r["CountryID"]), "pays": r["pays"], "continent": r["continent"]})
        dim_pays.ensure({"code_source": -1, "pays": "Inconnu", "continent": "Non identifié"})
        for r in src["langue"].to_dict("records"):
            dim_langue.ensure({"code_source": int(r["LanguageID"]), "langue": r["langue"]})
        for libelle, mini, maxi in TRANCHES:
            dim_budget.ensure({"tranche": libelle, "budget_min": mini, "budget_max": maxi})
        dates = films["ReleaseDate"].drop_duplicates().sort_values()
        for d in dates:
            dim_date.ensure({"id_date": int(d.strftime("%Y%m%d")), "date_complete": d.date(), "jour": d.day,
                             "mois": d.month, "nom_mois": MOIS[d.month - 1], "trimestre": (d.month - 1) // 3 + 1,
                             "annee": d.year, "decennie": d.year // 10 * 10})
        journal(f"[dimensions] genre {len(genres)} | certificat {len(src['Certificate'])} | "
                f"pays {len(src['pays']) + 1} | langue {len(src['langue'])} | budget {len(TRANCHES)} | "
                f"date {len(dates)}")

        # ---------------------------------------------------------- 5. table de faits
        total = len(films)
        for i, r in enumerate(films.to_dict("records"), 1):
            budget, recettes = entier(r["BudgetDollars"]), entier(r["BoxOfficeDollars"])
            ligne = {
                "film_id": int(r["FilmID"]), "titre": r["Title"],
                "id_date": dim_date.lookup({"date_complete": r["ReleaseDate"].date()}),
                "id_genre": dim_genre.lookup({"code_source": int(r["GenreID"])}),
                "id_certificat": dim_certificat.lookup({"code_source": int(r["CertificateID"])}),
                "id_pays": dim_pays.lookup({"code_source": int(r["CountryID"])}),
                "id_langue": dim_langue.lookup({"code_source": int(r["LanguageID"])}),
                "id_budget": dim_budget.lookup({"tranche": tranche_budget(budget)}),
                "nb_films": 1, "budget_usd": budget, "recettes_usd": recettes,
                "benefice_usd": None if budget is None or recettes is None else recettes - budget,
                "duree_min": int(r["RunTimeMinutes"]),
                "nb_nominations": entier(r["OscarNominations"]), "nb_oscars": entier(r["OscarWins"]),
            }
            absentes = [k for k in cles if ligne[k] is None]
            if absentes:      # code absent d'un référentiel : on rejette la ligne et on le signale
                stats["rejetees"] += 1
                journal(f"[rejet] film {ligne['film_id']} « {ligne['titre']} » : {absentes} introuvable")
                continue
            fait_film.insert(ligne)
            stats["chargees"] += 1
            if i % 200 == 0 or i == total:
                progression(0.45 + 0.50 * i / total, f"Table de faits : {i}/{total} films")
                journal(f"[faits] {i}/{total} films traités")

        # ---------------------------------------------------------- 6. validation
        dw.commit()
        stats["duree"] = round(time.time() - debut, 2)
        _historiser(conn, "SUCCES", stats, f"{len(bilan['doublons'])} doublon(s) écarté(s)")
        progression(1.0, "ETL terminé")
        journal(f"[fin] {stats['chargees']} films chargés, {stats['rejetees']} rejetés, 0 erreur, "
                f"en {stats['duree']} s")
        return stats
    except Exception as e:
        stats["duree"] = round(time.time() - debut, 2)
        if conn is not None:
            try:
                conn.rollback()
                _historiser(conn, "ECHEC", stats, str(e))
            except Exception:
                pass          # l'historique ne doit jamais masquer l'erreur d'origine
        if isinstance(e, ErreurETL):
            raise
        raise ErreurETL(f"L'ETL a échoué : {e}")
    finally:
        if conn is not None:
            conn.close()


def _historiser(conn, statut, stats, message):
    cur = conn.cursor()
    cur.execute(f"""INSERT INTO {db.SCHEMA}.etl_historique
                    (statut, duree_s, lignes_lues, lignes_chargees, lignes_rejetees, message)
                    VALUES (%s, %s, %s, %s, %s, %s)""",
                (statut, stats["duree"], stats["lues"], stats["chargees"], stats["rejetees"], message[:500]))
    conn.commit()
