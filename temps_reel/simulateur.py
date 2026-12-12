"""
Simulateur de compteurs + passerelle d'ingestion : rejoue une période des données
générées en publiant dans Kafka, en accéléré, dans l'ordre où la passerelle REÇOIT
les messages (les événements tardifs arrivent donc en retard, comme en vrai).

    python -m temps_reel.simulateur --debut "2025-08-06 06:00" --duree 12 --vitesse 360

--vitesse 360 : 1 heure simulée en 10 secondes réelles.
Le simulateur ajoute aussi quelques messages invalides (taux --taux-invalides) pour
vérifier qu'ils sont isolés dans le topic des rejets.
"""
import argparse
import random
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from nosql.connexions import RACINE, client_redis
from .commun import (ESPACE_UUID, TOPIC_EVENEMENTS, TOPIC_MESURES, creer_producteur, encoder)


def mois_couverts(debut, fin):
    return sorted({d.strftime("%Y-%m") for d in pd.date_range(debut, fin, freq="D")})


def preparer_messages(donnees: Path, debut: datetime, fin: datetime, graine=7):
    """Construit la liste des messages (dictionnaires) triés par heure de réception."""
    rng = np.random.default_rng(graine)
    mesures, evts = [], []
    for m in mois_couverts(debut, fin):
        f = donnees / "raw" / "mesures" / f"mesures_{m}.parquet"
        if f.exists():
            x = pd.read_parquet(f)
            x = x[(x.horodatage >= debut - timedelta(minutes=30)) & (x.horodatage < fin)]
            mesures.append(x)
        f = donnees / "raw" / "evenements" / f"evenements_{m}.csv"
        if f.exists():
            e = pd.read_csv(f, parse_dates=["horodatage_production", "horodatage_reception"])
            evts.append(e[(e.horodatage_reception >= debut) & (e.horodatage_reception < fin)])
    me = pd.concat(mesures, ignore_index=True)
    me["id_compteur"] = me.id_compteur.astype(str)
    # La mesure d'une demi-heure part à la fin de celle-ci, reçue quelques secondes plus tard
    me["reception"] = me.horodatage + pd.Timedelta(minutes=30) + pd.to_timedelta(
        np.round(rng.lognormal(np.log(3), 0.5, len(me))), unit="s")
    me = me[(me.reception >= debut) & (me.reception < fin)]
    ev = pd.concat(evts, ignore_index=True)

    msgs = []
    for c, h, k, t, r in zip(me.id_compteur, me.horodatage, me.kwh, me.tension, me.reception):
        msgs.append((r, TOPIC_MESURES, {
            "id_message": str(uuid.uuid5(ESPACE_UUID, f"{c}|{h.isoformat()}")), "version_format": "1.0",
            "type": "MESURE", "id_compteur": c, "horodatage_production": h.isoformat(),
            "horodatage_reception": r.isoformat(), "valeurs": {"kwh": float(k), "tension": float(t)}}))
    for i, c, ty, p, r, v, u, vf in zip(ev.id_evenement, ev.id_compteur, ev.type_evenement,
                                         ev.horodatage_production, ev.horodatage_reception,
                                         ev.valeur, ev.unite, ev.version_format):
        msgs.append((r, TOPIC_EVENEMENTS, {
            "id_message": i, "version_format": str(vf), "type": ty, "id_compteur": c,
            "horodatage_production": p.isoformat(), "horodatage_reception": r.isoformat(),
            "valeurs": {"valeur": float(v), "unite": u}}))
    msgs.sort(key=lambda x: x[0])
    return msgs, len(me), len(ev)


def corrompre(msg: dict, rng: random.Random) -> bytes:
    """Fabrique un message invalide à partir d'un message valide."""
    m = dict(msg)
    defaut = rng.choice(["json", "champ", "compteur", "version", "horodatage"])
    if defaut == "json":
        return encoder(m)[:-7]                        # message tronqué en transmission
    if defaut == "champ":
        m.pop("id_compteur")
    elif defaut == "compteur":
        m["id_compteur"] = "CPT-999999"
    elif defaut == "version":
        m["version_format"] = "0.9"
    else:
        m["horodatage_production"] = "31/12/2025 25h"
    m["id_message"] = str(uuid.uuid4())
    return encoder(m)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Rejoue une période dans Kafka, en accéléré")
    ap.add_argument("--debut", default="2025-08-06 06:00")
    ap.add_argument("--duree", type=float, default=12, help="durée simulée, en heures")
    ap.add_argument("--vitesse", type=float, default=360, help="facteur d'accélération (360 : 1 h en 10 s)")
    ap.add_argument("--taux-invalides", type=float, default=0.001)
    ap.add_argument("--donnees", type=Path, default=RACINE / "data")
    a = ap.parse_args(argv)
    debut = datetime.fromisoformat(a.debut)
    fin = debut + timedelta(hours=a.duree)
    print(f"Préparation des messages du {debut} au {fin}...")
    msgs, n_mes, n_ev = preparer_messages(a.donnees, debut, fin)
    print(f"  {n_mes:,} mesures et {n_ev:,} événements à publier "
          f"(durée réelle prévue : {a.duree * 3600 / a.vitesse:.0f} s)")

    prod = creer_producteur("simulateur")
    r = client_redis()
    rng = random.Random(11)
    t0 = time.time()
    envoyes = invalides = 0
    heure_affichee = None
    for recep, topic, msg in msgs:
        cible = t0 + (recep - debut).total_seconds() / a.vitesse
        attente = cible - time.time()
        if attente > 0:
            prod.poll(0)
            time.sleep(attente)
        prod.produce(topic, key=msg["id_compteur"], value=encoder(msg))
        envoyes += 1
        if rng.random() < a.taux_invalides:
            prod.produce(topic, key=b"inconnu", value=corrompre(msg, rng))
            invalides += 1
        if envoyes % 500 == 0:
            prod.poll(0)
        h = recep.floor("h")
        if h != heure_affichee:
            heure_affichee = h
            r.hset("sg:simulateur", mapping={"horloge": str(recep.to_pydatetime().replace(microsecond=0)),
                                             "envoyes": envoyes, "invalides": invalides, "fin": str(fin)})
            print(f"  horloge simulée {h:%Y-%m-%d %H:%M} : {envoyes:,} messages envoyés")
    prod.flush(30)
    r.hset("sg:simulateur", mapping={"horloge": str(fin), "envoyes": envoyes, "invalides": invalides,
                                     "termine": 1})
    print(f"Terminé : {envoyes:,} messages valides et {invalides} invalides en {time.time() - t0:.0f} s.")


if __name__ == "__main__":
    main()
