"""
Reconstruit l'ÉTAT COURANT dans Redis à partir de l'historique Cassandra.

Le document d'architecture exige que Redis puisse être reconstruit depuis l'historique
(Redis n'est pas la trace durable). Ce script rejoue cette reconstruction pour un
instant T (par défaut : la dernière demi-heure des données, 31/12/2025 23:30).

    python -m nosql.reconstruire_redis
    python -m nosql.reconstruire_redis --instant "2025-07-09 19:00"

Clés Redis (préfixe sg: pour ne jamais toucher à d'autres données) :
  sg:compteur:{id}            HASH    dernière mesure, tension, état (ALIMENTE / COUPE / SILENCIEUX)
  sg:top:conso:{AAAA-MM-JJ}   ZSET    consommation du jour par compteur -> top 10 (expire après 2 j)
  sg:alerte:{id_evenement}    HASH    alerte de surconsommation, TTL = 24 h après l'événement
  sg:alertes:actives          ZSET    index des alertes, score = instant d'expiration (epoch)
  sg:coupures:zone:{id_zone}  STRING  nombre de compteurs actuellement coupés (INCR / DECR en temps réel)
  sg:incidents:actifs         SET     identifiants des incidents ouverts
  sg:incident:{id}            HASH    détail d'un incident ouvert
  sg:meta:reconstruction      HASH    instant reconstruit, date et durée de l'opération
"""
import argparse
import time
from collections import Counter, deque
from datetime import datetime, timedelta, timezone

from .connexions import client_redis, session_cassandra

DELAI_SILENCE = timedelta(hours=2)        # hypothèse projet : 4 demi-heures sans message
TTL_ALERTE = timedelta(hours=24)
TTL_TOP = 2 * 24 * 3600


def lire_par_paquets(session, requete, liste_params, concurrence=32, reprises_max=5):
    """Lectures avec au plus `concurrence` requêtes en vol, résultats dans l'ordre.
    Envoyer 2 000 lectures d'un coup sature un nœud Cassandra unique (« Coordinator node
    overloaded ») : on limite donc le nombre de requêtes simultanées, et on rejoue
    une lecture en cas de surcharge passagère."""
    from cassandra.cluster import NoHostAvailable
    from cassandra import OperationTimedOut, ReadTimeout
    resultats = [None] * len(liste_params)
    fenetre = deque()

    def soumettre(i, essai):
        fenetre.append((i, essai, session.execute_async(requete, liste_params[i])))

    def recuperer():
        i, essai, fut = fenetre.popleft()
        try:
            resultats[i] = list(fut.result())
        except (NoHostAvailable, OperationTimedOut, ReadTimeout):
            if essai >= reprises_max:
                raise
            time.sleep(min(2 ** essai, 20))
            soumettre(i, essai + 1)

    for i in range(len(liste_params)):
        while len(fenetre) >= concurrence:
            recuperer()
        soumettre(i, 0)
    while fenetre:
        recuperer()
    return resultats


