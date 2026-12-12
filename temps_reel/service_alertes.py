"""
Service d'alertes : reçoit les alertes DÉTECTÉES par le moteur (topic smartgrid.alertes),
les CRÉE (Redis + historique Cassandra), les ENVOIE sur les canaux disponibles et gère
leur ACQUITTEMENT par un responsable.

    python -m temps_reel.service_alertes                       # service (consommateur Kafka)
    python -m temps_reel.service_alertes --lister              # alertes actives
    python -m temps_reel.service_alertes --acquitter <id> --par "Nom du responsable"

Cycle de vie : DETECTEE (moteur) -> CREEE -> ENVOYEE -> ACQUITTEE.
Une alerte déjà reçue (même id_alerte) est ignorée : pas de notification en double.
Canaux : console, journal JSONL (data/alertes/journal_alertes.jsonl) et, pour les alertes
de gravité ÉLEVÉE, un SMS/e-mail SIMULÉ au responsable de la zone (aucun envoi réel).
"""
import argparse
import json
import signal
import time
import uuid
from datetime import datetime

from nosql.charger_cassandra import executer_schema
from nosql.connexions import RACINE, client_redis, session_cassandra
from .commun import TOPIC_ALERTES, TTL_ALERTE_S, lire_date
from .moteur_regles import boucle, retard_kafka

COULEUR = {"ELEVEE": "\033[91m", "MOYENNE": "\033[93m", "FAIBLE": "\033[96m"}
JOURNAL = RACINE / "data" / "alertes" / "journal_alertes.jsonl"
INSERT = ("INSERT INTO alertes_par_jour (jour, horodatage_detection, id_alerte, type_alerte, gravite, id_compteur, "
          "id_zone, message, statut, envoyee_le, canaux) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)")


def maintenant():
    return datetime.now().replace(microsecond=0)


def service():
    arret = {"stop": False}
    signal.signal(signal.SIGTERM, lambda *_: arret.update(stop=True))
    signal.signal(signal.SIGINT, lambda *_: arret.update(stop=True))
    cs = session_cassandra(keyspace=None)
    executer_schema(cs)                      # crée la table alertes_par_jour si besoin
    q = cs.prepare(INSERT)
    r = client_redis()
    JOURNAL.parent.mkdir(parents=True, exist_ok=True)
    stats = {"recues": 0, "doublons": 0, "envoyees": 0, "sms_simules": 0}

    def traiter_lot(lot):
        with JOURNAL.open("a", encoding="utf-8") as journal:
            for msg in lot:
                a = json.loads(msg.value())
                stats["recues"] += 1
                if not r.set(f"sg:alerte_vue:{a['id_alerte']}", 1, nx=True, ex=7 * 24 * 3600):
                    stats["doublons"] += 1
                    continue
                cle = f"sg:alerte:{a['id_alerte']}"
                det = lire_date(a["horodatage_detection"])
                # CRÉATION
                r.hset(cle, mapping={k: ("" if v is None else v) for k, v in a.items()} | {"statut": "CREEE"})
                r.expire(cle, TTL_ALERTE_S)
                r.zadd("sg:alertes:actives", {cle: time.time() + TTL_ALERTE_S})
                # ENVOI
                canaux = ["console", "journal"]
                lieu = f"zone {a['id_zone']}" if a.get("id_zone") else ""
                print(f"{COULEUR.get(a['gravite'], '')}[ALERTE {a['gravite']:<7}] {det:%d/%m %H:%M} "
                      f"{a['type_alerte']:<20} {a.get('id_compteur') or ''} {lieu} : {a['message']}\033[0m")
                if a["gravite"] == "ELEVEE":
                    canaux.append("sms_simule")
                    stats["sms_simules"] += 1
                    print(f"      -> SMS simulé au responsable de la {lieu or 'zone'} (aucun envoi réel)")
                envoi = maintenant()
                journal.write(json.dumps(a | {"statut": "ENVOYEE", "envoyee_le": envoi.isoformat(),
                                              "canaux": canaux}, ensure_ascii=False) + "\n")
                r.hset(cle, mapping={"statut": "ENVOYEE", "envoyee_le": envoi.isoformat(sep=" "),
                                     "canaux": ",".join(canaux)})
                cs.execute(q, (det.date(), det, uuid.UUID(a["id_alerte"]), a["type_alerte"], a["gravite"],
                               a.get("id_compteur"), a.get("id_zone"), a["message"], "ENVOYEE", envoi, canaux))
                stats["envoyees"] += 1

    def sur_stats(c):
        r.hset("sg:stats:alertes", mapping={**stats, "retard_kafka": retard_kafka(c)})

    boucle("service-alertes", [TOPIC_ALERTES], traiter_lot, sur_stats, arret)
    print(f"[alertes] arrêt : {stats}")


def lister():
    r = client_redis()
    r.zremrangebyscore("sg:alertes:actives", "-inf", time.time())      # index nettoyé des alertes expirées
    cles = r.zrange("sg:alertes:actives", 0, -1)
    print(f"{len(cles)} alerte(s) active(s)")
    for cle in cles:
        a = r.hgetall(cle)
        if a:
            print(f"  {a.get('id_alerte', cle.split(':')[-1])}  {a.get('statut', '?'):<11} {a.get('gravite', ''):<7} "
                  f"{a.get('type_alerte', ''):<20} {a.get('id_compteur', '')} {a.get('message', '')[:70]}")


def acquitter(id_alerte, par):
    r = client_redis()
    cle = f"sg:alerte:{id_alerte}"
    a = r.hgetall(cle)
    if not a:
        print("Alerte introuvable (expirée ou identifiant erroné).")
        return
    quand = maintenant()
    r.hset(cle, mapping={"statut": "ACQUITTEE", "acquittee_le": quand.isoformat(sep=" "), "acquittee_par": par})
    det = lire_date(a["horodatage_detection"])
    cs = session_cassandra()
    cs.execute("UPDATE alertes_par_jour SET statut = 'ACQUITTEE', acquittee_le = %s, acquittee_par = %s "
               "WHERE jour = %s AND horodatage_detection = %s AND id_alerte = %s",
               (quand, par, det.date(), det, uuid.UUID(id_alerte)))
    print(f"Alerte {id_alerte} acquittée par {par} le {quand}.")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--lister", action="store_true")
    ap.add_argument("--acquitter", metavar="ID_ALERTE")
    ap.add_argument("--par", default="responsable d'exploitation")
    a = ap.parse_args(argv)
    if a.lister:
        lister()
    elif a.acquitter:
        acquitter(a.acquitter, a.par)
    else:
        service()


if __name__ == "__main__":
    main()
