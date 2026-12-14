# SmartGrid Analytics

Projet de Master 2 Data Science (IMSP) : *Système informatique et Big Data Analytics*.
Chaîne complète, des compteurs intelligents jusqu'aux tableaux de bord de la direction :

```
CIRCUIT TEMPS RÉEL   Simulateur -> Kafka -> consommateur Python (règles) -> Redis + alertes + Cassandra
CIRCUIT DÉCISIONNEL  Cassandra + CSV -> ETL Python -> PostgreSQL (staging -> dw flocon) -> datamarts -> Power BI
```

Données : **option B (simulées)**. 2 000 compteurs répartis entre Cotonou, Abomey-Calavi,
Porto-Novo et Parakou, avec une mesure toutes les 30 minutes de **juillet 2024 à décembre 2025**
(18 mois, pour pouvoir comparer le second semestre 2025 au second semestre 2024 : N / N-1).

## Livrables

| Livrable | Fichier |
|---|---|
| Rapport de projet (16 pages + annexe, questions de réflexion incluses) | [`docs/livrables/Rapport_SmartGrid_Analytics.pdf`](docs/livrables/Rapport_SmartGrid_Analytics.pdf) (et `.docx`) |
| Note de synthèse pour le directeur général | [`docs/livrables/Note_synthese_DG_SmartGrid.pdf`](docs/livrables/Note_synthese_DG_SmartGrid.pdf) (et `.docx`) |
| Fiches des indicateurs (KPI) | [`docs/livrables/Fiches_KPI.md`](docs/livrables/Fiches_KPI.md) |
| Fichier Power BI | [`powerbi/smartgrid.pbix`](powerbi/smartgrid.pbix) |
| Scripts CQL (création, insertion, requêtes Q1 à Q4) et Redis | `nosql/cassandra/`, `nosql/redis/` |
| DDL de l'entrepôt, ETL, requêtes OLAP | `sql/`, `etl/` |

Réalisé par **DAKO Ulrich** et **SOMALON Marie-Grégory**, Master 2 Data Science, IMSP, 2026-2027.

## Avancement

| Étape | Dossier | État |
|---|---|---|
| 1. Générateur de données | `generateur/` | ✅ fait |
| 2. Infrastructure Docker (Kafka, Cassandra, Redis, PostgreSQL) | `docker-compose.yml`, `docker/` | ✅ fait |
| 3. Partie A : modèle Cassandra, chargement, Redis | `nosql/` | ✅ fait |
| 4. Circuit temps réel : simulateur, moteur de règles, historisation, alertes | `temps_reel/` | ✅ fait |
| 5. Partie B : entrepôt PostgreSQL (DDL, SCD2, partitions) | `sql/entrepot/`, `docs/modele/` | ✅ fait |
| 6. Partie C : ETL incrémental et contrôle qualité | `etl/`, `sql/etl/` | ✅ fait |
| 7. Partie D : besoins, KPI, OLAP, datamarts | `sql/decisionnel/` | ✅ fait |
| 8. Power BI : modèle, 45 mesures DAX, 4 pages + page de descente | `powerbi/smartgrid.pbix` | ✅ fait |
| 9. Rapport final, note de synthèse, fiches KPI | `docs/livrables/` | ✅ fait |

## Démarrage rapide (Linux)

Première installation (Docker, Python) : voir [`docs/installation_linux.md`](docs/installation_linux.md).


```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Petit échantillon pour développer : 200 compteurs, janvier 2025 (moins d'une seconde)
python -m generateur --echantillon --sortie data_echantillon

# Jeu complet : 2 000 compteurs, juillet 2024 -> décembre 2025 (≈ 51 millions de mesures)
python -m generateur

# Contrôle visuel : graphiques dans docs/apercu_donnees/
python -m generateur.apercu

# Infrastructure
make demarrer     # Kafka, Cassandra, Redis, PostgreSQL
make verifier     # contrôle de santé (attendre environ 2 min pour Cassandra)
make              # liste de toutes les commandes
```