def mois_de(d: datetime):
    precedent = (d.replace(day=1) - timedelta(days=1))
    return [d.strftime("%Y-%m"), precedent.strftime("%Y-%m")]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--instant", default="2025-12-31 23:30", help="instant T à reconstruire (heure locale)")
    a = ap.parse_args(argv)
    T = datetime.fromisoformat(a.instant)
    t0 = time.time()
    cs = session_cassandra()
    r = client_redis()

    # 0) Nettoyage de l'espace sg:* uniquement
    n_suppr = 0
    for cle in r.scan_iter("sg:*", count=1000):
        r.delete(cle)
        n_suppr += 1

    # 1) Compteurs : référentiel (Q2) puis dernière mesure du jour T
    # DISTINCT sur la clé de partition : liste des zones sans lire les lignes
    zones = sorted(row.id_zone for row in cs.execute("SELECT DISTINCT id_zone FROM compteurs_par_zone"))
    compteurs = []
    for z in zones:
        compteurs += list(cs.execute("SELECT id_zone, id_compteur, quartier, segment, statut, puissance_souscrite_kva "
                                     "FROM compteurs_par_zone WHERE id_zone = %s", (z,)))
    print(f"{len(compteurs)} compteurs lus dans compteurs_par_zone")

    q_jour = cs.prepare("SELECT horodatage, kwh, tension FROM mesures_par_compteur_jour "
                        "WHERE id_compteur = ? AND jour = ? AND horodatage <= ?")
    # Seules les demi-heures TERMINÉES à l'instant T sont connues (la mesure de 12 h 00 arrive à 12 h 30)
    T_mesure = T - timedelta(minutes=30)
    journees = lire_par_paquets(cs, q_jour, [(c.id_compteur, T_mesure.date(), T_mesure) for c in compteurs])
    pipe = r.pipeline(transaction=False)
    etats = Counter()
    top = {}
    etat_cpt = {}
    for c, rows in zip(compteurs, journees):
        seuil = c.puissance_souscrite_kva * 0.5 * 1.5          # au-delà : valeur physiquement impossible
        valides = [x for x in rows if x.kwh is not None and 0 <= x.kwh <= seuil]
        if c.statut == "RESILIE":
            etat = "RESILIE"
        elif not rows or T_mesure - rows[-1].horodatage > DELAI_SILENCE:
            etat = "SILENCIEUX"
        elif rows[-1].tension == 0:
            etat = "COUPE"
        else:
            etat = "ALIMENTE"
        etats[etat] += 1
        etat_cpt[c.id_compteur] = etat
        h = {"id_zone": c.id_zone, "quartier": c.quartier, "segment": c.segment, "statut": c.statut, "etat": etat}
        if rows:
            d = rows[-1]
            h.update(derniere_mesure=d.horodatage.isoformat(sep=" "), kwh=d.kwh, tension=d.tension)
            pipe.zadd("sg:dernier_contact", {c.id_compteur: d.horodatage.replace(tzinfo=timezone.utc).timestamp()})
        pipe.hset(f"sg:compteur:{c.id_compteur}", mapping=h)
        if valides:
            top[c.id_compteur] = round(sum(x.kwh for x in valides), 3)
    cle_top = f"sg:top:conso:{T_mesure.date()}"
    if top:
        pipe.zadd(cle_top, top)
        pipe.expire(cle_top, TTL_TOP)
    pipe.execute()
    print(f"États des compteurs à {T} : {dict(etats)}")

    # 2) Incidents actifs à l'instant T (mois courant et précédent)
    q_inc = cs.prepare("SELECT * FROM incidents_par_zone WHERE id_zone = ? AND mois = ?")
    actifs, a_cloturer = [], 0
    for z in sorted({c.id_zone for c in compteurs}):
        for m in mois_de(T):
            for i in cs.execute(q_inc, (z, m)):
                if i.date_debut > T:
                    continue
                if i.date_fin is not None:
                    en_cours = i.date_fin > T
                elif i.statut == "OUVERT":
                    # retour de tension jamais reçu : actif seulement si le compteur est encore coupé
                    en_cours = etat_cpt.get(i.id_compteur) == "COUPE"
                    a_cloturer += not en_cours
                else:
                    en_cours = False
                if en_cours:
                    actifs.append(i)
    pipe = r.pipeline(transaction=False)
    par_zone = Counter(i.id_zone for i in actifs)
    for i in actifs:
        pipe.sadd("sg:incidents:actifs", str(i.id_incident))
        pipe.hset(f"sg:compteur:{i.id_compteur}", "incident", str(i.id_incident))
        pipe.set(f"sg:groupe:{i.id_groupe}:nb", i.nb_compteurs_groupe, ex=2 * 24 * 3600)
        pipe.hset(f"sg:incident:{i.id_incident}", mapping={
            "id_compteur": i.id_compteur, "id_zone": i.id_zone, "date_debut": i.date_debut.isoformat(sep=" "),
            "niveau_gravite": i.niveau_gravite, "type_incident": i.type_incident, "id_groupe": str(i.id_groupe),
            "id_evenement_coupure": str(i.id_evenement_coupure)})
        # L'événement COUPURE fait foi : la mesure demi-horaire peut encore montrer
        # une tension normale si la coupure a commencé en cours de demi-heure.
        pipe.hset(f"sg:compteur:{i.id_compteur}", "etat", "COUPE")
        if etat_cpt.get(i.id_compteur) != "COUPE":
            etats[etat_cpt.get(i.id_compteur)] -= 1
            etats["COUPE"] += 1
            etat_cpt[i.id_compteur] = "COUPE"
    for z in {c.id_zone for c in compteurs}:
        pipe.set(f"sg:coupures:zone:{z}", par_zone.get(z, 0))
    pipe.execute()
    print(f"États après prise en compte des incidents : {dict(etats)}")
    print(f"Incidents actifs : {len(actifs)} dans {len(par_zone)} zone(s) ; "
          f"{a_cloturer} incident(s) sans retour de tension mais compteur réalimenté (à clôturer)")

    # 2 bis) Consommation de référence (moyenne des 28 jours précédant T, table Q4), utilisée par la
    #        règle « chute anormale » du moteur temps réel
    q_q4 = cs.prepare("SELECT jour, id_compteur, kwh_total, nb_mesures FROM conso_journaliere_client "
                      "WHERE id_client = ? AND mois = ?")
    client_de = {row.id_compteur: row.id_client for z in zones for row in cs.execute(
        "SELECT id_compteur, id_client FROM compteurs_par_zone WHERE id_zone = %s", (z,))}
    debut_ref = T.date() - timedelta(days=28)
    mois_ref = sorted({(debut_ref + timedelta(days=k)).strftime("%Y-%m") for k in range(29)})
    cles_q4 = [(cl, m) for cl in sorted(set(client_de.values())) for m in mois_ref]
    sommes = {}
    for lignes in lire_par_paquets(cs, q_q4, cles_q4):
        for x in lignes:
            j = x.jour.date()
            if debut_ref <= j < T.date() and x.nb_mesures >= 40:
                sommes.setdefault(x.id_compteur, {}).setdefault(j.weekday() >= 5, []).append(x.kwh_total)
    pipe = r.pipeline(transaction=False)
    for cpt, par_type in sommes.items():
        # Référence = la plus basse des moyennes « jours ouvrés » / « week-end » : une administration
        # consomme 4 fois moins le dimanche, ce qui ne doit pas déclencher d'alerte de chute.
        ref = min(sum(v) / len(v) for v in par_type.values())
        pipe.hset(f"sg:compteur:{cpt}", "conso_ref_jour", round(ref, 3))
    pipe.execute()
    print(f"Consommation de référence calculée pour {len(sommes)} compteurs (28 jours avant T)")

    # 3) Alertes de surconsommation des dernières 24 h (TTL = temps restant)
    q_ev = cs.prepare("SELECT horodatage_production, id_evenement, type_evenement, valeur "
                      "FROM evenements_par_compteur WHERE id_compteur = ? AND mois = ? AND horodatage_production > ?")
    depuis = T - TTL_ALERTE
    mois_alertes = sorted(set(mois_de(T)[:1] + [depuis.strftime("%Y-%m")]))
    couples = [(c, m) for c in compteurs for m in mois_alertes]
    lus = lire_par_paquets(cs, q_ev, [(c.id_compteur, m, depuis) for c, m in couples])
    pipe = r.pipeline(transaction=False)
    n_alertes = 0
    for (c, m), evts in zip(couples, lus):
        for e in evts:
            if e.type_evenement != "ALERTE_SURCONSO" or e.horodatage_production > T:
                continue
            reste = int((e.horodatage_production + TTL_ALERTE - T).total_seconds())
            if reste <= 0:
                continue
            cle = f"sg:alerte:{e.id_evenement}"
            ratio = e.valeur / (c.puissance_souscrite_kva * 0.5 * 0.9)
            # Même format que les alertes créées par le service d'alertes (temps réel)
            pipe.hset(cle, mapping={"id_alerte": str(e.id_evenement), "type_alerte": "SURCONSOMMATION",
                                    "id_compteur": c.id_compteur, "id_zone": c.id_zone, "kwh": e.valeur,
                                    "horodatage_detection": e.horodatage_production.isoformat(),
                                    "gravite": "ELEVEE" if ratio >= 1.4 else "MOYENNE", "statut": "RECONSTRUITE",
                                    "message": f"{e.valeur:.2f} kWh en 30 min, soit {ratio:.0%} du seuil "
                                               f"de la puissance souscrite"})
            pipe.expire(cle, reste)
            pipe.zadd("sg:alertes:actives", {cle: time.time() + reste})
            n_alertes += 1
    pipe.hset("sg:meta:reconstruction", mapping={"instant": str(T), "realise_le": datetime.now().isoformat(sep=" ", timespec="seconds"),
                                                  "duree_s": round(time.time() - t0, 1), "source": "Cassandra"})
    pipe.execute()
    print(f"Alertes actives : {n_alertes}")
    print(f"Top 10 du {T.date()} :")
    for i, (cpt, kwh) in enumerate(r.zrevrange(cle_top, 0, 9, withscores=True), 1):
        print(f"  {i:2}. {cpt}  {kwh:,.1f} kWh")
    print(f"Redis reconstruit en {time.time() - t0:.1f} s ({n_suppr} anciennes clés sg:* supprimées).")
    cs.cluster.shutdown()


if __name__ == "__main__":
    main()
