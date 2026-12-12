-- =============================================================================
-- Partie D : datamarts (schéma mart)
-- Vues matérialisées = résultats pré-calculés et stockés, rafraîchis après chaque ETL
-- (SELECT mart.rafraichir()). Les vues simples sont recalculées à chaque lecture.
--
--   Domaine        Objet                              Public
--   Commercial     fc_jour_zone_segment_temps (MV)    Power BI : table de faits agrégée
--                  profil_horaire_segment             profils de charge
--   Stratégique    conso_mois_zone (MV), kpi_mois     direction générale
--   Technique      incidents_zone_mois                SAIDI / SAIFI, zones fragiles
--   Opérationnel   conso_hebdo_compteur (MV)          contrôle des pertes
--                  compteurs_suspects
-- =============================================================================

-- ----------------------------------------------------------------------------- COMMERCIAL
-- Agrégat principal : jour x demi-heure x zone x segment (environ 3 millions de lignes au lieu de 51).
-- C'est la table de faits importée dans Power BI : mêmes mesures, mêmes dimensions (sauf le compteur).
CREATE MATERIALIZED VIEW IF NOT EXISTS mart.fc_jour_zone_segment_temps AS
SELECT f.id_date, f.id_temps, f.id_zone, cl.id_type_client,
       sum(f.kwh)                                          AS kwh,
       sum(f.montant_estime)                               AS montant_estime,
       count(*)                                            AS nb_mesures,
       sum(f.kwh) FILTER (WHERE f.qualite <> 'MESURE')     AS kwh_reconstitue
FROM dw.fait_consommation f
JOIN dw.dim_client cl ON cl.id_client = f.id_client
GROUP BY f.id_date, f.id_temps, f.id_zone, cl.id_type_client
WITH NO DATA;
CREATE INDEX IF NOT EXISTS ix_mart_fc_date ON mart.fc_jour_zone_segment_temps (id_date);

-- Profil de charge moyen d'un compteur, par segment, type de jour et demi-heure
CREATE OR REPLACE VIEW mart.profil_horaire_segment AS
SELECT tc.code_segment,
       CASE WHEN d.est_ferie OR d.jour_semaine = 7 THEN 'Dimanche / férié'
            WHEN d.jour_semaine = 6 THEN 'Samedi' ELSE 'Jour ouvré' END  AS type_jour,
       t.id_temps, t.libelle, t.tranche,
       round(sum(a.kwh) / sum(a.nb_mesures), 4)                            AS kwh_moyen_par_compteur
FROM mart.fc_jour_zone_segment_temps a
JOIN dw.dim_date d USING (id_date)
JOIN dw.dim_temps t USING (id_temps)
JOIN dw.dim_type_client tc USING (id_type_client)
GROUP BY 1, 2, 3, 4, 5;

-- ----------------------------------------------------------------------------- STRATÉGIQUE
CREATE MATERIALIZED VIEW IF NOT EXISTS mart.conso_mois_zone AS
SELECT d.annee, d.annee_mois, f.id_zone, sum(f.kwh) AS kwh, sum(f.montant_estime) AS montant_estime
FROM dw.fait_consommation f JOIN dw.dim_date d USING (id_date)
GROUP BY d.annee, d.annee_mois, f.id_zone
WITH NO DATA;

-- ----------------------------------------------------------------------------- TECHNIQUE
CREATE OR REPLACE VIEW mart.incidents_zone_mois AS
SELECT z.id_zone, z.quartier, z.commune, r.nom_region, d.annee_mois,
       count(*)                                         AS nb_coupures_client,
       count(DISTINCT i.id_groupe)                      AS nb_incidents,
       count(DISTINCT i.id_groupe) FILTER (WHERE i.type_incident = 'COUPURE_COLLECTIVE') AS nb_incidents_collectifs,
       round(sum(i.duree_minutes * i.nb_clients_impactes), 0)  AS minutes_client_perdues,
       round(avg(i.duree_minutes), 1)                   AS duree_moyenne_min,
       count(*) FILTER (WHERE i.niveau_gravite = 'ELEVEE') AS nb_gravite_elevee
FROM dw.fait_incidents i
JOIN dw.dim_zone z USING (id_zone)
JOIN dw.dim_region r USING (id_region)
JOIN dw.dim_date d ON d.id_date = i.id_date_debut
GROUP BY 1, 2, 3, 4, 5;

-- ----------------------------------------------------------------------------- OPÉRATIONNEL
-- Consommation hebdomadaire par COMPTEUR (code source, et non clé de substitution :
-- avec le SCD2, un changement de statut changerait la clé et couperait la série).
CREATE MATERIALIZED VIEW IF NOT EXISTS mart.conso_hebdo_compteur AS
SELECT c.code_compteur, d.debut_semaine, d.annee_semaine,
       sum(f.kwh)                                  AS kwh_semaine,
       count(*)                                    AS nb_mesures,
       count(DISTINCT d.date)                      AS nb_jours,
       bool_and(c.statut = 'ACTIF')                AS actif_toute_la_semaine
FROM dw.fait_consommation f
JOIN dw.dim_compteur c USING (id_compteur)
JOIN dw.dim_date d USING (id_date)
GROUP BY c.code_compteur, d.debut_semaine, d.annee_semaine
WITH NO DATA;
CREATE INDEX IF NOT EXISTS ix_mart_hebdo ON mart.conso_hebdo_compteur (code_compteur, debut_semaine);

