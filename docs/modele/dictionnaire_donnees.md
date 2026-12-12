# Dictionnaire de données : entrepôt SmartGrid Analytics (schéma `dw`)

Généré automatiquement depuis les commentaires du DDL (`python sql/documenter_entrepot.py`).

Légende : **PK** clé primaire, **FK** clé étrangère, ✔ = obligatoire (NOT NULL).

## `dw.fait_consommation`

Snapshot périodique : consommation d'un compteur par demi-heure (partitionné par mois)

| Colonne | Type | Clé | Oblig. | Description |
|---|---|---|---|---|
| `id_date` | integer | PK FK → `dim_date.id_date` | ✔ | Jour (clé dim_date, AAAAMMJJ) ; clé de partitionnement |
| `id_temps` | smallint | PK FK → `dim_temps.id_temps` | ✔ | Demi-heure (clé dim_temps) |
| `id_compteur` | integer | PK FK → `dim_compteur.id_compteur` | ✔ | Version du compteur valide à l'horodatage (SCD2) |
| `id_client` | integer | FK → `dim_client.id_client` | ✔ | Client titulaire (raccourci vers dim_client) |
| `id_zone` | smallint | FK → `dim_zone.id_zone` | ✔ | Zone d'installation du compteur (raccourci vers dim_zone) |
| `id_tarif` | integer | FK → `dim_tarif.id_tarif` | ✔ | Version du tarif valide à l'horodatage (SCD2) |
| `id_meteo` | integer | FK → `dim_meteo.id_meteo` |  | Météo de la ville à l'heure de la mesure |
| `horodatage` | timestamp without time zone |  | ✔ | Début de la demi-heure (heure locale) |
| `kwh` | numeric(10,3) |  | ✔ | MESURE : énergie consommée pendant la demi-heure (kWh) |
| `montant_estime` | numeric(12,2) |  | ✔ | MESURE : kwh x prix HP ou HC de la version de tarif (FCFA) |
| `est_heure_pleine` | boolean |  | ✔ | Vrai si la demi-heure est en heures pleines |
| `tension_v` | numeric(5,1) |  |  | Tension mesurée (V) ; 0 = coupure pendant toute la demi-heure |
| `qualite` | character varying(10) |  | ✔ | MESURE (valeur reçue), INTERPOLE (trou comblé) ou CORRIGE (aberration remplacée) |
| `id_lot` | integer |  |  | Lot ETL ayant chargé la ligne (traçabilité, etl.etl_log) |

## `dw.fait_incidents`

Fait transactionnel : une coupure subie par un compteur

| Colonne | Type | Clé | Oblig. | Description |
|---|---|---|---|---|
| `id_incident` | uuid | PK | ✔ | Identifiant de l'incident (identique à Cassandra, déterministe) |
| `id_date_debut` | integer | FK → `dim_date.id_date` | ✔ | Jour de début de la coupure (clé dim_date) |
| `id_temps_debut` | smallint | FK → `dim_temps.id_temps` | ✔ | Demi-heure de début (clé dim_temps) |
| `id_compteur` | integer | FK → `dim_compteur.id_compteur` | ✔ | Version du compteur au début de la coupure (SCD2) |
| `id_client` | integer | FK → `dim_client.id_client` | ✔ | Client impacté |
| `id_zone` | smallint | FK → `dim_zone.id_zone` | ✔ | Zone de la coupure |
| `id_meteo` | integer | FK → `dim_meteo.id_meteo` |  | Météo au début de la coupure (analyse coupures / orages) |
| `date_debut` | timestamp without time zone |  | ✔ | Horodatage de la coupure (production du compteur) |
| `date_fin` | timestamp without time zone |  |  | Horodatage du retour de tension (null si inconnu) |
| `duree_minutes` | numeric(8,2) |  |  | MESURE : durée de la coupure (min) ; estimée si duree_estimee |
| `nb_clients_impactes` | smallint |  | ✔ | MESURE : clients impactés par cette ligne (1 par point de livraison) |
| `statut` | character varying(16) |  | ✔ | CLOS, OUVERT ou CLOTURE_INCONNUE (retour de tension perdu) |
| `duree_estimee` | boolean |  | ✔ | Vrai si la durée a été estimée par l'ETL à partir des mesures |
| `type_incident` | character varying(20) |  | ✔ | COUPURE_INDIVIDUELLE ou COUPURE_COLLECTIVE |
| `niveau_gravite` | character varying(7) |  | ✔ | FAIBLE, MOYENNE ou ELEVEE (taille du groupe et durée) |
| `id_groupe` | uuid |  | ✔ | Incident collectif auquel appartient la coupure |
| `nb_compteurs_groupe` | smallint |  | ✔ | Nombre de compteurs coupés dans le même incident collectif |
| `id_lot` | integer |  |  | Lot ETL ayant chargé la ligne |

## `dw.dim_date`

