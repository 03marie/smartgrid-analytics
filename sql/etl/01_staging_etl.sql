-- =============================================================================
-- Partie C : zone de préparation (schéma staging) et pilotage de l'ETL (schéma etl)
--
-- Les tables de staging sont UNLOGGED : PostgreSQL n'écrit pas leur journal (WAL),
-- ce qui accélère fortement les chargements. Leur contenu est perdu en cas d'arrêt
-- brutal du serveur, ce qui est acceptable : il se recharge depuis les sources.
-- =============================================================================

-- ------------------------------------------------------------ référentiels (copie des CSV)
CREATE UNLOGGED TABLE IF NOT EXISTS staging.regions (
    id_region smallint, code_region text, nom_region text, chef_lieu text, zone_climatique text);
CREATE UNLOGGED TABLE IF NOT EXISTS staging.zones (
    id_zone smallint, code_zone text, quartier text, commune text, id_region smallint, type_zone text,
    latitude numeric, longitude numeric);
CREATE UNLOGGED TABLE IF NOT EXISTS staging.types_client (
    id_type_client smallint, code_segment text, libelle text, niveau_tension text, code_tarif text);
CREATE UNLOGGED TABLE IF NOT EXISTS staging.clients (
    id_client text, nom_client text, id_type_client smallint, id_zone smallint, telephone text,
    date_souscription date);
CREATE UNLOGGED TABLE IF NOT EXISTS staging.compteurs (
    id_compteur text, id_client text, id_zone smallint, modele text, type_raccordement text,
    puissance_souscrite_kva smallint, code_tarif text, date_pose date);
CREATE UNLOGGED TABLE IF NOT EXISTS staging.compteurs_statuts (
    id_compteur text, statut text, date_effet date);
CREATE UNLOGGED TABLE IF NOT EXISTS staging.tarifs (
    code_tarif text, libelle text, segment text, prix_kwh_hp numeric, prix_kwh_hc numeric, date_effet date,
    heure_debut_hc time, heure_fin_hc time, devise text);
CREATE UNLOGGED TABLE IF NOT EXISTS staging.jours_feries (date date, libelle text);
CREATE UNLOGGED TABLE IF NOT EXISTS staging.meteo (
    ville text, horodatage timestamp, temperature_c numeric, humidite_pct smallint, precipitations_mm numeric,
    categorie text);

-- ------------------------------------------------------------ données issues de Cassandra
-- Mesures nettoyées par l'ETL (une ligne par compteur et demi-heure), avant attribution des clés
CREATE UNLOGGED TABLE IF NOT EXISTS staging.mesures (
    id_lot      integer,
    id_compteur text,
    horodatage  timestamp,
    kwh         numeric(10,3),
    tension     numeric(5,1),
    qualite     text
);
CREATE UNLOGGED TABLE IF NOT EXISTS staging.incidents (
    id_lot integer, id_incident uuid, id_zone smallint, id_compteur text, date_debut timestamp, date_fin timestamp,
    duree_min numeric, statut text, type_incident text, niveau_gravite text, id_groupe uuid,
    nb_compteurs_groupe smallint);

-- ------------------------------------------------------------ pilotage
CREATE TABLE IF NOT EXISTS etl.etl_log (
    id_lot              integer      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    traitement          text         NOT NULL,          -- 'MESURES' (un mois), 'REFERENTIELS', 'INCIDENTS'
    periode             text,                            -- 'AAAA-MM' pour les mesures
    borne_debut         timestamp,                       -- bornes d'extraction [debut, fin[
    borne_fin           timestamp,
    statut              text         NOT NULL DEFAULT 'EN_COURS'
                        CHECK (statut IN ('EN_COURS', 'SUCCES', 'ECHEC')),
    debut               timestamp    NOT NULL DEFAULT now(),
    fin                 timestamp,
    duree_s             numeric(10,1),
    nb_lignes_source    bigint,
    nb_lignes_chargees  bigint,
    nb_rejets           bigint,
    message             text
);
COMMENT ON TABLE etl.etl_log IS 'Journal des lots ETL : statut, bornes d''extraction, volumes et erreurs';
CREATE INDEX IF NOT EXISTS ix_etl_log_periode ON etl.etl_log (traitement, periode, statut);

CREATE TABLE IF NOT EXISTS etl.controle_qualite (
    id_lot          integer  NOT NULL REFERENCES etl.etl_log (id_lot),
    controle        text     NOT NULL,
    valeur_source   numeric,
    valeur_cible    numeric,
    ecart           numeric,
    statut          text     NOT NULL CHECK (statut IN ('OK', 'ATTENTION', 'ERREUR')),
    commentaire     text,
    PRIMARY KEY (id_lot, controle)
);
COMMENT ON TABLE etl.controle_qualite IS 'Contrôles qualité calculés à chaque lot (source du rapport qualité)';

-- Dernier chargement réussi par période : base du chargement incrémental
CREATE OR REPLACE VIEW etl.dernier_succes AS
SELECT DISTINCT ON (traitement, periode) traitement, periode, id_lot, fin, nb_lignes_chargees
FROM etl.etl_log WHERE statut = 'SUCCES'
ORDER BY traitement, periode, fin DESC;
