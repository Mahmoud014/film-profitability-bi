"""Accès à PostgreSQL : connexion, test, création de la base, lecture SQL."""
import os

import pandas as pd
import psycopg2

SCHEMA = "cinema"
CONFIG_DEFAUT = {"host": "localhost", "port": "5432", "dbname": "cinema_dw",
                 "user": "postgres", "password": os.environ.get("DW_PASSWORD", "0000")}


def connecter(cfg):
    """Ouvre une connexion PostgreSQL (échoue au bout de 5 secondes)."""
    return psycopg2.connect(host=cfg["host"], port=int(cfg["port"]), dbname=cfg["dbname"],
                            user=cfg["user"], password=cfg["password"], connect_timeout=5)


def message_erreur(e, cfg):
    """Traduit une erreur de connexion en message compréhensible par le décideur."""
    if isinstance(e, ValueError) and not isinstance(e, UnicodeDecodeError):
        return "Le port doit être un nombre entier (en général 5432)."
    if isinstance(e, UnicodeDecodeError):
        # Windows en français : PostgreSQL renvoie le message dans un autre encodage
        return ("Connexion refusée : vérifiez le mot de passe, le nom de la base "
                f"« {cfg['dbname']} » et que PostgreSQL est démarré.")
    texte = str(e).strip()
    if "does not exist" in texte or "existe pas" in texte:
        return f"La base « {cfg['dbname']} » n'existe pas. Cliquez sur « Créer la base »."
    if "password" in texte or "mot de passe" in texte:
        return f"Utilisateur ou mot de passe incorrect pour « {cfg['user']} »."
    if "refused" in texte or "refus" in texte:
        return f"PostgreSQL ne répond pas sur {cfg['host']}:{cfg['port']}. Est-il démarré ?"
    return "Connexion impossible : " + (texte.splitlines()[0] if texte else type(e).__name__)


def tester_connexion(cfg):
    """Retourne (succès, message). Ne provoque jamais de plantage."""
    try:
        conn = connecter(cfg)
        cur = conn.cursor()
        cur.execute("SHOW server_version")
        version = cur.fetchone()[0]
        conn.close()
        return True, f"Connexion réussie : PostgreSQL {version}, base « {cfg['dbname']} »."
    except Exception as e:
        return False, message_erreur(e, cfg)


def creer_base(cfg):
    """Crée la base de données si elle n'existe pas. Retourne (succès, message)."""
    nom = cfg["dbname"]
    if not nom.replace("_", "").isalnum():
        return False, "Nom de base invalide : utilisez seulement des lettres, des chiffres et « _ »."
    try:
        conn = connecter({**cfg, "dbname": "postgres"})
        conn.autocommit = True          # CREATE DATABASE est interdit dans une transaction
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (nom,))
        existe = cur.fetchone() is not None
        if not existe:
            cur.execute(f'CREATE DATABASE "{nom}"')
        conn.close()
        return True, f"La base « {nom} » " + ("existe déjà." if existe else "a été créée.")
    except Exception as e:
        return False, message_erreur(e, {**cfg, "dbname": "postgres"})


def lire_sql(cfg, requete):
    """Exécute un SELECT dans le schéma de l'entrepôt et retourne un DataFrame."""
    conn = connecter(cfg)
    try:
        cur = conn.cursor()
        cur.execute(f"SET search_path TO {SCHEMA}")
        cur.execute(requete)
        colonnes = [d[0] for d in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=colonnes)
    finally:
        conn.close()
