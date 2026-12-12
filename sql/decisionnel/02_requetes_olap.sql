-- =============================================================================
-- Partie D : analyse OLAP en SQL (6 questions métier)
-- Exécution : make olap   (ou : docker exec -i sg-postgres psql -U smartgrid -d smartgrid < ce fichier)
-- =============================================================================
\pset footer off
\pset null '-'
SET search_path = dw, mart, public;

-- -----------------------------------------------------------------------------
\echo '=== 1. Consommation par région, zone et mois, avec sous-totaux et total (ROLLUP) - année 2025 ==='
-- ROLLUP(a, b, c) calcule les regroupements (a,b,c), (a,b), (a) et () : détail, total par zone,
-- total par région et total général. GROUPING() indique les lignes de sous-total.
-- -----------------------------------------------------------------------------
SELECT CASE WHEN GROUPING(r.nom_region) = 1 THEN 'TOTAL GÉNÉRAL' ELSE r.nom_region END AS region,
       CASE WHEN GROUPING(r.nom_region) = 1 THEN ''
            WHEN GROUPING(z.quartier) = 1 THEN 'Total ' || r.nom_region ELSE z.quartier END AS zone,
       CASE WHEN GROUPING(d.annee_mois) = 1 AND GROUPING(z.quartier) = 0 THEN 'Total zone'
            ELSE d.annee_mois END AS mois,
       round(sum(f.kwh) / 1000, 1) AS conso_mwh
FROM fait_consommation f
JOIN dim_date d USING (id_date)
JOIN dim_zone z USING (id_zone)
JOIN dim_region r USING (id_region)
WHERE f.id_date BETWEEN 20250101 AND 20251231   -- filtre DIRECT sur la clé de partition : élagage
GROUP BY ROLLUP (r.nom_region, z.quartier, d.annee_mois)
HAVING GROUPING(d.annee_mois) = 1               -- pour l'affichage : totaux par zone, région, général
ORDER BY GROUPING(r.nom_region), r.nom_region, GROUPING(z.quartier), conso_mwh DESC;
-- Retirer la ligne HAVING pour obtenir aussi le détail mensuel de chaque zone (≈ 500 lignes).

-- -----------------------------------------------------------------------------
\echo '=== 2. Segment de clientèle x tranche horaire (CUBE) : où et quand se situe la pointe ? ==='
-- CUBE(a, b) calcule toutes les combinaisons : (a,b), (a), (b) et ().
-- On rapporte la consommation à la durée de la tranche (puissance moyenne appelée, en MW).
-- -----------------------------------------------------------------------------
SELECT coalesce(tc.code_segment, 'TOUS SEGMENTS') AS segment,
       coalesce(t.tranche, 'TOUTE LA JOURNÉE')    AS tranche,
       round(sum(a.kwh) / 1000, 0)                AS conso_mwh,
       round(100 * sum(a.kwh) / sum(sum(a.kwh)) OVER (PARTITION BY GROUPING(tc.code_segment), GROUPING(t.tranche)), 1)
                                                  AS part_pct,
       round(sum(a.kwh) / (count(DISTINCT a.id_date) * count(DISTINCT t.id_temps) * 0.5) / 1000, 2)
                                                  AS puissance_moyenne_mw
FROM mart.fc_jour_zone_segment_temps a
JOIN dim_temps t USING (id_temps)
JOIN dim_type_client tc USING (id_type_client)
JOIN dim_date d USING (id_date)
WHERE d.annee = 2025
GROUP BY CUBE (tc.code_segment, t.tranche)
ORDER BY GROUPING(tc.code_segment), tc.code_segment, GROUPING(t.tranche), min(t.ordre_tranche);

