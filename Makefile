# Raccourcis du projet. Taper `make` pour voir la liste.
SHELL := /bin/bash
.DEFAULT_GOAL := aide
.PHONY: aide demarrer outils arreter verifier journaux etat reinitialiser donnees echantillon \
        cassandra-schema cassandra-test cassandra-charger cassandra-requetes cqlsh redis-reconstruire redis-demo redis-cli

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

cassandra-requetes:  ## Prépare puis exécute les requêtes Q1 à Q4
	python -m nosql.preparer_requetes
	docker exec -i sg-cassandra cqlsh < nosql/cassandra/requetes_exemples.cql

cqlsh:  ## Ouvre un terminal CQL interactif
	docker exec -it sg-cassandra cqlsh -k smartgrid

redis-reconstruire:  ## Reconstruit l'état courant Redis depuis Cassandra (INSTANT="AAAA-MM-JJ HH:MM")
	python -m nosql.reconstruire_redis $(if $(INSTANT),--instant "$(INSTANT)")

redis-demo:  ## Script de démonstration des commandes Redis
	./nosql/redis/commandes_redis.sh

redis-cli:  ## Ouvre un terminal Redis interactif
	docker exec -it sg-redis redis-cli
