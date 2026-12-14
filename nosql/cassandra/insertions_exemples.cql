-- =============================================================================
-- SmartGrid Analytics : script CQL d'insertion (exemples) et requêtes Q1 à Q4
-- =============================================================================
-- Le chargement complet (51 millions de mesures) passe par nosql/charger_cassandra.py,
-- qui envoie ces mêmes INSERT par lots. Ce script montre la forme des insertions sur un
-- compteur de démonstration, puis exécute les requêtes Q1 à Q4 sur ces lignes.
--
-- Les identifiants de démonstration (zone 999, CPT-DEMO-01, région « Démo ») ne
-- correspondent à aucun compteur réel : ils ne perturbent ni l'ETL ni les tableaux de bord.
-- Toutes les écritures sont des upserts : relancer le script ne crée aucun doublon.
--
-- Exécution : docker exec -i sg-cassandra cqlsh < nosql/cassandra/insertions_exemples.cql
-- =============================================================================

USE smartgrid;

-- ---------------------------------------------------------------- Q2 : compteur d'une zone
-- Les colonnes STATIC (quartier, commune, région) sont stockées une fois par partition.
INSERT INTO compteurs_par_zone (id_zone, code_zone, quartier, commune, nom_region)
VALUES (999, 'Z-DEMO', 'Quartier démo', 'Cotonou', 'Démo');

INSERT INTO compteurs_par_zone (id_zone, id_compteur, id_client, segment, modele, type_raccordement,
                                puissance_souscrite_kva, code_tarif, date_pose, statut)
VALUES (999, 'CPT-DEMO-01', 'CLI-DEMO-01', 'MENAGE', 'SG-200', 'MONOPHASE', 6, 'BT-MEN', '2023-05-12', 'ACTIF');

INSERT INTO compteurs_par_zone (id_zone, id_compteur, id_client, segment, modele, type_raccordement,
                                puissance_souscrite_kva, code_tarif, date_pose, statut)
VALUES (999, 'CPT-DEMO-02', 'CLI-DEMO-02', 'COMMERCE', 'SG-300', 'TRIPHASE', 15, 'BT-COM', '2022-11-03', 'ACTIF');

-- ---------------------------------------------------------------- Q1 : mesures demi-horaires
-- Un lot UNLOGGED ne regroupe que des lignes d'une même partition (compteur, jour).
BEGIN UNLOGGED BATCH
  INSERT INTO mesures_par_compteur_jour (id_compteur, jour, horodatage, kwh, tension)
  VALUES ('CPT-DEMO-01', '2025-06-15', '2025-06-15 18:00:00+0000', 0.42, 228.1);
  INSERT INTO mesures_par_compteur_jour (id_compteur, jour, horodatage, kwh, tension)
  VALUES ('CPT-DEMO-01', '2025-06-15', '2025-06-15 18:30:00+0000', 0.55, 227.6);
  INSERT INTO mesures_par_compteur_jour (id_compteur, jour, horodatage, kwh, tension)
  VALUES ('CPT-DEMO-01', '2025-06-15', '2025-06-15 19:00:00+0000', 0.61, 226.9);
  INSERT INTO mesures_par_compteur_jour (id_compteur, jour, horodatage, kwh, tension)
  VALUES ('CPT-DEMO-01', '2025-06-15', '2025-06-15 19:30:00+0000', 0.00, 0.0);
  INSERT INTO mesures_par_compteur_jour (id_compteur, jour, horodatage, kwh, tension)
  VALUES ('CPT-DEMO-01', '2025-06-15', '2025-06-15 20:00:00+0000', 0.58, 227.3);
APPLY BATCH;

-- ---------------------------------------------------------------- Q3 : coupure d'une région
-- L'identifiant de l'événement fait partie de la clé : un événement reçu deux fois
-- écrase la même ligne (écriture idempotente).
INSERT INTO coupures_par_region_jour (nom_region, jour, horodatage, id_evenement, id_compteur, id_zone,
                                      quartier, horodatage_reception)
VALUES ('Démo', '2025-06-15', '2025-06-15 19:24:00+0000', 5d1c7a3e-0b4f-4c2a-9a51-0f2e8d6b7c01,
        'CPT-DEMO-01', 999, 'Quartier démo', '2025-06-15 19:24:03+0000');

-- ---------------------------------------------------------------- Q4 : consommation journalière
-- Agrégat calculé au chargement puis écrit (upsert) : pas de type COUNTER, non idempotent.
INSERT INTO conso_journaliere_client (id_client, mois, jour, id_compteur, kwh_total, nb_mesures,
                                      nb_valeurs_rejetees, kwh_max_demi_heure)
VALUES ('CLI-DEMO-01', '2025-06', '2025-06-14', 'CPT-DEMO-01', 6.84, 48, 0, 0.63);
INSERT INTO conso_journaliere_client (id_client, mois, jour, id_compteur, kwh_total, nb_mesures,
                                      nb_valeurs_rejetees, kwh_max_demi_heure)
VALUES ('CLI-DEMO-01', '2025-06', '2025-06-15', 'CPT-DEMO-01', 6.21, 48, 0, 0.61);

-- ================================================================ requêtes Q1 à Q4
-- Chaque requête désigne une seule partition par sa clé complète.

-- Q1 : courbe de charge d'un compteur pour une journée
SELECT horodatage, kwh, tension FROM mesures_par_compteur_jour
WHERE id_compteur = 'CPT-DEMO-01' AND jour = '2025-06-15';

-- Q2 : compteurs d'une zone avec leur type de client
SELECT quartier, id_compteur, segment, statut FROM compteurs_par_zone WHERE id_zone = 999;

-- Q3 : coupures d'une région un jour donné, triées par heure
SELECT horodatage, id_compteur, quartier FROM coupures_par_region_jour
WHERE nom_region = 'Démo' AND jour = '2025-06-15';

-- Q4 : consommation journalière d'un client sur un mois
SELECT jour, id_compteur, kwh_total, nb_mesures FROM conso_journaliere_client
WHERE id_client = 'CLI-DEMO-01' AND mois = '2025-06';

-- ================================================================ nettoyage (facultatif)
-- DELETE FROM compteurs_par_zone WHERE id_zone = 999;
-- DELETE FROM mesures_par_compteur_jour WHERE id_compteur = 'CPT-DEMO-01' AND jour = '2025-06-15';
-- DELETE FROM coupures_par_region_jour WHERE nom_region = 'Démo' AND jour = '2025-06-15';
-- DELETE FROM conso_journaliere_client WHERE id_client = 'CLI-DEMO-01' AND mois = '2025-06';
