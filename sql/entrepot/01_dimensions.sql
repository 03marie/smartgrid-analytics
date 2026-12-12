-- =============================================================================
-- SmartGrid Analytics - Partie B : entrepôt de données (schéma dw)
-- 01 : dimensions (modèle en flocon)
--
-- Conventions :
--   * clé de substitution (surrogate key) entière id_xxx, générée par l'entrepôt ;
--   * clé naturelle (code métier venant de la source) conservée et indexée ;
--   * SCD type 2 : périodes de validité [date_debut, date_fin[ (date_fin exclue),
--     date_fin = '9999-12-31' et est_courant = true pour la version en cours ;
--   * heures en heure locale du Bénin (UTC+1), timestamp without time zone.
-- =============================================================================
SET search_path = dw, public;

-- -----------------------------------------------------------------------------
-- Hiérarchie géographique (flocon) : Dim_Région <- Dim_Zone
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dw.dim_region (
    id_region        smallint     PRIMARY KEY,
    code_region      varchar(3)   NOT NULL UNIQUE,
    nom_region       varchar(40)  NOT NULL,
    chef_lieu        varchar(40)  NOT NULL,
    zone_climatique  varchar(4)   NOT NULL CHECK (zone_climatique IN ('SUD', 'NORD'))
);
COMMENT ON TABLE  dw.dim_region IS 'Région (département) : niveau supérieur de la hiérarchie géographique';
COMMENT ON COLUMN dw.dim_region.id_region IS 'Clé de la région (identique à la source, stable)';
COMMENT ON COLUMN dw.dim_region.code_region IS 'Code court du département (LIT, ATL, OUE, BOR)';
COMMENT ON COLUMN dw.dim_region.nom_region IS 'Nom du département';
COMMENT ON COLUMN dw.dim_region.chef_lieu IS 'Commune principale couverte par le projet';
COMMENT ON COLUMN dw.dim_region.zone_climatique IS 'SUD (deux saisons des pluies) ou NORD (une saison, harmattan)';

CREATE TABLE IF NOT EXISTS dw.dim_zone (
    id_zone      smallint      PRIMARY KEY,
    code_zone    varchar(5)    NOT NULL UNIQUE,
    quartier     varchar(40)   NOT NULL,
    commune      varchar(40)   NOT NULL,
    type_zone    varchar(20)   NOT NULL,
    latitude     numeric(8,5),
    longitude    numeric(8,5),
    id_region    smallint      NOT NULL REFERENCES dw.dim_region (id_region)
);
COMMENT ON TABLE  dw.dim_zone IS 'Zone de distribution (quartier) ; flocon vers dim_region';
COMMENT ON COLUMN dw.dim_zone.id_zone IS 'Clé de la zone (identique à la source, stable)';
COMMENT ON COLUMN dw.dim_zone.code_zone IS 'Code de la zone (Z001...)';
COMMENT ON COLUMN dw.dim_zone.quartier IS 'Nom du quartier';
COMMENT ON COLUMN dw.dim_zone.commune IS 'Commune du quartier';
COMMENT ON COLUMN dw.dim_zone.type_zone IS 'Résidentiel, Résidentiel aisé, Mixte, Commercial, Administratif, Industriel';
COMMENT ON COLUMN dw.dim_zone.latitude IS 'Latitude approximative (carte Power BI)';
COMMENT ON COLUMN dw.dim_zone.longitude IS 'Longitude approximative (carte Power BI)';
COMMENT ON COLUMN dw.dim_zone.id_region IS 'Région de la zone (clé étrangère, flocon)';

-- -----------------------------------------------------------------------------
-- Clientèle (flocon) : Dim_TypeClient <- Dim_Client
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dw.dim_type_client (
    id_type_client   smallint     PRIMARY KEY,
    code_segment     varchar(15)  NOT NULL UNIQUE
                     CHECK (code_segment IN ('MENAGE', 'COMMERCE', 'ADMINISTRATION', 'INDUSTRIE')),
    libelle_segment  varchar(40)  NOT NULL,
    niveau_tension   varchar(2)   NOT NULL CHECK (niveau_tension IN ('BT', 'MT'))
);
COMMENT ON TABLE  dw.dim_type_client IS 'Segment de clientèle';
COMMENT ON COLUMN dw.dim_type_client.id_type_client IS 'Clé du segment';
COMMENT ON COLUMN dw.dim_type_client.code_segment IS 'MENAGE, COMMERCE, ADMINISTRATION ou INDUSTRIE';
COMMENT ON COLUMN dw.dim_type_client.libelle_segment IS 'Libellé affichable du segment';
COMMENT ON COLUMN dw.dim_type_client.niveau_tension IS 'BT (basse tension) ou MT (moyenne tension)';

CREATE TABLE IF NOT EXISTS dw.dim_client (
    id_client          integer      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code_client        varchar(12)  NOT NULL UNIQUE,
    nom_client         varchar(80)  NOT NULL,
    id_type_client     smallint     NOT NULL REFERENCES dw.dim_type_client (id_type_client),
    id_zone_adresse    smallint     NOT NULL REFERENCES dw.dim_zone (id_zone),
    date_souscription  date
);
COMMENT ON TABLE  dw.dim_client IS 'Client (titulaire du contrat) ; flocon vers dim_type_client';
COMMENT ON COLUMN dw.dim_client.id_client IS 'Clé de substitution du client';
COMMENT ON COLUMN dw.dim_client.code_client IS 'Identifiant source du client (CLI-00001)';
COMMENT ON COLUMN dw.dim_client.nom_client IS 'Nom du client (fictif)';
COMMENT ON COLUMN dw.dim_client.id_type_client IS 'Segment du client (clé étrangère, flocon)';
COMMENT ON COLUMN dw.dim_client.id_zone_adresse IS 'Zone de l''adresse du client';
COMMENT ON COLUMN dw.dim_client.date_souscription IS 'Date de souscription du contrat';

-- -----------------------------------------------------------------------------
-- Dim_Compteur : SCD type 2 sur le statut
-- Une nouvelle version (nouvelle clé id_compteur) est créée à chaque changement
-- de statut : ACTIF, SUSPENDU, EN_MAINTENANCE, RESILIE.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dw.dim_compteur (
    id_compteur              integer      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code_compteur            varchar(12)  NOT NULL,
    id_client                integer      NOT NULL REFERENCES dw.dim_client (id_client),
    modele                   varchar(20)  NOT NULL,
    type_raccordement        varchar(4)   NOT NULL CHECK (type_raccordement IN ('MONO', 'TRI', 'MT')),
    puissance_souscrite_kva  smallint     NOT NULL CHECK (puissance_souscrite_kva > 0),
    date_pose                date         NOT NULL,
    statut                   varchar(15)  NOT NULL
                             CHECK (statut IN ('ACTIF', 'SUSPENDU', 'EN_MAINTENANCE', 'RESILIE')),
    date_debut               date         NOT NULL,
    date_fin                 date         NOT NULL DEFAULT DATE '9999-12-31',
    est_courant              boolean      NOT NULL DEFAULT true,
    CONSTRAINT ck_compteur_periode CHECK (date_fin > date_debut),
    CONSTRAINT uq_compteur_version UNIQUE (code_compteur, date_debut)
);
-- Au plus UNE version courante par compteur
CREATE UNIQUE INDEX IF NOT EXISTS ux_compteur_courant ON dw.dim_compteur (code_compteur) WHERE est_courant;
CREATE INDEX IF NOT EXISTS ix_compteur_code_periode ON dw.dim_compteur (code_compteur, date_debut, date_fin);
COMMENT ON TABLE  dw.dim_compteur IS 'Compteur intelligent ; SCD type 2 sur le statut (une ligne par version)';
COMMENT ON COLUMN dw.dim_compteur.id_compteur IS 'Clé de substitution de la VERSION du compteur';
COMMENT ON COLUMN dw.dim_compteur.code_compteur IS 'Identifiant source du compteur (CPT-000001), commun à toutes ses versions';
COMMENT ON COLUMN dw.dim_compteur.id_client IS 'Client titulaire (clé étrangère)';
COMMENT ON COLUMN dw.dim_compteur.modele IS 'Modèle du compteur';
COMMENT ON COLUMN dw.dim_compteur.type_raccordement IS 'MONO (monophasé), TRI (triphasé) ou MT (moyenne tension)';
COMMENT ON COLUMN dw.dim_compteur.puissance_souscrite_kva IS 'Puissance souscrite en kVA';
COMMENT ON COLUMN dw.dim_compteur.date_pose IS 'Date de pose du compteur';
COMMENT ON COLUMN dw.dim_compteur.statut IS 'Statut pendant la période de validité de la version';
COMMENT ON COLUMN dw.dim_compteur.date_debut IS 'Début de validité de la version (inclus)';
COMMENT ON COLUMN dw.dim_compteur.date_fin IS 'Fin de validité de la version (exclue) ; 9999-12-31 si courante';
COMMENT ON COLUMN dw.dim_compteur.est_courant IS 'Vrai pour la version actuellement en vigueur';

-- -----------------------------------------------------------------------------
-- Dim_Tarif : SCD type 2 sur les prix (révision au 01/07/2025)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dw.dim_tarif (
    id_tarif        integer       GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code_tarif      varchar(10)   NOT NULL,
    libelle_tarif   varchar(60)   NOT NULL,
    segment         varchar(15)   NOT NULL,
    prix_kwh_hp     numeric(8,2)  NOT NULL CHECK (prix_kwh_hp > 0),
    prix_kwh_hc     numeric(8,2)  NOT NULL CHECK (prix_kwh_hc > 0),
    heure_debut_hc  time          NOT NULL,
    heure_fin_hc    time          NOT NULL,
    devise          char(3)       NOT NULL DEFAULT 'XOF',
    date_effet      date          NOT NULL,
    date_debut      date          NOT NULL,
    date_fin        date          NOT NULL DEFAULT DATE '9999-12-31',
    est_courant     boolean       NOT NULL DEFAULT true,
    CONSTRAINT ck_tarif_periode CHECK (date_fin > date_debut),
    CONSTRAINT uq_tarif_version UNIQUE (code_tarif, date_debut)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_tarif_courant ON dw.dim_tarif (code_tarif) WHERE est_courant;
COMMENT ON TABLE  dw.dim_tarif IS 'Grille tarifaire ; SCD type 2 : chaque révision de prix crée une nouvelle version';
COMMENT ON COLUMN dw.dim_tarif.id_tarif IS 'Clé de substitution de la VERSION du tarif';
COMMENT ON COLUMN dw.dim_tarif.code_tarif IS 'Code du tarif (BT_DOM, BT_PRO, BT_ADM, MT_IND)';
COMMENT ON COLUMN dw.dim_tarif.libelle_tarif IS 'Libellé du tarif';
COMMENT ON COLUMN dw.dim_tarif.segment IS 'Segment de clientèle auquel le tarif s''applique';
COMMENT ON COLUMN dw.dim_tarif.prix_kwh_hp IS 'Prix du kWh en heures pleines (FCFA, fictif)';
COMMENT ON COLUMN dw.dim_tarif.prix_kwh_hc IS 'Prix du kWh en heures creuses (FCFA, fictif)';
COMMENT ON COLUMN dw.dim_tarif.heure_debut_hc IS 'Début des heures creuses (22:00)';
COMMENT ON COLUMN dw.dim_tarif.heure_fin_hc IS 'Fin des heures creuses (06:00)';
COMMENT ON COLUMN dw.dim_tarif.devise IS 'Devise (XOF = franc CFA)';
COMMENT ON COLUMN dw.dim_tarif.date_effet IS 'Date d''effet de la grille dans la source';
COMMENT ON COLUMN dw.dim_tarif.date_debut IS 'Début de validité de la version (inclus)';
COMMENT ON COLUMN dw.dim_tarif.date_fin IS 'Fin de validité (exclue) ; 9999-12-31 si courante';
COMMENT ON COLUMN dw.dim_tarif.est_courant IS 'Vrai pour la version en vigueur';

-- -----------------------------------------------------------------------------
-- Dim_Météo : une ligne par ville et par heure (rattachée par date et heure)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dw.dim_meteo (
    id_meteo           integer       GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ville              varchar(40)   NOT NULL,
    date_heure         timestamp     NOT NULL,
    temperature_c      numeric(4,1)  NOT NULL,
    humidite_pct       smallint      NOT NULL CHECK (humidite_pct BETWEEN 0 AND 100),
    precipitations_mm  numeric(5,1)  NOT NULL CHECK (precipitations_mm >= 0),
    categorie          varchar(12)   NOT NULL
                       CHECK (categorie IN ('Dégagé', 'Nuageux', 'Pluvieux', 'Orageux', 'Harmattan')),
    tranche_temperature varchar(10)  GENERATED ALWAYS AS (
                           CASE WHEN temperature_c < 25 THEN '< 25 °C'
                                WHEN temperature_c < 28 THEN '25-28 °C'
                                WHEN temperature_c < 31 THEN '28-31 °C'
                                ELSE '>= 31 °C' END) STORED,
    CONSTRAINT uq_meteo UNIQUE (ville, date_heure)
);
COMMENT ON TABLE  dw.dim_meteo IS 'Conditions météo horaires par ville';
COMMENT ON COLUMN dw.dim_meteo.id_meteo IS 'Clé de substitution';
COMMENT ON COLUMN dw.dim_meteo.ville IS 'Ville (commune) de la station';
COMMENT ON COLUMN dw.dim_meteo.date_heure IS 'Début de l''heure d''observation';
COMMENT ON COLUMN dw.dim_meteo.temperature_c IS 'Température (°C)';
COMMENT ON COLUMN dw.dim_meteo.humidite_pct IS 'Humidité relative (%)';
COMMENT ON COLUMN dw.dim_meteo.precipitations_mm IS 'Précipitations sur l''heure (mm)';
COMMENT ON COLUMN dw.dim_meteo.categorie IS 'Dégagé, Nuageux, Pluvieux, Orageux ou Harmattan';
COMMENT ON COLUMN dw.dim_meteo.tranche_temperature IS 'Classe de température (calculée) pour les analyses';