## Partie A : Cassandra et Redis

```bash
make cassandra-test         # schéma + référentiels + événements + janvier 2025 (≈ 2 min)
make cassandra-charger      # les 18 mois (reprend là où il s'est arrêté)
make cassandra-insertions   # script CQL d'insertion (exemples) puis Q1 à Q4
make captures-cassandra     # résultats de Q1 à Q4 enregistrés en images (docs/captures/)
make cassandra-requetes     # Q1 à Q4 avec des valeurs choisies dans vos données
make redis-reconstruire     # état courant Redis reconstruit depuis Cassandra
make redis-demo             # démonstration commentée des structures Redis
```

Détails et justifications : [`docs/rapport/partie_A_nosql.md`](docs/rapport/partie_A_nosql.md).

## Circuit temps réel (Kafka)

```bash
make temps-reel             # rejoue le 6 août 2025 (6 h -> 18 h) en environ 2 minutes
make temps-reel-panne       # scénario « chute anormale » (panne d'un compteur, mars 2025)
make alertes-lister         # alertes actives
make alertes-acquitter ID=<id_alerte> PAR="Nom"
make outils                 # Kafka UI sur http://localhost:8080 pour voir les messages
```

Journaux : `data/logs/`. Bilan chiffré : `data/logs/bilan_temps_reel.json`.
Détails : [`docs/rapport/circuit_temps_reel.md`](docs/rapport/circuit_temps_reel.md).

Les données sont écrites dans `data/`, qui est exclu de Git. Grâce à la graine fixe
(`--graine 42`), chaque membre du groupe régénère exactement les mêmes données.

Voir [`generateur/README.md`](generateur/README.md) pour le détail des fichiers produits.

## Partie B : entrepôt PostgreSQL

```bash
make entrepot-creer         # schéma dw : 9 dimensions, 2 faits (consommation partitionnée par mois)
make entrepot-scd2-demo     # démonstration du SCD type 2 (statut compteur, tarif)
make entrepot-doc           # dictionnaire de données + schéma (docs/modele/)
make psql                   # terminal SQL
```

Schéma du modèle : [`docs/modele/modele_entrepot.png`](docs/modele/modele_entrepot.png) ·
dictionnaire : [`docs/modele/dictionnaire_donnees.md`](docs/modele/dictionnaire_donnees.md) ·
justifications : [`docs/rapport/partie_B_entrepot.md`](docs/rapport/partie_B_entrepot.md).

## Partie C : ETL

```bash
make etl                    # incrémental : charge les mois pas encore chargés (≈ 1 h la première fois)
make etl-mois MOIS=2025-03  # recharge un mois précis (sans doublon)
make etl-rapport            # rapport qualité : docs/qualite/rapport_qualite.md
```

Journal des lots : table `etl.etl_log` ; contrôles : `etl.controle_qualite`.
Justifications : [`docs/rapport/partie_C_etl.md`](docs/rapport/partie_C_etl.md).

## Partie D : décisionnel

```bash
make datamarts              # vues matérialisées du schéma mart (≈ 2 min)
make olap                   # 6 requêtes OLAP (ROLLUP, CUBE, CORR, RANK, anomalies, EXPLAIN ANALYZE)
make kpi                    # KPI mensuels
make evaluer-detection      # précision / rappel de la détection d'anomalies
```

Besoins, fiches KPI et lecture des résultats : [`docs/rapport/partie_D_decisionnel.md`](docs/rapport/partie_D_decisionnel.md).

## Power BI (sous Windows)

```bash
make export-powerbi         # sous Linux : data/export/kit_powerbi.zip (≈ 50 Mo)
```
Puis suivre [`powerbi/GUIDE_POWERBI.md`](powerbi/GUIDE_POWERBI.md) : restauration PostgreSQL,
modèle, mesures DAX ([`powerbi/mesures_dax.md`](powerbi/mesures_dax.md)), thème et maquettes
des 3 tableaux de bord ([`powerbi/maquettes/`](powerbi/maquettes/)).
