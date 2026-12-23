-- =====================================================================
--  Entrepôt de données « Cinéma » - Projet LE&BI (source : Projet 11)
--  Schéma en ÉTOILE : 1 table de faits (fait_film) + 6 dimensions
--  Grain : 1 ligne de fait = 1 film sorti à une date donnée
--
--  Exécution manuelle :
--     psql -U postgres -c "CREATE DATABASE cinema_dw;"
--     psql -U postgres -d cinema_dw -f sql/create_dw.sql
--  (l'ETL exécute aussi ce script : il peut être relancé sans danger)
-- =====================================================================
CREATE SCHEMA IF NOT EXISTS cinema;
SET search_path TO cinema;

-- ---------- DIMENSION DATE : décennie > année > trimestre > mois > jour ----------
CREATE TABLE IF NOT EXISTS dim_date (
    id_date        INTEGER     PRIMARY KEY,          -- AAAAMMJJ, ex. 19930611
    date_complete  DATE        NOT NULL UNIQUE,
    jour           SMALLINT    NOT NULL CHECK (jour BETWEEN 1 AND 31),
    mois           SMALLINT    NOT NULL CHECK (mois BETWEEN 1 AND 12),
    nom_mois       VARCHAR(10) NOT NULL,
    trimestre      SMALLINT    NOT NULL CHECK (trimestre BETWEEN 1 AND 4),
    annee          SMALLINT    NOT NULL,
    decennie       SMALLINT    NOT NULL              -- 1990, 2000, 2010...
);

-- ---------- DIMENSION GENRE : famille > genre ----------
CREATE TABLE IF NOT EXISTS dim_genre (
    id_genre      INTEGER     PRIMARY KEY,
    code_source   INTEGER     NOT NULL UNIQUE,       -- GenreID du fichier source
    genre         VARCHAR(40) NOT NULL,
    famille       VARCHAR(40) NOT NULL
);

-- ---------- DIMENSION CERTIFICAT : public > certificat ----------
CREATE TABLE IF NOT EXISTS dim_certificat (
    id_certificat INTEGER     PRIMARY KEY,
    code_source   INTEGER     NOT NULL UNIQUE,       -- CertificateID du fichier source
    certificat    VARCHAR(20) NOT NULL,              -- U, PG, 12, 12A, 15, 18
    public_vise   VARCHAR(30) NOT NULL
);

-- ---------- DIMENSION PAYS : continent > pays ----------
CREATE TABLE IF NOT EXISTS dim_pays (
    id_pays       INTEGER     PRIMARY KEY,
    code_source   INTEGER     NOT NULL UNIQUE,       -- CountryID ; -1 = non renseigné
    pays          VARCHAR(40) NOT NULL,
    continent     VARCHAR(20) NOT NULL
);

-- ---------- DIMENSION LANGUE ----------
CREATE TABLE IF NOT EXISTS dim_langue (
    id_langue     INTEGER     PRIMARY KEY,
    code_source   INTEGER     NOT NULL UNIQUE,       -- LanguageID du fichier source
    langue        VARCHAR(30) NOT NULL
);

-- ---------- DIMENSION TRANCHE DE BUDGET ----------
CREATE TABLE IF NOT EXISTS dim_budget (
    id_budget     INTEGER     PRIMARY KEY,
    tranche       VARCHAR(30) NOT NULL UNIQUE,
    budget_min    BIGINT,                            -- borne incluse (NULL = inconnu)
    budget_max    BIGINT                             -- borne exclue  (NULL = pas de maximum)
);

-- ---------- TABLE DE FAITS ----------
CREATE TABLE IF NOT EXISTS fait_film (
    film_id          INTEGER      PRIMARY KEY,       -- dimension dégénérée (FilmID)
    titre            VARCHAR(150) NOT NULL,          -- dimension dégénérée
    id_date          INTEGER NOT NULL REFERENCES dim_date(id_date),
    id_genre         INTEGER NOT NULL REFERENCES dim_genre(id_genre),
    id_certificat    INTEGER NOT NULL REFERENCES dim_certificat(id_certificat),
    id_pays          INTEGER NOT NULL REFERENCES dim_pays(id_pays),
    id_langue        INTEGER NOT NULL REFERENCES dim_langue(id_langue),
    id_budget        INTEGER NOT NULL REFERENCES dim_budget(id_budget),
    nb_films         SMALLINT NOT NULL DEFAULT 1,
    budget_usd       BIGINT   CHECK (budget_usd   >= 0),   -- NULL = inconnu (et non 0)
    recettes_usd     BIGINT   CHECK (recettes_usd >= 0),   -- NULL = inconnu (et non 0)
    benefice_usd     BIGINT,                               -- recettes - budget ; NULL si l'un manque
    duree_min        SMALLINT NOT NULL CHECK (duree_min > 0),
    nb_nominations   SMALLINT,
    nb_oscars        SMALLINT,
    CHECK (nb_oscars <= nb_nominations)
);
CREATE INDEX IF NOT EXISTS ix_fait_date       ON fait_film(id_date);
CREATE INDEX IF NOT EXISTS ix_fait_genre      ON fait_film(id_genre);
CREATE INDEX IF NOT EXISTS ix_fait_certificat ON fait_film(id_certificat);
CREATE INDEX IF NOT EXISTS ix_fait_pays       ON fait_film(id_pays);
CREATE INDEX IF NOT EXISTS ix_fait_langue     ON fait_film(id_langue);
CREATE INDEX IF NOT EXISTS ix_fait_budget     ON fait_film(id_budget);

-- ---------- TABLE TECHNIQUE : historique des exécutions de l'ETL ----------
CREATE TABLE IF NOT EXISTS etl_historique (
    id_execution   SERIAL PRIMARY KEY,
    date_execution TIMESTAMP   NOT NULL DEFAULT NOW(),
    statut         VARCHAR(10) NOT NULL,             -- SUCCES / ECHEC
    duree_s        NUMERIC(8,2),
    lignes_lues    INTEGER,
    lignes_chargees INTEGER,
    lignes_rejetees INTEGER,
    message        TEXT
);

-- ---------- MÉTADONNÉES stockées dans PostgreSQL ----------
COMMENT ON TABLE  fait_film              IS 'Faits : un film par ligne (grain)';
COMMENT ON COLUMN fait_film.budget_usd   IS 'Budget en dollars courants (non corrigé de l''inflation) ; NULL = inconnu';
COMMENT ON COLUMN fait_film.recettes_usd IS 'Recettes mondiales en dollars courants ; NULL = inconnu';
COMMENT ON COLUMN fait_film.benefice_usd IS 'Mesure calculée par l''ETL : recettes_usd - budget_usd';
COMMENT ON COLUMN fait_film.duree_min    IS 'Durée en minutes : mesure NON additive, à analyser en moyenne';
COMMENT ON TABLE  dim_date               IS 'Date de sortie ; hiérarchie décennie > année > trimestre > mois > jour';
COMMENT ON TABLE  dim_genre              IS 'Genre ; hiérarchie famille > genre';
COMMENT ON TABLE  dim_certificat         IS 'Classification d''âge britannique ; hiérarchie public visé > certificat';
COMMENT ON TABLE  dim_pays               IS 'Pays du film ; hiérarchie continent > pays (référentiel ref_pays.csv)';
COMMENT ON TABLE  dim_langue             IS 'Langue originale (référentiel ref_langue.csv)';
COMMENT ON TABLE  dim_budget             IS 'Tranche de budget définie par nous, en dollars courants';