-- -----------------------------------------------------------------------------
\echo '=== 3. Corrélation entre température et consommation (CORR), par segment ==='
-- Deux niveaux. JOURNALIER (jours ouvrés seulement) : consommation du jour vs température
-- du jour ; isole l'effet de la météo. HORAIRE : mélange deux effets, la chaleur ET le
-- rythme d'activité (bureaux et commerces ouverts aux heures les plus chaudes, ménages
-- actifs le soir quand il fait plus frais) : à interpréter avec prudence.
-- -----------------------------------------------------------------------------
WITH jour AS (
    SELECT tc.code_segment, z.commune, d.date, sum(a.kwh) AS kwh
    FROM mart.fc_jour_zone_segment_temps a
    JOIN dim_zone z USING (id_zone) JOIN dim_type_client tc USING (id_type_client) JOIN dim_date d USING (id_date)
    WHERE d.est_jour_ouvre                                   -- même type de jour : on isole l'effet météo
    GROUP BY 1, 2, 3
), meteo_jour AS (
    SELECT ville, date_heure::date AS date, avg(temperature_c) AS t_moy, max(temperature_c) AS t_max
    FROM dim_meteo GROUP BY 1, 2
), heure AS (
    SELECT tc.code_segment, z.commune, d.date + t.heure_debut AS instant, sum(a.kwh) AS kwh
    FROM mart.fc_jour_zone_segment_temps a
    JOIN dim_zone z USING (id_zone) JOIN dim_type_client tc USING (id_type_client)
    JOIN dim_date d USING (id_date) JOIN dim_temps t USING (id_temps)
    GROUP BY 1, 2, 3
)
SELECT j.code_segment,
       round(corr(j.kwh, m.t_moy)::numeric, 3)  AS corr_journaliere_t_moyenne,
       round(corr(j.kwh, m.t_max)::numeric, 3)  AS corr_journaliere_t_max,
       (SELECT round(corr(h.kwh, me.temperature_c)::numeric, 3)
          FROM heure h JOIN dim_meteo me ON me.ville = h.commune AND me.date_heure = date_trunc('hour', h.instant)
         WHERE h.code_segment = j.code_segment)  AS corr_horaire
FROM jour j JOIN meteo_jour m ON m.ville = j.commune AND m.date = j.date
GROUP BY j.code_segment
ORDER BY corr_journaliere_t_moyenne DESC;

-- -----------------------------------------------------------------------------
\echo '=== 4. Les 5 zones les plus touchées par les coupures, par région (RANK) - année 2025 ==='
-- Critère : minutes de coupure subies par les clients (base du SAIDI), rapportées au nombre de clients.
-- -----------------------------------------------------------------------------
WITH par_zone AS (
    SELECT r.nom_region, z.quartier, z.commune,
           count(*)                                AS coupures_client,
           count(DISTINCT i.id_groupe)             AS incidents,
           round(sum(i.duree_minutes * i.nb_clients_impactes) / 60) AS heures_client_perdues,
           round(sum(i.duree_minutes * i.nb_clients_impactes) / nullif(cl.nb_clients, 0) / 60, 1) AS saidi_heures
    FROM fait_incidents i
    JOIN dim_zone z USING (id_zone) JOIN dim_region r USING (id_region)
    JOIN (SELECT id_zone_adresse AS id_zone, count(*) AS nb_clients FROM dim_client GROUP BY 1) cl USING (id_zone)
    WHERE i.id_date_debut BETWEEN 20250101 AND 20251231
    GROUP BY r.nom_region, z.quartier, z.commune, cl.nb_clients
), classement AS (
    SELECT *, RANK() OVER (PARTITION BY nom_region ORDER BY saidi_heures DESC) AS rang
    FROM par_zone
)
SELECT nom_region, rang, quartier, commune, incidents, coupures_client, heures_client_perdues, saidi_heures
FROM classement WHERE rang <= 5
ORDER BY nom_region, rang;

