-- =============================================================================
-- 02 : Dim_Date et Dim_Temps, GÉNÉRÉES PAR SCRIPT (pas de source)
-- =============================================================================
SET search_path = dw, public;

CREATE TABLE IF NOT EXISTS dw.dim_date (
    id_date          integer      PRIMARY KEY,          -- AAAAMMJJ
    date             date         NOT NULL UNIQUE,
    jour             smallint     NOT NULL,
    jour_semaine     smallint     NOT NULL,             -- 1 = lundi ... 7 = dimanche (ISO)
    nom_jour         varchar(10)  NOT NULL,
    semaine          smallint     NOT NULL,             -- semaine ISO
    annee_semaine    varchar(8)   NOT NULL,             -- ex. 2025-S07 (tri chronologique)
    debut_semaine    date         NOT NULL,             -- lundi de la semaine
    mois             smallint     NOT NULL,
    nom_mois         varchar(10)  NOT NULL,
    annee_mois       varchar(7)   NOT NULL,             -- ex. 2025-03
    trimestre        smallint     NOT NULL,
    libelle_trimestre varchar(7)  NOT NULL,             -- ex. 2025-T1
    annee            smallint     NOT NULL,
    est_jour_ouvre   boolean      NOT NULL,
    est_ferie        boolean      NOT NULL DEFAULT false,
    libelle_ferie    varchar(60),
    saison_sud       varchar(30)  NOT NULL
);
COMMENT ON TABLE  dw.dim_date IS 'Calendrier (généré par script) ; à marquer comme table de dates dans Power BI';
COMMENT ON COLUMN dw.dim_date.id_date IS 'Clé AAAAMMJJ (lisible et triable)';
COMMENT ON COLUMN dw.dim_date.date IS 'Date du jour';
COMMENT ON COLUMN dw.dim_date.jour IS 'Jour du mois (1 à 31)';
COMMENT ON COLUMN dw.dim_date.jour_semaine IS 'Jour de la semaine ISO : 1 = lundi, 7 = dimanche';
COMMENT ON COLUMN dw.dim_date.nom_jour IS 'Nom du jour en français';
COMMENT ON COLUMN dw.dim_date.semaine IS 'Numéro de semaine ISO';
COMMENT ON COLUMN dw.dim_date.annee_semaine IS 'Année ISO et semaine, ex. 2025-S07';
COMMENT ON COLUMN dw.dim_date.debut_semaine IS 'Date du lundi de la semaine';
COMMENT ON COLUMN dw.dim_date.mois IS 'Mois (1 à 12)';
COMMENT ON COLUMN dw.dim_date.nom_mois IS 'Nom du mois en français';
COMMENT ON COLUMN dw.dim_date.annee_mois IS 'Année et mois, ex. 2025-03';
COMMENT ON COLUMN dw.dim_date.trimestre IS 'Trimestre (1 à 4)';
COMMENT ON COLUMN dw.dim_date.libelle_trimestre IS 'Année et trimestre, ex. 2025-T1';
COMMENT ON COLUMN dw.dim_date.annee IS 'Année civile';
COMMENT ON COLUMN dw.dim_date.est_jour_ouvre IS 'Vrai du lundi au vendredi hors jours fériés';
COMMENT ON COLUMN dw.dim_date.est_ferie IS 'Vrai si jour férié au Bénin (chargé par l''ETL depuis jours_feries.csv)';
COMMENT ON COLUMN dw.dim_date.libelle_ferie IS 'Nom du jour férié';
COMMENT ON COLUMN dw.dim_date.saison_sud IS 'Saison climatique dans le Sud du Bénin';

CREATE OR REPLACE FUNCTION dw.generer_dim_date(p_debut date, p_fin date)
RETURNS integer LANGUAGE sql AS $$
    INSERT INTO dw.dim_date (id_date, date, jour, jour_semaine, nom_jour, semaine, annee_semaine, debut_semaine,
                             mois, nom_mois, annee_mois, trimestre, libelle_trimestre, annee, est_jour_ouvre, saison_sud)
    SELECT to_char(d, 'YYYYMMDD')::int, d, extract(day FROM d), extract(isodow FROM d),
           (ARRAY['lundi','mardi','mercredi','jeudi','vendredi','samedi','dimanche'])[extract(isodow FROM d)],
           extract(week FROM d), to_char(d, 'IYYY') || '-S' || to_char(d, 'IW'), date_trunc('week', d)::date,
           extract(month FROM d),
           (ARRAY['janvier','février','mars','avril','mai','juin','juillet','août','septembre','octobre',
                  'novembre','décembre'])[extract(month FROM d)],
           to_char(d, 'YYYY-MM'), extract(quarter FROM d), to_char(d, 'YYYY') || '-T' || extract(quarter FROM d),
           extract(year FROM d), extract(isodow FROM d) <= 5,
           CASE WHEN extract(month FROM d) IN (12, 1, 2, 3) THEN 'Grande saison sèche'
                WHEN extract(month FROM d) IN (4, 5, 6, 7) THEN 'Grande saison des pluies'
                WHEN extract(month FROM d) = 8 THEN 'Petite saison sèche'
                ELSE 'Petite saison des pluies' END
    FROM generate_series(p_debut, p_fin, interval '1 day') AS g(d)
    ON CONFLICT (id_date) DO NOTHING;
    SELECT count(*)::int FROM dw.dim_date;
