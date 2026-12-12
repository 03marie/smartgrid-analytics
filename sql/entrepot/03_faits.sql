-- =============================================================================
-- 03 : tables de faits
-- =============================================================================
SET search_path = dw, public;

-- -----------------------------------------------------------------------------
-- Fait_Consommation : SNAPSHOT PÉRIODIQUE
-- Grain : la consommation d'UN compteur pendant UNE demi-heure.
-- Partitionnée par mois (PARTITION BY RANGE sur id_date AAAAMMJJ) :
--   * une requête sur un mois ne lit qu'une partition (élagage de partitions) ;
--   * le chargement incrémental d'un mois et son éventuel rechargement ne touchent
--     qu'une partition ; un mois ancien peut être archivé (DETACH PARTITION).
-- La clé de partition fait obligatoirement partie de la clé primaire.
-- Clés étrangères et index secondaire ajoutés APRÈS le chargement initial (05_apres_chargement.sql).
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dw.fait_consommation (
    id_date           integer       NOT NULL,
    id_temps          smallint      NOT NULL,
    id_compteur       integer       NOT NULL,     -- version du compteur valable à cet instant (SCD2)
    id_client         integer       NOT NULL,
    id_zone           smallint      NOT NULL,
    id_tarif          integer       NOT NULL,     -- version du tarif valable à cet instant (SCD2)
    id_meteo          integer,                    -- météo de la ville à cette heure
    horodatage        timestamp     NOT NULL,
    kwh               numeric(10,3) NOT NULL CHECK (kwh >= 0),
    montant_estime    numeric(12,2) NOT NULL CHECK (montant_estime >= 0),
    est_heure_pleine  boolean       NOT NULL,
    tension_v         numeric(5,1),
    qualite           varchar(10)   NOT NULL DEFAULT 'MESURE'
                      CHECK (qualite IN ('MESURE', 'INTERPOLE', 'CORRIGE')),
    id_lot            integer,
    CONSTRAINT pk_fait_consommation PRIMARY KEY (id_date, id_temps, id_compteur)
) PARTITION BY RANGE (id_date);

COMMENT ON TABLE  dw.fait_consommation IS 'Snapshot périodique : consommation d''un compteur par demi-heure (partitionné par mois)';
COMMENT ON COLUMN dw.fait_consommation.id_date IS 'Jour (clé dim_date, AAAAMMJJ) ; clé de partitionnement';
COMMENT ON COLUMN dw.fait_consommation.id_temps IS 'Demi-heure (clé dim_temps)';
COMMENT ON COLUMN dw.fait_consommation.id_compteur IS 'Version du compteur valide à l''horodatage (SCD2)';
COMMENT ON COLUMN dw.fait_consommation.id_client IS 'Client titulaire (raccourci vers dim_client)';
COMMENT ON COLUMN dw.fait_consommation.id_zone IS 'Zone d''installation du compteur (raccourci vers dim_zone)';
COMMENT ON COLUMN dw.fait_consommation.id_tarif IS 'Version du tarif valide à l''horodatage (SCD2)';
COMMENT ON COLUMN dw.fait_consommation.id_meteo IS 'Météo de la ville à l''heure de la mesure';
COMMENT ON COLUMN dw.fait_consommation.horodatage IS 'Début de la demi-heure (heure locale)';
COMMENT ON COLUMN dw.fait_consommation.kwh IS 'MESURE : énergie consommée pendant la demi-heure (kWh)';
COMMENT ON COLUMN dw.fait_consommation.montant_estime IS 'MESURE : kwh x prix HP ou HC de la version de tarif (FCFA)';
COMMENT ON COLUMN dw.fait_consommation.est_heure_pleine IS 'Vrai si la demi-heure est en heures pleines';
COMMENT ON COLUMN dw.fait_consommation.tension_v IS 'Tension mesurée (V) ; 0 = coupure pendant toute la demi-heure';
COMMENT ON COLUMN dw.fait_consommation.qualite IS 'MESURE (valeur reçue), INTERPOLE (trou comblé) ou CORRIGE (aberration remplacée)';
COMMENT ON COLUMN dw.fait_consommation.id_lot IS 'Lot ETL ayant chargé la ligne (traçabilité, etl.etl_log)';

-- Création d'une partition mensuelle (idempotente), utilisée par le DDL et par l'ETL
CREATE OR REPLACE FUNCTION dw.creer_partition_mois(p_mois date)
RETURNS text LANGUAGE plpgsql AS $$
DECLARE
    debut date := date_trunc('month', p_mois)::date;
    fin   date := (date_trunc('month', p_mois) + interval '1 month')::date;
    nom   text := 'fait_consommation_' || to_char(debut, 'YYYY_MM');
BEGIN
    EXECUTE format('CREATE TABLE IF NOT EXISTS dw.%I PARTITION OF dw.fait_consommation '
                   'FOR VALUES FROM (%s) TO (%s)', nom, to_char(debut, 'YYYYMMDD'), to_char(fin, 'YYYYMMDD'));
    RETURN nom;
END $$;
COMMENT ON FUNCTION dw.creer_partition_mois IS 'Crée la partition mensuelle de fait_consommation si elle n''existe pas';

