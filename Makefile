# Raccourcis du projet. Taper `make` pour voir la liste.
SHELL := /bin/bash
.DEFAULT_GOAL := aide
.PHONY: captures-cassandra cassandra-insertions aide demarrer outils arreter verifier journaux etat reinitialiser donnees echantillon \
        cassandra-schema cassandra-test cassandra-charger cassandra-requetes cqlsh redis-reconstruire redis-demo redis-cli \
        temps-reel temps-reel-panne alertes-lister alertes-acquitter \
        entrepot-creer entrepot-scd2-demo entrepot-doc psql \
        etl etl-mois etl-rapport datamarts olap evaluer-detection kpi export-powerbi

aide:  ## Affiche cette aide
	@grep -E '^[a-z_-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-20s %s\n", $$1, $$2}'

demarrer:  ## Démarre Kafka, Cassandra, Redis et PostgreSQL
	docker compose up -d
	@echo "Cassandra met 1 à 2 minutes à démarrer. Ensuite : make verifier"

outils:  ## Démarre aussi Kafka UI (localhost:8080) et pgAdmin (localhost:5050)
	docker compose --profile outils up -d

arreter:  ## Arrête les services (les données sont conservées)
	docker compose --profile outils stop

verifier:  ## Contrôle que chaque service répond
	@./docker/verifier.sh

journaux:  ## Journaux des 10 dernières minutes de tous les services
	docker compose logs --since 10m

etat:  ## État et mémoire des conteneurs
	docker compose ps
	docker stats --no-stream

reinitialiser:  ## ATTENTION : supprime conteneurs ET données des bases
	@read -p "Supprimer toutes les données des bases ? (oui/non) " r; [ "$$r" = "oui" ]
	docker compose --profile outils down -v

donnees:  ## Génère le jeu complet (2 000 compteurs, juil. 2024 -> déc. 2025)
	python -m generateur

echantillon:  ## Génère un petit jeu de test (200 compteurs, janvier 2025)
	python -m generateur --echantillon --sortie data_echantillon

# ---------------------------------------------------------------- Partie A : NoSQL
cassandra-schema:  ## Crée le keyspace et les tables Cassandra
	python -m nosql.charger_cassandra --schema

cassandra-test:  ## Charge référentiels, événements et UN mois de mesures (2025-01)
	python -m nosql.charger_cassandra --mois 2025-01

cassandra-charger:  ## Charge tout l'historique (reprend où il s'était arrêté)
	python -m nosql.charger_cassandra --tout

cassandra-insertions:  ## Script CQL d'insertion (compteur de démonstration) et requêtes Q1 à Q4
	docker exec -i sg-cassandra cqlsh < nosql/cassandra/insertions_exemples.cql

captures-cassandra:  ## Exécute Q1 à Q4 et enregistre les résultats en images (docs/captures/)
	python -m nosql.captures_cassandra

cassandra-requetes:  ## Prépare puis exécute les requêtes Q1 à Q4
	python -m nosql.preparer_requetes
	-docker exec -i sg-cassandra cqlsh < nosql/cassandra/requetes_exemples.cql
	@echo "(L'erreur ALLOW FILTERING ci-dessus est le contre-exemple attendu.)"

cqlsh:  ## Ouvre un terminal CQL interactif
	docker exec -it sg-cassandra cqlsh -k smartgrid

redis-reconstruire:  ## Reconstruit l'état courant Redis depuis Cassandra (INSTANT="AAAA-MM-JJ HH:MM")
	python -m nosql.reconstruire_redis $(if $(INSTANT),--instant "$(INSTANT)")

redis-demo:  ## Script de démonstration des commandes Redis
	./nosql/redis/commandes_redis.sh

redis-cli:  ## Ouvre un terminal Redis interactif
	docker exec -it sg-redis redis-cli

# ---------------------------------------------------------------- Circuit temps réel (Kafka)
temps-reel:  ## Démo temps réel : 6 août 2025, 6 h -> 18 h, en 2 minutes (DEBUT=, DUREE=, VITESSE=)
	python -m temps_reel.demo --debut "$(or $(DEBUT),2025-08-06 06:00)" --duree $(or $(DUREE),12) --vitesse $(or $(VITESSE),360)

temps-reel-panne:  ## Démo « chute anormale » : panne d'un compteur, 9-10 mars 2025 (environ 5 min)
	python -m temps_reel.demo --debut "2025-03-09 00:00" --duree 42 --vitesse 540

alertes-lister:  ## Liste les alertes actives
	python -m temps_reel.service_alertes --lister

alertes-acquitter:  ## Acquitte une alerte : make alertes-acquitter ID=<id_alerte> PAR="Nom"
	python -m temps_reel.service_alertes --acquitter $(ID) --par "$(or $(PAR),responsable d'exploitation)"

# ---------------------------------------------------------------- Partie B : entrepôt PostgreSQL
PSQL = docker exec -i sg-postgres psql -U smartgrid -d smartgrid -v ON_ERROR_STOP=1

entrepot-creer:  ## Crée le schéma dw : dimensions, Dim_Date/Dim_Temps, faits partitionnés, SCD2
	@for f in sql/entrepot/01_dimensions.sql sql/entrepot/02_dim_date_temps.sql sql/entrepot/03_faits.sql sql/entrepot/04_scd2.sql; do \
		echo "== $$f"; $(PSQL) -q < $$f || exit 1; done
	@$(PSQL) -c "SELECT count(*) AS tables_dw FROM information_schema.tables WHERE table_schema = 'dw' AND table_name NOT LIKE 'fait_consommation_%'"

entrepot-scd2-demo:  ## Démonstration du SCD type 2 (sans modifier l'entrepôt)
	$(PSQL) -q < sql/entrepot/tests_scd2.sql

entrepot-doc:  ## Dictionnaire de données et schéma du modèle (docs/modele/)
	python sql/documenter_entrepot.py

psql:  ## Ouvre un terminal SQL sur l'entrepôt
	docker exec -it sg-postgres psql -U smartgrid -d smartgrid

# ---------------------------------------------------------------- Partie C : ETL
etl:  ## ETL incrémental : Cassandra + CSV -> entrepôt (mois pas encore chargés)
	python -u -m etl 2>&1 | tee -a data/logs/etl.log

etl-mois:  ## (Re)charge un ou plusieurs mois : make etl-mois MOIS="2025-01 2025-02"
	python -u -m etl --mois $(MOIS) 2>&1 | tee -a data/logs/etl.log

etl-rapport:  ## Régénère le rapport qualité (docs/qualite/rapport_qualite.md)
	python -m etl --rapport

# ---------------------------------------------------------------- Partie D : décisionnel
datamarts:  ## Crée et rafraîchit les datamarts (schéma mart, vues matérialisées)
	$(PSQL) -q < sql/decisionnel/01_datamarts.sql
	$(PSQL) -c "SELECT mart.rafraichir()"

olap:  ## Exécute les 6 requêtes OLAP (résultats dans data/logs/resultats_olap.txt)
	$(PSQL) < sql/decisionnel/02_requetes_olap.sql 2>&1 | tee data/logs/resultats_olap.txt

kpi:  ## Affiche les KPI mensuels (mart.kpi_mois)
	$(PSQL) -c "SELECT * FROM mart.kpi_mois"

evaluer-detection:  ## Précision / rappel de la détection d'anomalies (vérité terrain)
	python sql/decisionnel/evaluer_detection.py

# ---------------------------------------------------------------- Power BI
export-powerbi:  ## Prépare le kit Power BI pour Windows (data/export/kit_powerbi.zip)
	./powerbi/exporter_pour_windows.sh