$$;
COMMENT ON FUNCTION dw.generer_dim_date IS 'Génère le calendrier entre deux dates (idempotent)';

-- Marquage des jours fériés (appelé par l'ETL avec la liste du CSV)
CREATE OR REPLACE FUNCTION dw.marquer_ferie(p_date date, p_libelle text)
RETURNS void LANGUAGE sql AS $$
    UPDATE dw.dim_date SET est_ferie = true, libelle_ferie = p_libelle, est_jour_ouvre = false
    WHERE date = p_date;
$$;

-- 2024 (pour la comparaison N-1 et la marge) à 2026
SELECT dw.generer_dim_date(DATE '2024-01-01', DATE '2026-12-31');

-- -----------------------------------------------------------------------------
-- Dim_Temps : 48 demi-heures
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dw.dim_temps (
    id_temps          smallint     PRIMARY KEY CHECK (id_temps BETWEEN 0 AND 47),
    heure_debut       time         NOT NULL UNIQUE,
    heure             smallint     NOT NULL,
    minute            smallint     NOT NULL,
    libelle           varchar(13)  NOT NULL,
    tranche           varchar(20)  NOT NULL,
    ordre_tranche     smallint     NOT NULL,
    est_heure_pleine  boolean      NOT NULL,
    est_pointe        boolean      NOT NULL
);
COMMENT ON TABLE  dw.dim_temps IS 'Demi-heure de la journée (48 lignes, générées par script)';
COMMENT ON COLUMN dw.dim_temps.id_temps IS 'Numéro de la demi-heure : 0 = 00:00-00:30 ... 47 = 23:30-24:00';
COMMENT ON COLUMN dw.dim_temps.heure_debut IS 'Heure de début de la demi-heure';
COMMENT ON COLUMN dw.dim_temps.heure IS 'Heure (0 à 23)';
COMMENT ON COLUMN dw.dim_temps.minute IS 'Minute de début (0 ou 30)';
COMMENT ON COLUMN dw.dim_temps.libelle IS 'Libellé, ex. 18:30-19:00';
COMMENT ON COLUMN dw.dim_temps.tranche IS 'Nuit, Matin, Journée, Après-midi, Pointe du soir, Soirée';
COMMENT ON COLUMN dw.dim_temps.ordre_tranche IS 'Ordre de tri des tranches (1 à 6)';
COMMENT ON COLUMN dw.dim_temps.est_heure_pleine IS 'Faux entre 22:00 et 06:00 (heures creuses)';
COMMENT ON COLUMN dw.dim_temps.est_pointe IS 'Vrai pendant la pointe du soir (18:00-22:00)';

INSERT INTO dw.dim_temps
SELECT k, make_time(k / 2, (k % 2) * 30, 0), k / 2, (k % 2) * 30,
       to_char(make_time(k / 2, (k % 2) * 30, 0), 'HH24:MI') || '-' ||
       CASE WHEN k = 47 THEN '24:00' ELSE to_char(make_time((k + 1) / 2, ((k + 1) % 2) * 30, 0), 'HH24:MI') END,
       CASE WHEN k < 12 THEN 'Nuit' WHEN k < 18 THEN 'Matin' WHEN k < 26 THEN 'Journée'
            WHEN k < 36 THEN 'Après-midi' WHEN k < 44 THEN 'Pointe du soir' ELSE 'Soirée' END,
       CASE WHEN k < 12 THEN 1 WHEN k < 18 THEN 2 WHEN k < 26 THEN 3 WHEN k < 36 THEN 4 WHEN k < 44 THEN 5 ELSE 6 END,
       NOT (k >= 44 OR k < 12),
       k BETWEEN 36 AND 43
FROM generate_series(0, 47) AS k
ON CONFLICT (id_temps) DO NOTHING;
