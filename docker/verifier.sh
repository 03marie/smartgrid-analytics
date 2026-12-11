#!/bin/bash
# Vérifie que chaque service répond. Usage : ./docker/verifier.sh
OK="\e[32m✔\e[0m"; KO="\e[31m✘\e[0m"
echo "État des conteneurs :"
docker compose ps --format "  {{.Name}}\t{{.Status}}"
echo

verif() {   # libellé  commande
  if eval "$2" > /dev/null 2>&1; then echo -e "  $OK $1"; else echo -e "  $KO $1"; ECHEC=1; fi
}
ECHEC=0
echo "Tests de connexion :"
verif "PostgreSQL répond"                 "docker exec sg-postgres pg_isready -U smartgrid"
verif "PostgreSQL : schémas créés"        "docker exec sg-postgres psql -U smartgrid -d smartgrid -tAc \"select count(*) from pg_namespace where nspname in ('staging','dw','mart','etl')\" | grep -q 4"
verif "Redis répond (PING)"               "docker exec sg-redis redis-cli ping | grep -q PONG"
verif "Cassandra répond (cqlsh)"          "docker exec sg-cassandra cqlsh -e 'DESCRIBE KEYSPACES'"
verif "Kafka répond"                      "docker exec sg-kafka /opt/kafka/bin/kafka-broker-api-versions.sh --bootstrap-server localhost:9092"
verif "Kafka : 4 topics smartgrid créés"  "[ \$(docker exec sg-kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --list | grep -c '^smartgrid\.') -eq 4 ]"

echo
echo "Mémoire utilisée :"
docker stats --no-stream --format "  {{.Name}}\t{{.MemUsage}}" | grep sg- || true
echo
if [ $ECHEC -eq 0 ]; then echo -e "$OK Infrastructure prête."; else
  echo -e "$KO Un service ne répond pas. Cassandra peut mettre 2 minutes à démarrer : réessayez,"
  echo "  sinon consultez ses journaux : docker compose logs --tail 50 <service>"
fi
exit $ECHEC
