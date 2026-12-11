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

## Avancement

| Étape | Dossier | État |
|---|---|---|
| 1. Générateur de données | `generateur/` | ✅ fait |
| 2. Infrastructure Docker (Kafka, Cassandra, Redis, PostgreSQL) | `docker-compose.yml`, `docker/` | ✅ fait |
| 3. Partie A : modèle Cassandra, chargement, Redis | `nosql/` | ✅ fait (à exécuter) |
| 4. Circuit temps réel : simulateur, consommateur, alertes | `kafka/` | à venir |
| 5. Partie B : entrepôt PostgreSQL (DDL, SCD2, partitions) | `sql/` | à venir |
| 6. Partie C : ETL incrémental et contrôle qualité | `etl/` | à venir |
| 7. Partie D : OLAP, KPI, Power BI, note de synthèse | `sql/`, `powerbi/`, `docs/` | à venir |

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
make cassandra-requetes     # Q1 à Q4 avec des valeurs choisies dans vos données
make redis-reconstruire     # état courant Redis reconstruit depuis Cassandra
make redis-demo             # démonstration commentée des structures Redis
```

Détails et justifications : [`docs/rapport/partie_A_nosql.md`](docs/rapport/partie_A_nosql.md).

Les données sont écrites dans `data/`, qui est exclu de Git. Grâce à la graine fixe
(`--graine 42`), chaque membre du groupe régénère exactement les mêmes données.

Voir [`generateur/README.md`](generateur/README.md) pour le détail des fichiers produits.
