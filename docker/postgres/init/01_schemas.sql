-- Exécuté automatiquement par PostgreSQL au PREMIER démarrage (volume vide).
-- Les tables seront créées aux étapes Partie B (dw) et Partie C (staging, etl).

CREATE SCHEMA IF NOT EXISTS staging;   -- copie brute des données extraites (avant transformation)
CREATE SCHEMA IF NOT EXISTS dw;        -- entrepôt : modèle en flocon, faits et dimensions
CREATE SCHEMA IF NOT EXISTS mart;      -- datamarts : vues matérialisées par domaine métier
CREATE SCHEMA IF NOT EXISTS etl;       -- pilotage de l'ETL : etl_log, rapports qualité

COMMENT ON SCHEMA staging IS 'Zone de préparation : données extraites de Cassandra et des CSV';
COMMENT ON SCHEMA dw      IS 'Entrepôt de données SmartGrid (flocon)';
COMMENT ON SCHEMA mart    IS 'Datamarts Commercial, Technique, Opérationnel, Stratégique';
COMMENT ON SCHEMA etl     IS 'Journal et contrôles de l''ETL';

-- Lecteur en lecture seule pour l'outil de BI (Power BI / Metabase)
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'lecteur_bi') THEN
    CREATE ROLE lecteur_bi LOGIN PASSWORD 'lecteur_bi_dev';
  END IF;
END $$;
GRANT USAGE ON SCHEMA dw, mart TO lecteur_bi;
ALTER DEFAULT PRIVILEGES IN SCHEMA dw   GRANT SELECT ON TABLES TO lecteur_bi;
ALTER DEFAULT PRIVILEGES IN SCHEMA mart GRANT SELECT ON TABLES TO lecteur_bi;