-- Partitions de juillet 2024 à décembre 2025, puis une partition par défaut (filet de sécurité)
SELECT dw.creer_partition_mois(m::date)
FROM generate_series(DATE '2024-07-01', DATE '2025-12-01', interval '1 month') AS m;
CREATE TABLE IF NOT EXISTS dw.fait_consommation_defaut PARTITION OF dw.fait_consommation DEFAULT;

-- -----------------------------------------------------------------------------
-- Fait_Incidents : TRANSACTIONNELLE
-- Grain : une coupure subie par UN compteur (point de livraison). Les coupures
-- simultanées d'une même zone partagent id_groupe (incident collectif) : on peut
-- donc analyser au niveau de l'incident collectif ou au niveau du client.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dw.fait_incidents (
    id_incident          uuid          PRIMARY KEY,
    id_date_debut        integer       NOT NULL REFERENCES dw.dim_date (id_date),
    id_temps_debut       smallint      NOT NULL REFERENCES dw.dim_temps (id_temps),
    id_compteur          integer       NOT NULL REFERENCES dw.dim_compteur (id_compteur),
    id_client            integer       NOT NULL REFERENCES dw.dim_client (id_client),
    id_zone              smallint      NOT NULL REFERENCES dw.dim_zone (id_zone),
    id_meteo             integer       REFERENCES dw.dim_meteo (id_meteo),
    date_debut           timestamp     NOT NULL,
    date_fin             timestamp,
    duree_minutes        numeric(8,2)  CHECK (duree_minutes >= 0),
    nb_clients_impactes  smallint      NOT NULL DEFAULT 1 CHECK (nb_clients_impactes >= 0),
    statut               varchar(16)   NOT NULL CHECK (statut IN ('CLOS', 'OUVERT', 'CLOTURE_INCONNUE')),
    duree_estimee        boolean       NOT NULL DEFAULT false,
    type_incident        varchar(20)   NOT NULL,
    niveau_gravite       varchar(7)    NOT NULL CHECK (niveau_gravite IN ('FAIBLE', 'MOYENNE', 'ELEVEE')),
    id_groupe            uuid          NOT NULL,
    nb_compteurs_groupe  smallint      NOT NULL,
    id_lot               integer
);
CREATE INDEX IF NOT EXISTS ix_fi_date ON dw.fait_incidents (id_date_debut);
CREATE INDEX IF NOT EXISTS ix_fi_zone ON dw.fait_incidents (id_zone, id_date_debut);
CREATE INDEX IF NOT EXISTS ix_fi_groupe ON dw.fait_incidents (id_groupe);

COMMENT ON TABLE  dw.fait_incidents IS 'Fait transactionnel : une coupure subie par un compteur';
COMMENT ON COLUMN dw.fait_incidents.id_incident IS 'Identifiant de l''incident (identique à Cassandra, déterministe)';
COMMENT ON COLUMN dw.fait_incidents.id_date_debut IS 'Jour de début de la coupure (clé dim_date)';
COMMENT ON COLUMN dw.fait_incidents.id_temps_debut IS 'Demi-heure de début (clé dim_temps)';
COMMENT ON COLUMN dw.fait_incidents.id_compteur IS 'Version du compteur au début de la coupure (SCD2)';
COMMENT ON COLUMN dw.fait_incidents.id_client IS 'Client impacté';
COMMENT ON COLUMN dw.fait_incidents.id_zone IS 'Zone de la coupure';
COMMENT ON COLUMN dw.fait_incidents.id_meteo IS 'Météo au début de la coupure (analyse coupures / orages)';
COMMENT ON COLUMN dw.fait_incidents.date_debut IS 'Horodatage de la coupure (production du compteur)';
COMMENT ON COLUMN dw.fait_incidents.date_fin IS 'Horodatage du retour de tension (null si inconnu)';
COMMENT ON COLUMN dw.fait_incidents.duree_minutes IS 'MESURE : durée de la coupure (min) ; estimée si duree_estimee';
COMMENT ON COLUMN dw.fait_incidents.nb_clients_impactes IS 'MESURE : clients impactés par cette ligne (1 par point de livraison)';
COMMENT ON COLUMN dw.fait_incidents.statut IS 'CLOS, OUVERT ou CLOTURE_INCONNUE (retour de tension perdu)';
COMMENT ON COLUMN dw.fait_incidents.duree_estimee IS 'Vrai si la durée a été estimée par l''ETL à partir des mesures';
COMMENT ON COLUMN dw.fait_incidents.type_incident IS 'COUPURE_INDIVIDUELLE ou COUPURE_COLLECTIVE';
COMMENT ON COLUMN dw.fait_incidents.niveau_gravite IS 'FAIBLE, MOYENNE ou ELEVEE (taille du groupe et durée)';
COMMENT ON COLUMN dw.fait_incidents.id_groupe IS 'Incident collectif auquel appartient la coupure';
COMMENT ON COLUMN dw.fait_incidents.nb_compteurs_groupe IS 'Nombre de compteurs coupés dans le même incident collectif';
COMMENT ON COLUMN dw.fait_incidents.id_lot IS 'Lot ETL ayant chargé la ligne';
