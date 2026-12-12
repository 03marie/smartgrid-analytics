-- =============================================================================
-- Partie D : schéma « bi » = tout ce dont Power BI a besoin, et rien de plus.
-- Il est autonome (copie des dimensions + agrégats) : on l'exporte seul vers Windows
-- (environ 3 millions de lignes au lieu de 51), sans casser le modèle en flocon.
--   Reconstruit par : make export-powerbi   (ou ce script, puis pg_dump -n bi)
-- =============================================================================
DROP SCHEMA IF EXISTS bi CASCADE;
CREATE SCHEMA bi;
COMMENT ON SCHEMA bi IS 'Copie autonome pour Power BI : dimensions, faits agrégés, incidents, contrôle des pertes';

-- ----------------------------------------------------------------------------- dimensions (flocon conservé)
CREATE TABLE bi.dim_region AS SELECT * FROM dw.dim_region;
CREATE TABLE bi.dim_zone AS SELECT * FROM dw.dim_zone;
CREATE TABLE bi.dim_type_client AS SELECT * FROM dw.dim_type_client;
CREATE TABLE bi.dim_client AS SELECT * FROM dw.dim_client;
CREATE TABLE bi.dim_compteur AS SELECT * FROM dw.dim_compteur;
CREATE TABLE bi.dim_temps AS SELECT * FROM dw.dim_temps;
CREATE TABLE bi.dim_meteo AS SELECT * FROM dw.dim_meteo;
CREATE TABLE bi.dim_date AS
SELECT d.*,
       CASE WHEN d.est_ferie OR d.jour_semaine = 7 THEN 'Dimanche / férié'
            WHEN d.jour_semaine = 6 THEN 'Samedi' ELSE 'Jour ouvré' END AS type_jour,
       d.annee * 100 + d.mois AS tri_annee_mois
FROM dw.dim_date d
WHERE d.date BETWEEN DATE '2024-01-01' AND DATE '2025-12-31';   -- table de dates continue, années complètes

-- ----------------------------------------------------------------------------- faits
-- Consommation agrégée : jour x demi-heure x zone x segment (le grain du compteur est retiré)
CREATE TABLE bi.fait_consommation AS
SELECT id_date, id_temps, id_zone, id_type_client,
       round(kwh, 3) AS kwh, round(montant_estime, 2) AS montant_estime, nb_mesures,
       round(coalesce(kwh_reconstitue, 0), 3) AS kwh_reconstitue
FROM mart.fc_jour_zone_segment_temps;

CREATE TABLE bi.fait_incidents AS SELECT * FROM dw.fait_incidents;

-- ----------------------------------------------------------------------------- contrôle des pertes
CREATE TABLE bi.compteurs_a_controler AS
SELECT s.code_compteur, s.debut_semaine AS premiere_semaine, s.nb_semaines_signalees,
       s.kwh_semaine, s.moy_4_semaines, s.baisse_pct, s.code_client, s.nom_client, s.code_segment,
       s.quartier, s.commune, s.nom_region, cl.id_zone_adresse AS id_zone, cl.id_type_client
FROM mart.compteurs_a_controler s
JOIN dw.dim_client cl ON cl.code_client = s.code_client;

-- Courbe de charge détaillée (demi-heure) des compteurs signalés + 20 compteurs témoins,
-- pour la page de descente (drill-through) du tableau de bord opérationnel.
CREATE TABLE bi.courbe_charge AS
WITH cibles AS (
    SELECT code_compteur, 'À contrôler' AS categorie FROM mart.compteurs_a_controler
    UNION ALL
    SELECT code_compteur, 'Témoin' FROM (
        SELECT code_compteur FROM dw.dim_compteur
        WHERE est_courant AND statut = 'ACTIF'
          AND code_compteur NOT IN (SELECT code_compteur FROM mart.compteurs_a_controler)
        ORDER BY md5(code_compteur) LIMIT 20) t
)
SELECT c.code_compteur, ci.categorie, f.id_date, f.id_temps, f.horodatage, f.kwh, f.tension_v, f.qualite
FROM dw.fait_consommation f
JOIN dw.dim_compteur c USING (id_compteur)
JOIN cibles ci USING (code_compteur);

-- Liste des compteurs de la courbe (table « dimension » de la page de descente)
CREATE TABLE bi.compteurs_courbe AS
SELECT DISTINCT ON (c.code_compteur) c.code_compteur, ci.categorie, cl.nom_client, tc.code_segment, z.quartier,
       c.puissance_souscrite_kva
FROM (SELECT DISTINCT code_compteur, categorie FROM bi.courbe_charge) ci
JOIN dw.dim_compteur c ON c.code_compteur = ci.code_compteur AND c.est_courant
JOIN dw.dim_client cl ON cl.id_client = c.id_client
JOIN dw.dim_type_client tc ON tc.id_type_client = cl.id_type_client
JOIN dw.dim_zone z ON z.id_zone = cl.id_zone_adresse
ORDER BY c.code_compteur;

-- KPI mensuels pré-calculés (contrôle croisé des mesures DAX)
CREATE TABLE bi.kpi_mois AS SELECT * FROM mart.kpi_mois;

-- Clés primaires : aident Power BI à détecter les relations et à valider leur cardinalité
ALTER TABLE bi.dim_region ADD PRIMARY KEY (id_region);
ALTER TABLE bi.dim_zone ADD PRIMARY KEY (id_zone);
ALTER TABLE bi.dim_type_client ADD PRIMARY KEY (id_type_client);
ALTER TABLE bi.dim_client ADD PRIMARY KEY (id_client);
ALTER TABLE bi.dim_compteur ADD PRIMARY KEY (id_compteur);
ALTER TABLE bi.dim_temps ADD PRIMARY KEY (id_temps);
ALTER TABLE bi.dim_meteo ADD PRIMARY KEY (id_meteo);
ALTER TABLE bi.dim_date ADD PRIMARY KEY (id_date);
ALTER TABLE bi.fait_incidents ADD PRIMARY KEY (id_incident);
ALTER TABLE bi.compteurs_a_controler ADD PRIMARY KEY (code_compteur);
ALTER TABLE bi.compteurs_courbe ADD PRIMARY KEY (code_compteur);

GRANT USAGE ON SCHEMA bi TO lecteur_bi;
GRANT SELECT ON ALL TABLES IN SCHEMA bi TO lecteur_bi;

SELECT 'bi.' || relname AS table_bi, n_live_tup AS lignes
FROM pg_stat_user_tables WHERE schemaname = 'bi' ORDER BY relname;
