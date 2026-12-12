-- =============================================================================
-- Requêtes Q1 à Q4 (Partie A) : valeurs choisies automatiquement dans vos données
-- Exécution : docker exec -i sg-cassandra cqlsh < nosql/cassandra/requetes_exemples.cql
-- ou, en interactif : docker exec -it sg-cassandra cqlsh  puis copier-coller.
-- =============================================================================
USE smartgrid;
PAGING OFF;

-- Q1 : courbe de charge de CPT-000244 le 2025-12-04 (Akpakpa)
--      Ce jour-là, une coupure commence à 17:15 : la tension tombe à 0 V
--      pendant la pointe du soir (la demi-heure du début n'est coupée qu'en partie).
--      Une seule partition lue : (id_compteur, jour).
SELECT horodatage, kwh, tension
FROM mesures_par_compteur_jour
WHERE id_compteur = 'CPT-000244' AND jour = '2025-12-04';

-- Q2 : compteurs de la zone 14 (Akassato, Abomey-Calavi)
--      Les colonnes STATIC (quartier, commune, région) sont stockées une fois par partition.
SELECT id_compteur, quartier, segment, puissance_souscrite_kva, statut
FROM compteurs_par_zone
WHERE id_zone = 14;

SELECT COUNT(*) AS nb_compteurs FROM compteurs_par_zone WHERE id_zone = 14;

-- Q3 : coupures en région Littoral le 2025-07-09 (jour le plus touché de la période)
SELECT horodatage, id_compteur, quartier
FROM coupures_par_region_jour
WHERE nom_region = 'Littoral' AND jour = '2025-07-09';

SELECT COUNT(*) AS nb_coupures FROM coupures_par_region_jour
WHERE nom_region = 'Littoral' AND jour = '2025-07-09';

-- Q4 : consommation journalière du client CLI-00003 (Mairie de Cotonou, 2 compteurs) en 2025-03
SELECT jour, id_compteur, kwh_total, nb_mesures, nb_valeurs_rejetees
FROM conso_journaliere_client
WHERE id_client = 'CLI-00003' AND mois = '2025-03';

-- Total du mois pour ce client : agrégat calculé DANS une seule partition (autorisé)
SELECT SUM(kwh_total) AS kwh_mois FROM conso_journaliere_client
WHERE id_client = 'CLI-00003' AND mois = '2025-03';

-- -----------------------------------------------------------------------------
-- Bonus pour le rapport
-- -----------------------------------------------------------------------------
-- Historique des derniers événements d'un compteur (tri décroissant)
SELECT horodatage_production, type_evenement, valeur
FROM evenements_par_compteur
WHERE id_compteur = 'CPT-000244' AND mois = '2025-12' LIMIT 10;

-- Incidents de la zone 1 en 2025-12 (coupure + retour = un incident)
SELECT date_debut, id_compteur, duree_min, statut, type_incident, niveau_gravite, nb_compteurs_groupe
FROM incidents_par_zone
WHERE id_zone = 1 AND mois = '2025-12' LIMIT 15;

-- CONTRE-EXEMPLE (à montrer dans le rapport) : Cassandra REFUSE cette requête
-- (erreur « ALLOW FILTERING ») car la clé de partition est incomplète : il manque le jour.
-- Il faudrait parcourir toutes les partitions du cluster, ce que le modèle évite justement.
-- L'erreur affichée à la fin de l'exécution est donc ATTENDUE.
SELECT * FROM mesures_par_compteur_jour WHERE id_compteur = 'CPT-000244';
