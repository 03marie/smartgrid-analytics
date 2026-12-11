"""
Connexions aux bases, paramétrées par le fichier .env à la racine du projet.

Convention horaire du projet : toutes les dates sont en HEURE LOCALE du Bénin (UTC+1,
pas d'heure d'été), stockées telles quelles. cqlsh affiche « +0000 » : ce n'est pas
une conversion, c'est l'heure locale. Même convention dans PostgreSQL
(timestamp without time zone) et dans Power BI.
"""
import os
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
KEYSPACE = "smartgrid"


def lire_env():
    """Lit .env (format CLE=valeur) sans dépendance externe ; l'environnement réel a priorité."""
    valeurs = {}
    f = RACINE / ".env"
    if f.exists():
        for ligne in f.read_text(encoding="utf-8").splitlines():
            ligne = ligne.strip()
            if ligne and not ligne.startswith("#") and "=" in ligne:
                cle, val = ligne.split("=", 1)
                valeurs[cle.strip()] = val.strip()
    valeurs.update({k: v for k, v in os.environ.items() if k in valeurs or k.startswith(("CASSANDRA_", "REDIS_", "POSTGRES_"))})
    return valeurs


def session_cassandra(keyspace=KEYSPACE):
    from cassandra.cluster import Cluster, ExecutionProfile, EXEC_PROFILE_DEFAULT
    from cassandra.policies import RoundRobinPolicy

    env = lire_env()
    profil = ExecutionProfile(load_balancing_policy=RoundRobinPolicy(), request_timeout=60)
    cluster = Cluster([env.get("CASSANDRA_HOST", "127.0.0.1")], port=int(env.get("CASSANDRA_PORT", 9042)),
                      execution_profiles={EXEC_PROFILE_DEFAULT: profil})
    session = cluster.connect()
    if keyspace:
        session.set_keyspace(keyspace)
    return session


def client_redis():
    import redis
    env = lire_env()
    return redis.Redis(host=env.get("REDIS_HOST", "127.0.0.1"), port=int(env.get("REDIS_PORT", 6379)),
                       decode_responses=True)