-- -----------------------------------------------------------------------------
\echo '=== 5. Détection d''anomalies : chute hebdomadaire de plus de 70 % (AVG OVER ROWS BETWEEN) ==='
-- Adaptations du squelette du sujet, justifiées dans le rapport :
--   * regroupement par CODE du compteur (et non par sa clé de substitution, qui change à
--     chaque version SCD2 et couperait la série) ;
--   * seules les semaines complètes sont comparées (sinon une semaine de 3 jours paraît en chute) ;
--   * le compteur doit être ACTIF toute la semaine (une suspension pour impayé n'est pas une fraude).
-- -----------------------------------------------------------------------------
WITH hebdo AS (
    SELECT c.code_compteur, d.debut_semaine, SUM(f.kwh) AS kwh_sem, count(*) AS nb_mesures,
           count(DISTINCT d.date) AS nb_jours, bool_and(c.statut = 'ACTIF') AS actif
    FROM fait_consommation f
    JOIN dim_compteur c USING (id_compteur)
    JOIN dim_date d USING (id_date)
    GROUP BY c.code_compteur, d.debut_semaine
), glissant AS (
    SELECT *, AVG(kwh_sem) OVER (PARTITION BY code_compteur ORDER BY debut_semaine
                                 ROWS BETWEEN 4 PRECEDING AND 1 PRECEDING) AS moy_4s
    FROM hebdo
    WHERE nb_jours = 7 AND nb_mesures >= 0.9 * 336
)
SELECT code_compteur, debut_semaine, round(kwh_sem, 1) AS kwh_semaine, round(moy_4s, 1) AS moy_4_semaines,
       round(100 * (1 - kwh_sem / moy_4s), 0) AS baisse_pct
FROM glissant
WHERE actif AND moy_4s > 1 AND kwh_sem < 0.3 * moy_4s
ORDER BY debut_semaine, code_compteur
LIMIT 25;
-- Version complète et enrichie (client, zone) : vue mart.compteurs_suspects / mart.compteurs_a_controler.

-- -----------------------------------------------------------------------------
\echo '=== 6. Gain de performance : requête 1 sans puis avec vue matérialisée (EXPLAIN ANALYZE) ==='
-- -----------------------------------------------------------------------------
\echo '--- 6a. SANS vue matérialisée, filtre sur dim_date.annee : les 18 partitions sont lues (51 M lignes) ---'
EXPLAIN (ANALYZE, COSTS OFF, SUMMARY ON)
SELECT r.nom_region, z.quartier, d.annee_mois, sum(f.kwh)
FROM fait_consommation f JOIN dim_date d USING (id_date) JOIN dim_zone z USING (id_zone) JOIN dim_region r USING (id_region)
WHERE d.annee = 2025
GROUP BY ROLLUP (r.nom_region, z.quartier, d.annee_mois);

\echo '--- 6a bis. SANS vue matérialisée, filtre direct sur id_date : seules les 12 partitions de 2025 sont lues ---'
EXPLAIN (ANALYZE, COSTS OFF, SUMMARY ON)
SELECT r.nom_region, z.quartier, d.annee_mois, sum(f.kwh)
FROM fait_consommation f JOIN dim_date d USING (id_date) JOIN dim_zone z USING (id_zone) JOIN dim_region r USING (id_region)
WHERE f.id_date BETWEEN 20250101 AND 20251231
GROUP BY ROLLUP (r.nom_region, z.quartier, d.annee_mois);

\echo '--- 6b. AVEC la vue matérialisée mart.conso_mois_zone (pré-agrégée par mois et zone) ---'
EXPLAIN (ANALYZE, COSTS OFF, SUMMARY ON)
SELECT r.nom_region, z.quartier, m.annee_mois, sum(m.kwh)
FROM mart.conso_mois_zone m JOIN dim_zone z USING (id_zone) JOIN dim_region r USING (id_region)
WHERE m.annee = 2025
GROUP BY ROLLUP (r.nom_region, z.quartier, m.annee_mois);

\echo '--- 6c. Élagage de partitions : une requête sur mars 2025 ne lit qu''une partition ---'
EXPLAIN (COSTS OFF)
SELECT sum(kwh) FROM fait_consommation WHERE id_date BETWEEN 20250301 AND 20250331;
