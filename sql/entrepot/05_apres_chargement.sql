-- =============================================================================
-- 05 : à exécuter APRÈS le chargement initial des faits (l'ETL le fait automatiquement)
--
-- Charger 51 millions de lignes avec des clés étrangères et des index actifs obligerait
-- PostgreSQL à vérifier chaque ligne une par une. Ajouter ensuite les contraintes les
-- vérifie en une seule passe ensembliste, beaucoup plus rapide. Une fois posées, elles
-- s'appliquent à tous les chargements incrémentaux suivants.
-- =============================================================================
SET search_path = dw, public;

-- Index secondaire (créé automatiquement sur chaque partition) : série d'un compteur
CREATE INDEX IF NOT EXISTS ix_fc_compteur_date ON dw.fait_consommation (id_compteur, id_date);

DO $$
DECLARE
    c record;
BEGIN
    FOR c IN SELECT * FROM (VALUES
        ('fk_fc_date',     'id_date',     'dw.dim_date (id_date)'),
        ('fk_fc_temps',    'id_temps',    'dw.dim_temps (id_temps)'),
        ('fk_fc_compteur', 'id_compteur', 'dw.dim_compteur (id_compteur)'),
        ('fk_fc_client',   'id_client',   'dw.dim_client (id_client)'),
        ('fk_fc_zone',     'id_zone',     'dw.dim_zone (id_zone)'),
        ('fk_fc_tarif',    'id_tarif',    'dw.dim_tarif (id_tarif)'),
        ('fk_fc_meteo',    'id_meteo',    'dw.dim_meteo (id_meteo)')) AS t(nom, col, ref)
    LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = c.nom) THEN
            EXECUTE format('ALTER TABLE dw.fait_consommation ADD CONSTRAINT %I FOREIGN KEY (%I) REFERENCES %s',
                           c.nom, c.col, c.ref);
            RAISE NOTICE 'Contrainte % ajoutée', c.nom;
        END IF;
    END LOOP;
END $$;

ANALYZE dw.fait_consommation;
ANALYZE dw.fait_incidents;

-- Droits de lecture pour l'outil de BI (Power BI / Metabase)
GRANT USAGE ON SCHEMA dw TO lecteur_bi;
GRANT SELECT ON ALL TABLES IN SCHEMA dw TO lecteur_bi;