-- Règle : semaine complète (≥ 90 % des 336 demi-heures), compteur ACTIF toute la semaine,
-- consommation < 30 % de la moyenne des 4 semaines précédentes (elles-mêmes complètes).
CREATE OR REPLACE VIEW mart.compteurs_suspects AS
WITH hebdo AS (
    SELECT *, AVG(kwh_semaine) OVER (PARTITION BY code_compteur ORDER BY debut_semaine
                                     ROWS BETWEEN 4 PRECEDING AND 1 PRECEDING) AS moy_4s,
              COUNT(*) OVER (PARTITION BY code_compteur ORDER BY debut_semaine
                             ROWS BETWEEN 4 PRECEDING AND 1 PRECEDING) AS nb_sem_ref
    FROM mart.conso_hebdo_compteur
    WHERE nb_jours = 7 AND nb_mesures >= 0.9 * 336
)
SELECT h.code_compteur, h.debut_semaine, h.annee_semaine,
       round(h.kwh_semaine, 1) AS kwh_semaine, round(h.moy_4s, 1) AS moy_4_semaines,
       round(100 * (1 - h.kwh_semaine / h.moy_4s), 1) AS baisse_pct,
       cl.code_client, cl.nom_client, tc.code_segment, z.quartier, z.commune, r.nom_region
FROM hebdo h
JOIN dw.dim_compteur c ON c.code_compteur = h.code_compteur AND c.est_courant
JOIN dw.dim_client cl ON cl.id_client = c.id_client
JOIN dw.dim_type_client tc ON tc.id_type_client = cl.id_type_client
JOIN dw.dim_zone z ON z.id_zone = cl.id_zone_adresse
JOIN dw.dim_region r ON r.id_region = z.id_region
WHERE h.nb_sem_ref = 4 AND h.moy_4s > 1 AND h.actif_toute_la_semaine
  AND h.kwh_semaine < 0.3 * h.moy_4s;

-- Première semaine de détection par compteur (liste de contrôle terrain)
CREATE OR REPLACE VIEW mart.compteurs_a_controler AS
SELECT DISTINCT ON (code_compteur) *, count(*) OVER (PARTITION BY code_compteur) AS nb_semaines_signalees
FROM mart.compteurs_suspects
ORDER BY code_compteur, debut_semaine;

-- ----------------------------------------------------------------------------- KPI MENSUELS
CREATE OR REPLACE VIEW mart.kpi_mois AS
WITH conso AS (
    SELECT d.annee_mois, min(d.date) AS debut_mois,
           sum(a.kwh) / 1000 AS conso_mwh,
           sum(a.montant_estime) AS ca_fcfa,
           sum(a.kwh) FILTER (WHERE NOT t.est_heure_pleine) / sum(a.kwh) AS part_hc,
           (sum(a.kwh) FILTER (WHERE t.est_pointe) / sum(a.nb_mesures) FILTER (WHERE t.est_pointe))
             / (sum(a.kwh) / sum(a.nb_mesures)) AS facteur_pointe
    FROM mart.fc_jour_zone_segment_temps a
    JOIN dw.dim_date d USING (id_date) JOIN dw.dim_temps t USING (id_temps)
    GROUP BY d.annee_mois
), qs AS (
    SELECT annee_mois, sum(minutes_client_perdues) AS minutes, sum(nb_coupures_client) AS coupures
    FROM mart.incidents_zone_mois GROUP BY annee_mois
), susp AS (
    SELECT to_char(debut_semaine, 'YYYY-MM') AS annee_mois, count(DISTINCT code_compteur) AS nb
    FROM mart.compteurs_suspects GROUP BY 1
), clients AS (SELECT count(*) AS n FROM dw.dim_client),
   actifs AS (SELECT count(*) AS n FROM dw.dim_compteur WHERE est_courant AND statut <> 'RESILIE')
SELECT c.annee_mois,
       round(c.conso_mwh, 1)                                            AS conso_mwh,
       round(n1.conso_mwh, 1)                                           AS conso_n1_mwh,
       round(100 * (c.conso_mwh - n1.conso_mwh) / n1.conso_mwh, 1)      AS variation_n1_pct,
       round(100 * c.part_hc, 1)                                        AS part_hc_pct,
       round(c.facteur_pointe, 2)                                       AS facteur_pointe,
       round(c.ca_fcfa / 1e6, 1)                                        AS ca_millions_fcfa,
       round(coalesce(q.minutes, 0) / cl.n, 1)                          AS saidi_min_client,
       round(coalesce(q.coupures, 0)::numeric / cl.n, 2)                AS saifi_coupures_client,
       round(100.0 * coalesce(s.nb, 0) / a.n, 2)                        AS taux_suspects_pct
FROM conso c
LEFT JOIN conso n1 ON n1.debut_mois = (c.debut_mois - interval '1 year')::date
LEFT JOIN qs q ON q.annee_mois = c.annee_mois
LEFT JOIN susp s ON s.annee_mois = c.annee_mois
CROSS JOIN clients cl CROSS JOIN actifs a
ORDER BY c.annee_mois;

-- ----------------------------------------------------------------------------- rafraîchissement
CREATE OR REPLACE FUNCTION mart.rafraichir()
RETURNS text LANGUAGE plpgsql AS $$
DECLARE
    t0 timestamptz := clock_timestamp();
BEGIN
    REFRESH MATERIALIZED VIEW mart.fc_jour_zone_segment_temps;
    REFRESH MATERIALIZED VIEW mart.conso_mois_zone;
    REFRESH MATERIALIZED VIEW mart.conso_hebdo_compteur;
    ANALYZE mart.fc_jour_zone_segment_temps;
    ANALYZE mart.conso_mois_zone;
    ANALYZE mart.conso_hebdo_compteur;
    RETURN 'Datamarts rafraîchis en ' || round(extract(epoch FROM clock_timestamp() - t0)) || ' s';
END $$;

GRANT USAGE ON SCHEMA mart TO lecteur_bi;
GRANT SELECT ON ALL TABLES IN SCHEMA mart TO lecteur_bi;
