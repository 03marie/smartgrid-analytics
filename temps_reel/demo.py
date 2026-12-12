"""
Démonstration complète du circuit temps réel, en une commande :

    python -m temps_reel.demo --debut "2025-08-06 06:00" --duree 12 --vitesse 360

1. reconstruit l'état Redis au début de la période (depuis Cassandra) ;
2. démarre le moteur de règles, l'historisation et le service d'alertes (en arrière-plan) ;
3. lance le simulateur, qui rejoue la période dans Kafka en accéléré ;
4. affiche un tableau de bord texte toutes les quelques secondes ;
5. arrête proprement les consommateurs et écrit un bilan (data/logs/bilan_temps_reel.json).
Les journaux de chaque programme sont dans data/logs/.
"""
import argparse
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from nosql.connexions import RACINE, client_redis

LOGS = RACINE / "data" / "logs"
SERVICES = [("moteur-regles", "temps_reel.moteur_regles"), ("historisation", "temps_reel.historisation"),
            ("service-alertes", "temps_reel.service_alertes")]


def lancer(module, journal: Path, args=()):
    f = journal.open("w", encoding="utf-8")
    return subprocess.Popen([sys.executable, "-u", "-m", module, *args], cwd=RACINE, stdout=f, stderr=subprocess.STDOUT)


def tableau(r, t0):
    sim = r.hgetall("sg:simulateur")
    m = r.hgetall("sg:stats:moteur")
    h = r.hgetall("sg:stats:historisation")
    al = r.hgetall("sg:stats:alertes")
    zones = sorted(((k.split(":")[-1], int(v)) for k in r.scan_iter("sg:coupures:zone:*")
                    if (v := r.get(k)) and int(v) > 0), key=lambda x: -x[1])[:4]
    print(f"\n[{time.time() - t0:5.0f} s] horloge simulée {sim.get('horloge', '-')} | "
          f"envoyés {sim.get('envoyes', 0)} (dont {sim.get('invalides', 0)} invalides)")
    print(f"  moteur   : {m.get('recus', 0)} reçus, {m.get('doublons', 0)} doublons ignorés, "
          f"{m.get('rejetes', 0)} rejetés, {m.get('valeurs_aberrantes', 0)} aberrants, retard Kafka {m.get('retard_kafka', '-')}")
    print(f"  réseau   : {r.scard('sg:incidents:actifs')} incidents en cours ; zones les plus touchées : "
          + (", ".join(f"zone {z} ({n})" for z, n in zones) or "aucune"))
    print(f"  alertes  : {al.get('envoyees', 0)} envoyées ({al.get('sms_simules', 0)} SMS simulés), "
          f"{al.get('doublons', 0)} doublons évités | historisation : {h.get('mesures', 0)} mesures, "
          f"{h.get('evenements', 0)} événements écrits dans Cassandra")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--debut", default="2025-08-06 06:00")
    ap.add_argument("--duree", type=float, default=12)
    ap.add_argument("--vitesse", type=float, default=360)
    a = ap.parse_args(argv)
    LOGS.mkdir(parents=True, exist_ok=True)
    r = client_redis()
    debut = datetime.fromisoformat(a.debut)

    print(f"1) Reconstruction de l'état Redis au {debut} depuis Cassandra...")
    subprocess.run([sys.executable, "-m", "nosql.reconstruire_redis", "--instant", a.debut], cwd=RACINE, check=True)

    print("\n2) Démarrage des consommateurs (journaux dans data/logs/)...")
    for nom, _ in SERVICES:
        r.delete(f"sg:pret:{nom}")
    procs = {nom: lancer(mod, LOGS / f"{nom}.log") for nom, mod in SERVICES}
    limite = time.time() + 90
    while time.time() < limite and not all(r.exists(f"sg:pret:{n}") for n, _ in SERVICES):
        for nom, p in procs.items():
            if p.poll() is not None:
                print(f"   ERREUR : {nom} s'est arrêté. Voir data/logs/{nom}.log")
                for q in procs.values():
                    q.terminate()
                sys.exit(1)
        time.sleep(1)
    print("   consommateurs prêts : " + ", ".join(n for n, _ in SERVICES if r.exists(f"sg:pret:{n}")))
    time.sleep(3)          # laisse les consommateurs se positionner en fin de topic

    print(f"\n3) Simulation de {a.duree:g} h à la vitesse x{a.vitesse:g}...")
    t0 = time.time()
    sim = lancer("temps_reel.simulateur", LOGS / "simulateur.log",
                 ["--debut", a.debut, "--duree", str(a.duree), "--vitesse", str(a.vitesse)])
    while sim.poll() is None:
        time.sleep(5)
        tableau(r, t0)
    if sim.returncode != 0:
        print("   ERREUR du simulateur : voir data/logs/simulateur.log")

    print("\n4) Fin de la simulation : on laisse les consommateurs vider leur retard...")
    for _ in range(120):                       # au plus 10 minutes
        time.sleep(5)
        m, h = r.hgetall("sg:stats:moteur"), r.hgetall("sg:stats:historisation")
        print(f"   retard restant : moteur {m.get('retard_kafka', '?')}, historisation {h.get('retard_kafka', '?')}")
        if m.get("retard_kafka") == "0" and h.get("retard_kafka") == "0":
            break
    time.sleep(6)
    tableau(r, t0)
    for p in procs.values():
        p.terminate()
    for p in procs.values():
        p.wait(timeout=30)

    print("\n   Recalcul batch des incidents (référence, environ 2 min) : le temps réel donne une vue")
    print("   immédiate mais provisoire ; le batch, qui voit aussi les événements arrivés en retard, fait foi.")
    subprocess.run([sys.executable, "-m", "nosql.charger_cassandra", "--evenements"], cwd=RACINE,
                   stdout=(LOGS / "recalcul_incidents.log").open("w"), stderr=subprocess.STDOUT)

    bilan = {"periode": {"debut": a.debut, "duree_h": a.duree, "vitesse": a.vitesse},
             "duree_reelle_s": round(time.time() - t0), "simulateur": r.hgetall("sg:simulateur"),
             "moteur": r.hgetall("sg:stats:moteur"), "historisation": r.hgetall("sg:stats:historisation"),
             "alertes": r.hgetall("sg:stats:alertes"), "incidents_en_cours_a_la_fin": r.scard("sg:incidents:actifs")}
    (LOGS / "bilan_temps_reel.json").write_text(json.dumps(bilan, indent=2, ensure_ascii=False))
    print("\n5) Bilan écrit dans data/logs/bilan_temps_reel.json")
    print("   Alertes envoyées : data/logs/service-alertes.log et data/alertes/journal_alertes.jsonl")
    print("   Pour les lister : python -m temps_reel.service_alertes --lister")


if __name__ == "__main__":
    main()