Calendrier (généré par script) ; à marquer comme table de dates dans Power BI

| Colonne | Type | Clé | Oblig. | Description |
|---|---|---|---|---|
| `id_date` | integer | PK | ✔ | Clé AAAAMMJJ (lisible et triable) |
| `date` | date |  | ✔ | Date du jour |
| `jour` | smallint |  | ✔ | Jour du mois (1 à 31) |
| `jour_semaine` | smallint |  | ✔ | Jour de la semaine ISO : 1 = lundi, 7 = dimanche |
| `nom_jour` | character varying(10) |  | ✔ | Nom du jour en français |
| `semaine` | smallint |  | ✔ | Numéro de semaine ISO |
| `annee_semaine` | character varying(8) |  | ✔ | Année ISO et semaine, ex. 2025-S07 |
| `debut_semaine` | date |  | ✔ | Date du lundi de la semaine |
| `mois` | smallint |  | ✔ | Mois (1 à 12) |
| `nom_mois` | character varying(10) |  | ✔ | Nom du mois en français |
| `annee_mois` | character varying(7) |  | ✔ | Année et mois, ex. 2025-03 |
| `trimestre` | smallint |  | ✔ | Trimestre (1 à 4) |
| `libelle_trimestre` | character varying(7) |  | ✔ | Année et trimestre, ex. 2025-T1 |
| `annee` | smallint |  | ✔ | Année civile |
| `est_jour_ouvre` | boolean |  | ✔ | Vrai du lundi au vendredi hors jours fériés |
| `est_ferie` | boolean |  | ✔ | Vrai si jour férié au Bénin (chargé par l'ETL depuis jours_feries.csv) |
| `libelle_ferie` | character varying(60) |  |  | Nom du jour férié |
| `saison_sud` | character varying(30) |  | ✔ | Saison climatique dans le Sud du Bénin |

## `dw.dim_temps`

Demi-heure de la journée (48 lignes, générées par script)

| Colonne | Type | Clé | Oblig. | Description |
|---|---|---|---|---|
| `id_temps` | smallint | PK | ✔ | Numéro de la demi-heure : 0 = 00:00-00:30 ... 47 = 23:30-24:00 |
| `heure_debut` | time without time zone |  | ✔ | Heure de début de la demi-heure |
| `heure` | smallint |  | ✔ | Heure (0 à 23) |
| `minute` | smallint |  | ✔ | Minute de début (0 ou 30) |
| `libelle` | character varying(13) |  | ✔ | Libellé, ex. 18:30-19:00 |
| `tranche` | character varying(20) |  | ✔ | Nuit, Matin, Journée, Après-midi, Pointe du soir, Soirée |
| `ordre_tranche` | smallint |  | ✔ | Ordre de tri des tranches (1 à 6) |
| `est_heure_pleine` | boolean |  | ✔ | Faux entre 22:00 et 06:00 (heures creuses) |
| `est_pointe` | boolean |  | ✔ | Vrai pendant la pointe du soir (18:00-22:00) |

## `dw.dim_compteur`

Compteur intelligent ; SCD type 2 sur le statut (une ligne par version)

| Colonne | Type | Clé | Oblig. | Description |
|---|---|---|---|---|
| `id_compteur` | integer | PK | ✔ | Clé de substitution de la VERSION du compteur |
| `code_compteur` | character varying(12) |  | ✔ | Identifiant source du compteur (CPT-000001), commun à toutes ses versions |
| `id_client` | integer | FK → `dim_client.id_client` | ✔ | Client titulaire (clé étrangère) |
| `modele` | character varying(20) |  | ✔ | Modèle du compteur |
| `type_raccordement` | character varying(4) |  | ✔ | MONO (monophasé), TRI (triphasé) ou MT (moyenne tension) |
| `puissance_souscrite_kva` | smallint |  | ✔ | Puissance souscrite en kVA |
| `date_pose` | date |  | ✔ | Date de pose du compteur |
| `statut` | character varying(15) |  | ✔ | Statut pendant la période de validité de la version |
| `date_debut` | date |  | ✔ | Début de validité de la version (inclus) |
| `date_fin` | date |  | ✔ | Fin de validité de la version (exclue) ; 9999-12-31 si courante |
| `est_courant` | boolean |  | ✔ | Vrai pour la version actuellement en vigueur |

## `dw.dim_client`

Client (titulaire du contrat) ; flocon vers dim_type_client

| Colonne | Type | Clé | Oblig. | Description |
|---|---|---|---|---|
| `id_client` | integer | PK | ✔ | Clé de substitution du client |
| `code_client` | character varying(12) |  | ✔ | Identifiant source du client (CLI-00001) |
| `nom_client` | character varying(80) |  | ✔ | Nom du client (fictif) |
| `id_type_client` | smallint | FK → `dim_type_client.id_type_client` | ✔ | Segment du client (clé étrangère, flocon) |
| `id_zone_adresse` | smallint | FK → `dim_zone.id_zone` | ✔ | Zone de l'adresse du client |
| `date_souscription` | date |  |  | Date de souscription du contrat |

## `dw.dim_type_client`

Segment de clientèle

| Colonne | Type | Clé | Oblig. | Description |
|---|---|---|---|---|
| `id_type_client` | smallint | PK | ✔ | Clé du segment |
| `code_segment` | character varying(15) |  | ✔ | MENAGE, COMMERCE, ADMINISTRATION ou INDUSTRIE |
| `libelle_segment` | character varying(40) |  | ✔ | Libellé affichable du segment |
| `niveau_tension` | character varying(2) |  | ✔ | BT (basse tension) ou MT (moyenne tension) |

## `dw.dim_zone`

Zone de distribution (quartier) ; flocon vers dim_region

| Colonne | Type | Clé | Oblig. | Description |
|---|---|---|---|---|
| `id_zone` | smallint | PK | ✔ | Clé de la zone (identique à la source, stable) |
| `code_zone` | character varying(5) |  | ✔ | Code de la zone (Z001...) |
| `quartier` | character varying(40) |  | ✔ | Nom du quartier |
| `commune` | character varying(40) |  | ✔ | Commune du quartier |
| `type_zone` | character varying(20) |  | ✔ | Résidentiel, Résidentiel aisé, Mixte, Commercial, Administratif, Industriel |
| `latitude` | numeric(8,5) |  |  | Latitude approximative (carte Power BI) |
| `longitude` | numeric(8,5) |  |  | Longitude approximative (carte Power BI) |
| `id_region` | smallint | FK → `dim_region.id_region` | ✔ | Région de la zone (clé étrangère, flocon) |

## `dw.dim_region`

Région (département) : niveau supérieur de la hiérarchie géographique

| Colonne | Type | Clé | Oblig. | Description |
|---|---|---|---|---|
| `id_region` | smallint | PK | ✔ | Clé de la région (identique à la source, stable) |
| `code_region` | character varying(3) |  | ✔ | Code court du département (LIT, ATL, OUE, BOR) |
| `nom_region` | character varying(40) |  | ✔ | Nom du département |
| `chef_lieu` | character varying(40) |  | ✔ | Commune principale couverte par le projet |
| `zone_climatique` | character varying(4) |  | ✔ | SUD (deux saisons des pluies) ou NORD (une saison, harmattan) |

## `dw.dim_tarif`

Grille tarifaire ; SCD type 2 : chaque révision de prix crée une nouvelle version

| Colonne | Type | Clé | Oblig. | Description |
|---|---|---|---|---|
| `id_tarif` | integer | PK | ✔ | Clé de substitution de la VERSION du tarif |
| `code_tarif` | character varying(10) |  | ✔ | Code du tarif (BT_DOM, BT_PRO, BT_ADM, MT_IND) |
| `libelle_tarif` | character varying(60) |  | ✔ | Libellé du tarif |
| `segment` | character varying(15) |  | ✔ | Segment de clientèle auquel le tarif s'applique |
| `prix_kwh_hp` | numeric(8,2) |  | ✔ | Prix du kWh en heures pleines (FCFA, fictif) |
| `prix_kwh_hc` | numeric(8,2) |  | ✔ | Prix du kWh en heures creuses (FCFA, fictif) |
| `heure_debut_hc` | time without time zone |  | ✔ | Début des heures creuses (22:00) |
| `heure_fin_hc` | time without time zone |  | ✔ | Fin des heures creuses (06:00) |
| `devise` | character(3) |  | ✔ | Devise (XOF = franc CFA) |
| `date_effet` | date |  | ✔ | Date d'effet de la grille dans la source |
| `date_debut` | date |  | ✔ | Début de validité de la version (inclus) |
| `date_fin` | date |  | ✔ | Fin de validité (exclue) ; 9999-12-31 si courante |
| `est_courant` | boolean |  | ✔ | Vrai pour la version en vigueur |

## `dw.dim_meteo`

Conditions météo horaires par ville

| Colonne | Type | Clé | Oblig. | Description |
|---|---|---|---|---|
| `id_meteo` | integer | PK | ✔ | Clé de substitution |
| `ville` | character varying(40) |  | ✔ | Ville (commune) de la station |
| `date_heure` | timestamp without time zone |  | ✔ | Début de l'heure d'observation |
| `temperature_c` | numeric(4,1) |  | ✔ | Température (°C) |
| `humidite_pct` | smallint |  | ✔ | Humidité relative (%) |
| `precipitations_mm` | numeric(5,1) |  | ✔ | Précipitations sur l'heure (mm) |
| `categorie` | character varying(12) |  | ✔ | Dégagé, Nuageux, Pluvieux, Orageux ou Harmattan |
| `tranche_temperature` | character varying(10) |  |  | Classe de température (calculée) pour les analyses |
