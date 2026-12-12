"""
Historisation : consommateur Kafka INDÉPENDANT du moteur de règles (son propre groupe),
qui écrit les mesures et les événements dans Cassandra. Kafka permet ainsi à deux
traitements de lire les mêmes messages, chacun à son rythme.

    python -m temps_reel.historisation

Les écritures sont des upserts : relire un message (reprise après panne) ne crée pas
de doublon. Les messages invalides sont ignorés ici (le moteur les isole dans les rejets).
Les valeurs aberrantes sont conservées telles quelles : c'est l'ETL qui les traite.
"""
import signal
import uuid

from nosql.charger_cassandra import executer
from nosql.connexions import session_cassandra
from .commun import TOPIC_EVENEMENTS, TOPIC_MESURES, valider
from .moteur_regles import boucle, charger_compteurs, retard_kafka
from nosql.connexions import client_redis


def main():
    arret = {"stop": False}
    signal.signal(signal.SIGTERM, lambda *_: arret.update(stop=True))
    signal.signal(signal.SIGINT, lambda *_: arret.update(stop=True))
    cs = session_cassandra()
    r = client_redis()
    info = charger_compteurs(cs)
    regions = {row.id_zone: (row.nom_region, row.quartier) for row in cs.execute(
        "SELECT DISTINCT id_zone, nom_region, quartier FROM compteurs_par_zone")}
    connus = set(info)
    q_mes = cs.prepare("INSERT INTO mesures_par_compteur_jour (id_compteur, jour, horodatage, kwh, tension) "
                       "VALUES (?, ?, ?, ?, ?)")
    q_ev = cs.prepare("INSERT INTO evenements_par_compteur (id_compteur, mois, horodatage_production, id_evenement, "
                      "type_evenement, horodatage_reception, valeur, unite, version_format) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)")
    q_cp = cs.prepare("INSERT INTO coupures_par_region_jour (nom_region, jour, horodatage, id_evenement, id_compteur, "
                      "id_zone, quartier, horodatage_reception) VALUES (?, ?, ?, ?, ?, ?, ?, ?)")
    stats = {"mesures": 0, "evenements": 0, "ignores": 0}

    def requetes(lot):
        from .commun import lire_date
        for msg in lot:
            m, motif = valider(msg.value(), connus)
            if m is None:
                stats["ignores"] += 1
                continue
            p, c = m["_prod"], m["id_compteur"]
            if m["type"] == "MESURE":
                stats["mesures"] += 1
                yield q_mes, (c, p.date(), p, float(m["valeurs"]["kwh"]), float(m["valeurs"]["tension"]))
            else:
                stats["evenements"] += 1
                rec = lire_date(m["horodatage_reception"]) if m.get("horodatage_reception") else None
                ide = uuid.UUID(m["id_message"])
                v = m["valeurs"]
                yield q_ev, (c, p.strftime("%Y-%m"), p, ide, m["type"], rec, float(v.get("valeur", 0)),
                             v.get("unite"), m["version_format"])
                if m["type"] == "COUPURE":
                    z = info[c]["id_zone"]
                    reg, quartier = regions[z]
                    yield q_cp, (reg, p.date(), p, ide, c, int(z), quartier, rec)

    def traiter_lot(lot):
        executer(cs, requetes(lot))

    def sur_stats(c):
        r.hset("sg:stats:historisation", mapping={**stats, "retard_kafka": retard_kafka(c)})

    print(f"[historisation] {len(info)} compteurs connus")
    boucle("historisation", [TOPIC_MESURES, TOPIC_EVENEMENTS], traiter_lot, sur_stats, arret)
    print(f"[historisation] arrêt : {stats}")


if __name__ == "__main__":
    main()
