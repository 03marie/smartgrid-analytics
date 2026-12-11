#!/bin/bash
# Création idempotente des topics Kafka du projet (exécuté par le service kafka-init).
set -euo pipefail
BOOT="kafka:29092"
KT=/opt/kafka/bin/kafka-topics.sh

creer() {   # nom  partitions  rétention_en_jours
  "$KT" --bootstrap-server "$BOOT" --create --if-not-exists \
        --topic "$1" --partitions "$2" --replication-factor 1 \
        --config retention.ms=$(( $3 * 24 * 3600 * 1000 ))
  echo "  topic $1 : $2 partition(s), rétention $3 j"
}

echo "Création des topics SmartGrid..."
# Clé des messages = id_compteur : tous les messages d'un compteur vont dans la même
# partition, ce qui garantit leur ordre (indispensable pour COUPURE -> RETOUR_TENSION).
creer smartgrid.mesures     3  7    # mesures demi-horaires
creer smartgrid.evenements  3  7    # COUPURE, RETOUR_TENSION, ALERTE_SURCONSO
creer smartgrid.alertes     1  30   # alertes produites par le moteur de règles
creer smartgrid.rejets      1  30   # messages invalides isolés (dead letter queue)

"$KT" --bootstrap-server "$BOOT" --list
