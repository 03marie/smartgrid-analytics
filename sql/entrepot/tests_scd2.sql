-- =============================================================================
-- Démonstration du SCD type 2 (pour le rapport). Tout se passe dans une transaction
-- annulée à la fin (ROLLBACK) : l'entrepôt n'est pas modifié.
--   docker exec -i sg-postgres psql -U smartgrid -d smartgrid < sql/entrepot/tests_scd2.sql
-- =============================================================================
\pset footer off
BEGIN;
SET search_path = dw, public;

-- Données minimales de démonstration
INSERT INTO dim_region VALUES (99, 'TST', 'Région test', 'Ville test', 'SUD') ON CONFLICT DO NOTHING;
INSERT INTO dim_zone VALUES (999, 'Z999', 'Quartier test', 'Ville test', 'Mixte', 6.4, 2.4, 99) ON CONFLICT DO NOTHING;
INSERT INTO dim_type_client VALUES (9, 'ADMINISTRATION', 'Administration', 'BT') ON CONFLICT DO NOTHING;
INSERT INTO dim_client (code_client, nom_client, id_type_client, id_zone_adresse)
SELECT 'CLI-TEST', 'Mairie de test', (SELECT id_type_client FROM dim_type_client WHERE code_segment = 'ADMINISTRATION'), 999;

\echo '=== 1. SCD2 sur le statut du compteur : pose, panne (maintenance), remise en service ==='
SELECT dw.scd2_compteur('CPT-TEST', (SELECT id_client FROM dim_client WHERE code_client = 'CLI-TEST'),
                        'SG-T300', 'TRI', 36::smallint, DATE '2023-08-17', 'ACTIF', DATE '2023-08-17') AS version_1;
SELECT dw.scd2_compteur('CPT-TEST', (SELECT id_client FROM dim_client WHERE code_client = 'CLI-TEST'),
                        'SG-T300', 'TRI', 36::smallint, DATE '2023-08-17', 'EN_MAINTENANCE', DATE '2025-03-24') AS version_2;
SELECT dw.scd2_compteur('CPT-TEST', (SELECT id_client FROM dim_client WHERE code_client = 'CLI-TEST'),
                        'SG-T300', 'TRI', 36::smallint, DATE '2023-08-17', 'ACTIF', DATE '2025-03-25') AS version_3;
-- Rejouer le même état ne crée pas de version (idempotent)
SELECT dw.scd2_compteur('CPT-TEST', (SELECT id_client FROM dim_client WHERE code_client = 'CLI-TEST'),
                        'SG-T300', 'TRI', 36::smallint, DATE '2023-08-17', 'ACTIF', DATE '2025-03-25') AS meme_version;

SELECT id_compteur, code_compteur, statut, date_debut, date_fin, est_courant
FROM dim_compteur WHERE code_compteur = 'CPT-TEST' ORDER BY date_debut;

\echo '=== Quelle version pour une mesure du 24 mars 2025 à 10 h ? ==='
SELECT c.id_compteur, c.statut FROM dim_compteur c
WHERE c.id_compteur = dw.version_compteur('CPT-TEST', TIMESTAMP '2025-03-24 10:00');

\echo '=== 2. SCD2 sur le tarif : hausse du 1er juillet 2025 ==='
SELECT dw.scd2_tarif('TST_DOM', 'Tarif test', 'MENAGE', 115, 95, '22:00', '06:00', DATE '2024-01-01') AS v1;
SELECT dw.scd2_tarif('TST_DOM', 'Tarif test', 'MENAGE', 121, 99, '22:00', '06:00', DATE '2025-07-01') AS v2;
SELECT id_tarif, code_tarif, prix_kwh_hp, prix_kwh_hc, date_debut, date_fin, est_courant
FROM dim_tarif WHERE code_tarif = 'TST_DOM' ORDER BY date_debut;

\echo '=== Valorisation de 10 kWh en heures pleines, avant et après la hausse ==='
SELECT m.instant, t.prix_kwh_hp, 10 * t.prix_kwh_hp AS montant_fcfa
FROM (VALUES (TIMESTAMP '2025-06-30 19:00'), (TIMESTAMP '2025-07-01 19:00')) AS m(instant)
JOIN dim_tarif t ON t.id_tarif = dw.version_tarif('TST_DOM', m.instant);

\echo '=== Sans SCD2 (simple mise à jour du prix), juin serait revalorisé au nouveau prix : ==='
SELECT 10 * 121 AS montant_juin_faux_sans_scd2, 10 * 115 AS montant_juin_correct;

ROLLBACK;
