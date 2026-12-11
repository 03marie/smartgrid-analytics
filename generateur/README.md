# Générateur de données simulées (option B)

## Options

| Option | Défaut | Rôle |
|---|---|---|
| `--compteurs` | 2000 | nombre de compteurs |
| `--debut` / `--fin` | 2024-07-01 / 2025-12-31 | période (dates incluses) |
| `--graine` | 42 | graine aléatoire (mêmes données à chaque exécution) |
| `--sortie` | `data` | dossier de sortie |
| `--format` | parquet | format des mesures : `parquet` ou `csv` (gzip) |
| `--echantillon` | — | raccourci : 200 compteurs sur janvier 2025 |

Les autres hypothèses (taux de coupures, part de fraudes, tarifs, profils, etc.) se trouvent
dans `config.py`, `profils.py` et `referentiels.py`. **Ce sont des hypothèses de simulation**,
à présenter comme telles dans le rapport.

Avec les valeurs par défaut (18 mois, de juillet 2024 à décembre 2025), la génération prend environ
15 secondes et produit environ 51 millions de mesures (≈ 200 Mo en Parquet) et environ 100 000 événements.
Les 18 mois permettent de comparer le second semestre 2025 au second semestre 2024 (KPI N / N-1).

## Fichiers produits

### `data/raw/referentiels/` : sources CSV de l'ETL

| Fichier | Contenu | Utilisé pour |
|---|---|---|
| `regions.csv` | 4 régions (départements) | Dim_Région |
| `zones.csv` | 34 quartiers : commune, région, type, coordonnées GPS | Dim_Zone, carte Power BI |
| `types_client.csv` | Ménage, Commerce, Administration, Industrie | Dim_TypeClient |
| `clients.csv` | 1 874 clients fictifs (un non-ménage peut avoir plusieurs compteurs) | Dim_Client |
| `compteurs.csv` | modèle, raccordement, puissance souscrite, tarif, date de pose | Dim_Compteur |
| `compteurs_statuts.csv` | historique ACTIF / SUSPENDU / EN_MAINTENANCE / RESILIE avec date d'effet | **SCD type 2** sur le statut |
| `tarifs.csv` | prix HP/HC par tarif, **révisés au 01/07/2025** ; heures creuses 22 h → 6 h | **SCD type 2** sur Dim_Tarif |
| `jours_feries.csv` | jours fériés du Bénin (fêtes musulmanes : dates approximatives) | Dim_Date |
| `meteo_horaire.csv` | température, humidité, pluie, catégorie, par ville et par heure | Dim_Météo |

### `data/raw/mesures/mesures_AAAA-MM.parquet` : à charger dans Cassandra

`id_compteur, horodatage, kwh, tension`. `horodatage` indique le **début** de la demi-heure,
en heure locale du Bénin (UTC+1). `kwh` est l'énergie consommée pendant cette demi-heure.

### `data/raw/evenements/evenements_AAAA-MM.csv` : événements émis par les compteurs

`id_evenement` (UUID), `id_compteur`, `type_evenement` (`COUPURE`, `RETOUR_TENSION`,
`ALERTE_SURCONSO`), `horodatage_production`, `horodatage_reception`, `valeur`, `unite`,
`version_format`. C'est le format de message prévu pour Kafka.

### `data/verite_terrain/` : **à NE PAS utiliser dans l'ETL**

Ces fichiers décrivent ce qui s'est « réellement » passé. Ils servent uniquement à **évaluer**
les détections dans le rapport (précision et rappel) :
`zones_fragiles.csv`, `coupures_reelles.csv` (avec la cause), `anomalies_compteurs.csv`
(fraudes et pannes), `silences_compteurs.csv`, `valeurs_aberrantes.csv`,
`compteurs_profil_cache.csv`.

## Ce qui est injecté volontairement

| Phénomène | Où le retrouver dans le projet |
|---|---|
| Profils horaires distincts par segment, effet des jours fériés et des week-ends | CUBE segment × tranche horaire, facteur de pointe |
| Effet de la chaleur (climatisation) et saisons sud/nord | CORR température × consommation |
| 6 zones fragiles (environ 3 fois plus de coupures), plus de coupures les jours d'orage | SAIDI/SAIFI, RANK des zones, recommandation de maintenance |
| Chute de tension à la pointe du soir dans les zones fragiles | Analyse technique |
| 2 % de fraudes (chute durable de 75 à 95 %) et 1 % de compteurs bloqués | Requête d'anomalies, tableau de bord des pertes |
| Suspensions pour impayé et résiliations | SCD2 ; **explique la plupart des faux positifs** de la détection d'anomalies |
| Mesures manquantes (isolées) et compteurs silencieux (6 h à 5 jours) | Politique d'interpolation de l'ETL, alerte « compteur silencieux » |
| Valeurs aberrantes (kWh négatifs, kWh × 100, tension 999,9 V) | Contrôle qualité de l'ETL |
| Mesures et événements en double, événements tardifs, retours de tension perdus | Idempotence, incidents non clos |
| Croissance de la demande (+3 %/an) et compteurs posés en cours d'année | Tendances |

**Premier test** : la requête d'anomalies du sujet (chute hebdomadaire de plus de 70 % par rapport
à la moyenne des 4 semaines précédentes), appliquée au jeu complet, retrouve 58 des 60 anomalies
réelles. Sur les 44 faux positifs, 41 correspondent à des compteurs suspendus ou résiliés.
Croiser la détection avec le statut du compteur (SCD2) les élimine : c'est un bon argument pour le rapport.
