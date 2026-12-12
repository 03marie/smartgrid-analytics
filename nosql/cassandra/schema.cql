-- =============================================================================
-- SmartGrid Analytics : modèle Cassandra (Partie A)
-- Principe : UNE TABLE PAR REQUÊTE. On part des accès, pas des entités.
-- Pas de jointure en Cassandra : les informations utiles sont dupliquées
-- (dénormalisation) dans chaque table qui en a besoin.
-- Heures : heure locale du Bénin stockée telle quelle (cqlsh affiche +0000).
--
-- Exécution : docker exec -i sg-cassandra cqlsh < nosql/cassandra/schema.cql
-- (le chargeur Python l'exécute aussi automatiquement)
-- =============================================================================

-- Un seul nœud en développement : facteur de réplication 1.
-- En production : NetworkTopologyStrategy avec RF = 3 par centre de données,
-- lectures/écritures en LOCAL_QUORUM (tolère la perte d'un nœud).
CREATE KEYSPACE IF NOT EXISTS smartgrid
  WITH replication = {'class': 'SimpleStrategy', 'replication_factor': 1}
  AND durable_writes = true;

-- -----------------------------------------------------------------------------
-- Q1 : courbe de charge d'un compteur pour une journée donnée
-- Partition (id_compteur, jour) : exactement 48 lignes, taille bornée (~3 Ko).
-- Une partition par compteur seul grossirait sans fin (17 520 lignes par an).
-- Tri par horodatage croissant : la courbe sort déjà dans l'ordre.
-- TWCS : stratégie de compaction adaptée aux séries temporelles (données
-- écrites une fois, jamais modifiées, regroupées par fenêtres de temps).
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS smartgrid.mesures_par_compteur_jour (
    id_compteur  text,
    jour         date,
    horodatage   timestamp,      -- début de la demi-heure
    kwh          double,         -- énergie consommée pendant la demi-heure (valeur brute)
    tension      double,         -- tension mesurée (V), 0 = pas d'alimentation
    PRIMARY KEY ((id_compteur, jour), horodatage)
) WITH CLUSTERING ORDER BY (horodatage ASC)
  AND compaction = {'class': 'TimeWindowCompactionStrategy',
                    'compaction_window_unit': 'DAYS', 'compaction_window_size': 7}
  AND comment = 'Q1 - courbe de charge d''un compteur sur une journée';

-- -----------------------------------------------------------------------------
-- Q2 : lister tous les compteurs d'une zone
-- Partition id_zone : 34 partitions de 20 à 150 compteurs.
-- Colonnes STATIC : le nom du quartier, de la commune et de la région est
-- stocké une seule fois par partition (identique pour toutes les lignes).
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS smartgrid.compteurs_par_zone (
    id_zone                  int,
    id_compteur              text,
    code_zone                text STATIC,
    quartier                 text STATIC,
    commune                  text STATIC,
    nom_region               text STATIC,
    id_client                text,
    segment                  text,
    modele                   text,
    type_raccordement        text,
    puissance_souscrite_kva  int,
    code_tarif               text,
    date_pose                date,
    statut                   text,
    PRIMARY KEY ((id_zone), id_compteur)
) WITH comment = 'Q2 - compteurs d''une zone';

-- -----------------------------------------------------------------------------
-- Q3 : coupures survenues dans une région un jour donné
-- Partition (nom_region, jour) : quelques dizaines de lignes en moyenne,
-- quelques centaines un jour d'orage. id_evenement dans la clé : un même
-- événement reçu deux fois écrase la même ligne (idempotence).
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS smartgrid.coupures_par_region_jour (
    nom_region            text,
    jour                  date,
    horodatage            timestamp,     -- horodatage de production (compteur)
    id_evenement          uuid,
    id_compteur           text,
    id_zone               int,
    quartier              text,
    horodatage_reception  timestamp,
    PRIMARY KEY ((nom_region, jour), horodatage, id_evenement)
) WITH CLUSTERING ORDER BY (horodatage ASC, id_evenement ASC)
  AND comment = 'Q3 - coupures d''une région pour un jour';

-- -----------------------------------------------------------------------------
-- Q4 : consommation journalière d'un client sur un mois
-- Pré-agrégée au chargement : sans cela, il faudrait 30 requêtes par compteur
-- (une par partition de Q1) et additionner côté application.
-- Partition (id_client, mois) : 28 à 31 lignes par compteur du client.
-- Pas de type COUNTER : un rechargement additionnerait deux fois ; une valeur
-- calculée puis écrite (upsert) reste juste quel que soit le nombre de reprises.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS smartgrid.conso_journaliere_client (
    id_client              text,
    mois                   text,          -- 'AAAA-MM'
    jour                   date,
    id_compteur            text,
    kwh_total              double,        -- somme des demi-heures valides
    nb_mesures             int,           -- 48 si journée complète
    nb_valeurs_rejetees    int,           -- kWh négatifs ou physiquement impossibles
    kwh_max_demi_heure     double,
    PRIMARY KEY ((id_client, mois), jour, id_compteur)
) WITH CLUSTERING ORDER BY (jour ASC, id_compteur ASC)
  AND comment = 'Q4 - consommation journalière d''un client sur un mois';

-- -----------------------------------------------------------------------------
-- Historique des événements d'un compteur (architecture hybride)
-- Partition (id_compteur, mois), tri décroissant : les plus récents d'abord.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS smartgrid.evenements_par_compteur (
    id_compteur            text,
    mois                   text,
    horodatage_production  timestamp,
    id_evenement           uuid,
    type_evenement         text,          -- COUPURE, RETOUR_TENSION, ALERTE_SURCONSO
    horodatage_reception   timestamp,
    valeur                 double,
    unite                  text,
    version_format         text,
    PRIMARY KEY ((id_compteur, mois), horodatage_production, id_evenement)
) WITH CLUSTERING ORDER BY (horodatage_production DESC, id_evenement ASC)
  AND comment = 'Historique des événements d''un compteur';

-- -----------------------------------------------------------------------------
-- Incidents (coupure + retour de tension = un incident) par zone et par mois
-- Source de Fait_Incidents pour l'ETL. Grain : un incident par compteur coupé ;
-- id_groupe rassemble les coupures simultanées d'une même zone (incident collectif).
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS smartgrid.incidents_par_zone (
    id_zone               int,
    mois                  text,           -- mois de début de l'incident
    date_debut            timestamp,
    id_incident           uuid,
    id_compteur           text,
    date_fin              timestamp,      -- null si non clos
    duree_min             double,
    statut                text,           -- CLOS, OUVERT, CLOTURE_INCONNUE
    type_incident         text,           -- COUPURE_INDIVIDUELLE, COUPURE_COLLECTIVE
    niveau_gravite        text,           -- FAIBLE, MOYENNE, ELEVEE
    source_detection      text,           -- COMPTEUR (événement reçu)
    id_groupe             uuid,
    nb_compteurs_groupe   int,
    id_evenement_coupure  uuid,
    id_evenement_retour   uuid,
    PRIMARY KEY ((id_zone, mois), date_debut, id_incident)
) WITH CLUSTERING ORDER BY (date_debut ASC, id_incident ASC)
  AND comment = 'Incidents par zone et par mois';

-- -----------------------------------------------------------------------------
-- Alertes (circuit temps réel) : trace durable, Redis ne garde que les alertes actives
-- Partition jour : quelques dizaines à quelques centaines d'alertes par jour.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS smartgrid.alertes_par_jour (
    jour                  date,
    horodatage_detection  timestamp,
    id_alerte             uuid,
    type_alerte           text,           -- SURCONSOMMATION, COUPURE_COLLECTIVE, COMPTEUR_SILENCIEUX, CHUTE_ANORMALE
    gravite               text,
    id_compteur           text,
    id_zone               int,
    message               text,
    statut                text,           -- ENVOYEE, ACQUITTEE
    canaux                list<text>,
    envoyee_le            timestamp,      -- heure réelle de l'envoi
    acquittee_le          timestamp,
    acquittee_par         text,
    PRIMARY KEY ((jour), horodatage_detection, id_alerte)
) WITH CLUSTERING ORDER BY (horodatage_detection DESC, id_alerte ASC)
  AND comment = 'Historique des alertes';

-- -----------------------------------------------------------------------------
-- Journal de chargement (reprise sans double traitement)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS smartgrid.journal_chargement (
    source      text,
    fichier     text,
    statut      text,
    nb_lignes   bigint,
    debut       timestamp,
    fin         timestamp,
    PRIMARY KEY ((source), fichier)
);
