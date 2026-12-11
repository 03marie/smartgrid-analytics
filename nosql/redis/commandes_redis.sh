#!/bin/bash
# =============================================================================
# Partie A : script de commandes Redis (état courant du réseau)
# Démonstration commentée des 4 structures demandées par le sujet.
# Usage : ./nosql/redis/commandes_redis.sh     (Redis doit tourner : make demarrer)
#
# Les clés de démonstration utilisent le préfixe demo: pour ne pas se mélanger
# avec l'état reconstruit depuis Cassandra (préfixe sg:).
# =============================================================================
R() { echo "redis> $*"; docker exec -i sg-redis redis-cli "$@"; echo; }
titre() { echo; echo "=== $* ==="; echo; }

R DEL demo:compteur:CPT-000001 demo:alerte:A-0001 demo:top:conso:2025-12-31 demo:coupures:zone:Z005 > /dev/null

titre "1. HASH : dernière mesure et état de chaque compteur"
# Un Hash par compteur : lecture et mise à jour d'un champ en O(1), sans relire tout l'objet.
R HSET demo:compteur:CPT-000001 derniere_mesure "2025-12-31 23:30:00" kwh 0.365 tension 230.1 etat ALIMENTE id_zone 5
R HGETALL demo:compteur:CPT-000001
# Une coupure arrive : on ne modifie que les champs concernés
R HSET demo:compteur:CPT-000001 tension 0 etat COUPE
R HGET demo:compteur:CPT-000001 etat

titre "2. Alerte active avec expiration automatique (TTL de 24 h)"
# Redis supprime la clé tout seul après 86 400 s : pas de purge à programmer.
R HSET demo:alerte:A-0001 id_compteur CPT-000127 type ALERTE_SURCONSO kwh 1.49 gravite MOYENNE
R EXPIRE demo:alerte:A-0001 86400
R TTL demo:alerte:A-0001
# Variante en une seule commande pour une alerte simple (chaîne) :
R SET demo:alerte:A-0002 "CPT-000851 surconsommation 1.62 kWh" EX 86400
R TTL demo:alerte:A-0002

titre "3. SORTED SET : top 10 des plus gros consommateurs du jour"
# Le score est la consommation cumulée ; ZINCRBY l'augmente à chaque nouvelle mesure.
R ZADD demo:top:conso:2025-12-31 1317.0 CPT-000063 1273.1 CPT-000851 1119.0 CPT-001104 1004.4 CPT-000038 962.1 CPT-000731
R ZADD demo:top:conso:2025-12-31 881.5 CPT-001443 843.4 CPT-000581 793.6 CPT-001101 748.9 CPT-000342 596.9 CPT-001691 12.4 CPT-000001
R ZINCRBY demo:top:conso:2025-12-31 0.365 CPT-000001
R ZREVRANGE demo:top:conso:2025-12-31 0 9 WITHSCORES
R ZREVRANK demo:top:conso:2025-12-31 CPT-000001
R EXPIRE demo:top:conso:2025-12-31 172800

titre "4. Compteur de coupures en cours par zone (INCR / DECR)"
# Opérations atomiques : deux consommateurs Kafka peuvent incrémenter en même temps sans erreur.
R INCR demo:coupures:zone:Z005
R INCR demo:coupures:zone:Z005
R INCR demo:coupures:zone:Z005
R DECR demo:coupures:zone:Z005
R GET demo:coupures:zone:Z005

titre "5. État reconstruit depuis Cassandra (si python -m nosql.reconstruire_redis a été lancé)"
R HGETALL sg:meta:reconstruction
R HGETALL sg:compteur:CPT-000001
R SCARD sg:incidents:actifs
R ZCARD sg:alertes:actives
echo "Top 10 du jour reconstruit :"
CLE_TOP=$(docker exec -i sg-redis redis-cli --scan --pattern 'sg:top:conso:*' | head -1)
[ -n "$CLE_TOP" ] && R ZREVRANGE "$CLE_TOP" 0 9 WITHSCORES
echo "Zones avec des coupures en cours :"
for k in $(docker exec -i sg-redis redis-cli --scan --pattern 'sg:coupures:zone:*'); do
  v=$(docker exec -i sg-redis redis-cli GET "$k"); [ "$v" != "0" ] && echo "  $k = $v"
done
R INFO memory | grep -E "used_memory_human|maxmemory_human"
