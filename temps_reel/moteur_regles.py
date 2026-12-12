"""
Moteur de règles temps réel (consommateur Kafka Python).

Lit smartgrid.mesures et smartgrid.evenements, applique les règles opérationnelles,
met à jour l'état courant dans Redis, écrit les incidents dans Cassandra et publie
les alertes DÉTECTÉES dans smartgrid.alertes (le service d'alertes les crée et les diffuse).

    python -m temps_reel.moteur_regles

Garanties :
- au moins une fois : les offsets Kafka ne sont validés qu'APRÈS traitement ;
- idempotence : chaque id_message traité est mémorisé 48 h (sg:vu:*) ; les effets Redis d'un
  message et ce marquage sont écrits dans une même transaction (MULTI/EXEC) ;
- ordre : la clé Kafka id_compteur garde les messages d'un compteur dans l'ordre de réception ;
  les décisions s'appuient sur l'horodatage de PRODUCTION (messages tardifs gérés) ;
- messages invalides isolés dans smartgrid.rejets, avec le motif.
Hypothèse : une seule instance du moteur (sinon, regroupement des coupures en script Lua).
"""
import argparse
import signal
import time
from collections import defaultdict, deque
from datetime import timedelta

from nosql.connexions import client_redis, session_cassandra
from nosql.incidents import gravite, id_incident
import uuid

from .commun import (ANTI_REPETITION_MIN, DELAI_SILENCE_MIN, FENETRE_CHUTE, FENETRE_GROUPE_MIN,
                     SEUIL_CHUTE, SEUIL_INCIDENT_COLLECTIF, TOPIC_ALERTES, TOPIC_EVENEMENTS,
                     TOPIC_MESURES, TOPIC_REJETS, TTL_DEDOUBLONNAGE_S, creer_consommateur,
                     creer_producteur, depuis_epoch, encoder, epoch, id_alerte, lire_date, valider)

INSERT_INCIDENT = ("INSERT INTO incidents_par_zone (id_zone, mois, date_debut, id_incident, id_compteur, date_fin, "
                   "duree_min, statut, type_incident, niveau_gravite, source_detection, id_groupe, nb_compteurs_groupe, "
                   "id_evenement_coupure, id_evenement_retour) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)")


class Moteur:
    def __init__(self, r, cs, producteur, compteurs):
        self.r, self.cs, self.prod = r, cs, producteur
        self.info = compteurs                       # id_compteur -> {id_zone, quartier, puissance, ...}
        self.connus = set(compteurs)
        self.horloge = None                         # temps des événements : plus grande production vue
        self.dernier_controle = None
        self.fenetres = defaultdict(lambda: deque(maxlen=FENETRE_CHUTE))
        self.stats = defaultdict(int)
        self.ins_incident = cs.prepare(INSERT_INCIDENT) if cs else None

    # ------------------------------------------------------------------ entrée
    def traiter(self, brut: bytes):
        self.stats["recus"] += 1
        m, motif = valider(brut, self.connus)
        if m is None:
            self.stats["rejetes"] += 1
            self.prod.produce(TOPIC_REJETS, value=encoder({"motif": motif, "message": brut.decode("utf-8", "replace")}))
            return
        cle_vu = f"sg:vu:{m['id_message']}"
        if self.r.exists(cle_vu):
            self.stats["doublons"] += 1
            return
        self.p = self.r.pipeline(transaction=True)
        prod = m["_prod"]
        if self.horloge is None or prod > self.horloge:
            self.horloge = prod
        self.p.zadd("sg:dernier_contact", {m["id_compteur"]: epoch(prod)})
        getattr(self, "_" + m["type"].lower())(m, prod)
        self.p.set(cle_vu, 1, ex=TTL_DEDOUBLONNAGE_S)
        self.p.execute()
        self.stats[m["type"]] += 1
        self._controle_silences()

    # ------------------------------------------------------------------ mesures
    def _mesure(self, m, prod):
        cpt, v = m["id_compteur"], m["valeurs"]
        kwh, tension = v["kwh"], v["tension"]
        info = self.info[cpt]
        if kwh < 0 or kwh > info["puissance"] * 0.5 * 1.5 or tension > 400:
            self.stats["valeurs_aberrantes"] += 1      # gardée par l'historisation, ignorée ici
            return
        cle = f"sg:compteur:{cpt}"
        etat, derniere, incident, ref = self.r.hmget(cle, "etat", "derniere_mesure", "incident", "conso_ref_jour")
        if derniere is None or prod >= lire_date(derniere.replace(" ", "T")):
            self.p.hset(cle, mapping={"kwh": kwh, "tension": tension, "derniere_mesure": prod.isoformat(sep=" ")})
            if etat == "SILENCIEUX":
                self.p.hset(cle, "etat", "COUPE" if incident else "ALIMENTE")
                self.stats["silences_termines"] += 1
        else:
            self.stats["mesures_tardives"] += 1         # n'écrase pas un état plus récent
        self.p.zincrby(f"sg:top:conso:{prod.date()}", kwh, cpt)
        self.p.expire(f"sg:top:conso:{prod.date()}", 2 * 24 * 3600)

        # Chute anormale : 24 h glissantes < 30 % de la référence, alors que la tension est normale
        f = self.fenetres[cpt]
        f.append((kwh, tension))
        if ref and len(f) == FENETRE_CHUTE and all(t > 0 for _, t in f):
            total = sum(k for k, _ in f)
            if total < SEUIL_CHUTE * float(ref):
                self._alerter("CHUTE_ANORMALE", "MOYENNE", cpt, prod, cpt=cpt,
                              message=f"{total:.1f} kWh sur 24 h pour une référence de {float(ref):.1f} kWh/jour "
                                      f"(tension normale) : panne de compteur ou fraude possible, à investiguer",
                              anti_repetition_min=24 * 60)

    # ------------------------------------------------------------------ événements
    def _alerte_surconso(self, m, prod):
        cpt, kwh = m["id_compteur"], m["valeurs"]["valeur"]
        ratio = kwh / (self.info[cpt]["puissance"] * 0.5 * 0.9)
        self._alerter("SURCONSOMMATION", "ELEVEE" if ratio >= 1.4 else "MOYENNE", cpt, prod, cpt=cpt,
                      message=f"{kwh:.2f} kWh en 30 min, soit {ratio:.0%} du seuil de la puissance souscrite")

    def _coupure(self, m, prod):
        cpt, info = m["id_compteur"], self.info[m["id_compteur"]]
        z = info["id_zone"]
        id_inc = id_incident(m["id_message"])
        cle = f"sg:compteur:{cpt}"
        ouvert = self.r.hget(cle, "incident")
        if ouvert and ouvert != str(id_inc):
            # Une nouvelle coupure alors qu'un incident est ouvert : le retour de tension a été perdu
            self._clore(cpt, ouvert, None, None, statut="CLOTURE_INCONNUE")
            self.stats["clotures_inconnues"] += 1
        attente = self.r.hgetall(f"sg:retour_attente:{cpt}")
        if attente and lire_date(attente["prod"]) >= prod:
            # Coupure reçue APRÈS son retour de tension (message tardif) : incident déjà terminé
            id_groupe, nb = self._groupe(z, prod, id_inc)
            self._ecrire_incident(z, prod, id_inc, cpt, lire_date(attente["prod"]), "CLOS", nb,
                                  uuid.UUID(id_groupe), m["id_message"], attente["id"])
            self.p.delete(f"sg:retour_attente:{cpt}")
            self.stats["coupures_tardives_corrigees"] += 1
            return

        id_groupe, nb = self._groupe(z, prod, id_inc)
        self.p.hset(cle, mapping={"etat": "COUPE", "incident": str(id_inc), "tension": 0})
        self.p.incr(f"sg:coupures:zone:{z}")
        self.p.sadd("sg:incidents:actifs", str(id_inc))
        self.p.hset(f"sg:incident:{id_inc}", mapping={
            "id_compteur": cpt, "id_zone": z, "date_debut": prod.isoformat(sep=" "), "id_groupe": id_groupe,
            "niveau_gravite": gravite(nb, None), "type_incident": "COUPURE_COLLECTIVE" if nb > 1 else "COUPURE_INDIVIDUELLE",
            "id_evenement_coupure": m["id_message"]})
        self._ecrire_incident(z, prod, id_inc, cpt, None, "OUVERT", nb, uuid.UUID(id_groupe), m["id_message"], None)
        if nb == SEUIL_INCIDENT_COLLECTIF:
            self._alerter("COUPURE_COLLECTIVE", "ELEVEE", id_groupe, prod, zone=z,
                          message=f"au moins {nb} compteurs coupés en moins de {FENETRE_GROUPE_MIN} min "
                                  f"à {info['quartier']} ({info['commune']})", anti_repetition_min=0)

    def _groupe(self, z, prod, id_inc):
        """Rattache une coupure à l'incident collectif de sa zone (ou en crée un).
        Les groupes récents d'une zone sont indexés par heure de début (ZSET) : une coupure
        reçue en retard rejoint quand même le bon groupe."""
        cle_g = f"sg:groupes:zone:{z}"
        t = epoch(prod)
        proches = self.r.zrangebyscore(cle_g, t - FENETRE_GROUPE_MIN * 60, t + FENETRE_GROUPE_MIN * 60,
                                       withscores=True)
        if proches:
            id_groupe = min(proches, key=lambda x: abs(x[1] - t))[0]
            nb = int(self.r.get(f"sg:groupe:{id_groupe}:nb") or 0) + 1
            self.p.zadd(cle_g, {id_groupe: t}, lt=True)     # début du groupe = coupure la plus ancienne
        else:
            id_groupe, nb = str(uuid.uuid5(uuid.NAMESPACE_OID, "groupe-" + str(id_inc))), 1
            self.p.zadd(cle_g, {id_groupe: t})
            self.p.zremrangebyscore(cle_g, "-inf", t - 2 * 24 * 3600)
        # Taille du groupe conservée 2 jours : la gravité finale est calculée à la clôture
        self.p.incr(f"sg:groupe:{id_groupe}:nb")
        self.p.expire(f"sg:groupe:{id_groupe}:nb", 2 * 24 * 3600)
        return id_groupe, nb

    def _retour_tension(self, m, prod):
        cpt = m["id_compteur"]
        ouvert = self.r.hget(f"sg:compteur:{cpt}", "incident")
        if not ouvert:
            # Pas d'incident ouvert : la coupure est peut-être en retard, on garde le retour 6 h
            self.p.hset(f"sg:retour_attente:{cpt}", mapping={"id": m["id_message"], "prod": prod.isoformat()})
            self.p.expire(f"sg:retour_attente:{cpt}", 6 * 3600)
            self.stats["retours_orphelins"] += 1
            return
        self._clore(cpt, ouvert, prod, m["id_message"], statut="CLOS")

    # ------------------------------------------------------------------ incidents
    def _clore(self, cpt, id_inc, fin, id_retour, statut):
        inc = self.r.hgetall(f"sg:incident:{id_inc}")
        cle = f"sg:compteur:{cpt}"
        self.p.hdel(cle, "incident")
        self.p.hset(cle, "etat", "ALIMENTE")
        self.p.srem("sg:incidents:actifs", id_inc)
        z = self.info[cpt]["id_zone"]
        self.p.decr(f"sg:coupures:zone:{z}")
        self.p.delete(f"sg:incident:{id_inc}")
        if not inc:
            return
        debut = lire_date(inc["date_debut"].replace(" ", "T"))
        nb = int(self.r.get(f"sg:groupe:{inc['id_groupe']}:nb") or 1)
        self._ecrire_incident(z, debut, uuid.UUID(id_inc), cpt, fin, statut, nb, uuid.UUID(inc["id_groupe"]),
                              inc["id_evenement_coupure"], id_retour)
        if statut == "CLOS":
            self.stats["incidents_clos"] += 1

    def _ecrire_incident(self, z, debut, id_inc, cpt, fin, statut, nb, id_groupe, id_ev_c, id_ev_r):
        if not self.cs:
            return
        duree = (fin - debut).total_seconds() / 60 if fin else None
        fut = self.cs.execute_async(self.ins_incident, (
            int(z), debut.strftime("%Y-%m"), debut, uuid.UUID(str(id_inc)), cpt, fin, duree, statut,
            "COUPURE_COLLECTIVE" if nb > 1 else "COUPURE_INDIVIDUELLE", gravite(nb, duree), "COMPTEUR",
            id_groupe, int(nb), uuid.UUID(str(id_ev_c)), uuid.UUID(str(id_ev_r)) if id_ev_r else None))
        fut.add_errback(lambda e: self.stats.__setitem__("erreurs_cassandra", self.stats["erreurs_cassandra"] + 1))

    # ------------------------------------------------------------------ compteurs silencieux
    def _controle_silences(self):
        if self.dernier_controle and self.horloge - self.dernier_controle < timedelta(minutes=30):
            return
        self.dernier_controle = self.horloge
        limite = epoch(self.horloge) - DELAI_SILENCE_MIN * 60
        muets = self.r.zrangebyscore("sg:dernier_contact", "-inf", limite, withscores=True)
        p = self.r.pipeline(transaction=False)
        for cpt, dernier in muets:
            etat = self.r.hget(f"sg:compteur:{cpt}", "etat")
            if etat in ("SILENCIEUX", "RESILIE"):
                continue
            self.p = p
            p.hset(f"sg:compteur:{cpt}", "etat", "SILENCIEUX")
            self._alerter("COMPTEUR_SILENCIEUX", "FAIBLE", cpt, self.horloge, cpt=cpt,
                          message=f"aucun message depuis le {depuis_epoch(dernier):%d/%m %H:%M} : défaut de "
                                  f"communication probable (ne prouve pas une coupure)")
            self.stats["compteurs_silencieux"] += 1
        p.execute()

    # ------------------------------------------------------------------ alertes
    def _alerter(self, type_alerte, grav, objet, instant, cpt=None, zone=None, message="",
                 anti_repetition_min=ANTI_REPETITION_MIN):
        """Détection : publie l'alerte dans Kafka. Anti-répétition en temps SIMULÉ."""
        cle = f"{type_alerte}|{objet}"
        derniere = self.r.hget("sg:derniere_alerte", cle)
        if derniere and epoch(instant) - float(derniere) < anti_repetition_min * 60 and anti_repetition_min:
            self.stats["alertes_repetees_evitees"] += 1
            return
        self.p.hset("sg:derniere_alerte", cle, epoch(instant))
        info = self.info.get(cpt) if cpt else None
        if zone is None and info:
            zone = info["id_zone"]
        alerte = {"id_alerte": id_alerte(type_alerte, objet, instant), "type_alerte": type_alerte, "gravite": grav,
                  "id_compteur": cpt, "id_zone": zone, "horodatage_detection": instant.isoformat(),
                  "message": message, "regle": type_alerte, "statut": "DETECTEE"}
        self.prod.produce(TOPIC_ALERTES, key=str(objet), value=encoder(alerte))
        self.stats["alertes_" + type_alerte.lower()] += 1


def charger_compteurs(cs):
    zones = [r.id_zone for r in cs.execute("SELECT DISTINCT id_zone FROM compteurs_par_zone")]
    info = {}
    for z in zones:
        for c in cs.execute("SELECT id_zone, id_compteur, quartier, commune, puissance_souscrite_kva "
                            "FROM compteurs_par_zone WHERE id_zone = %s", (z,)):
            info[c.id_compteur] = {"id_zone": c.id_zone, "quartier": c.quartier, "commune": c.commune,
                                   "puissance": c.puissance_souscrite_kva}
    return info


def boucle(nom_groupe, topics, traiter_lot, sur_stats, arret, intervalle_stats=5.0):
    """Boucle de consommation commune : lots de messages, validation des offsets après traitement."""
    consommateur = creer_consommateur(nom_groupe, topics)
    r = client_redis()
    derniere = time.time()
    pret = False
    try:
        while not arret["stop"]:
            lot = consommateur.consume(num_messages=500, timeout=1.0)
            if not pret and consommateur.assignment():
                r.set(f"sg:pret:{nom_groupe}", 1, ex=3600)
                pret = True
                print(f"[{nom_groupe}] prêt, partitions : {[p.partition for p in consommateur.assignment()]}")
            valides = [msg for msg in lot if not msg.error()]
            if valides:
                traiter_lot(valides)
                consommateur.commit(asynchronous=False)
            if time.time() - derniere >= intervalle_stats:
                derniere = time.time()
                sur_stats(consommateur)
    finally:
        sur_stats(consommateur)
        consommateur.close()


def retard_kafka(consommateur):
    """Nombre de messages publiés mais pas encore traités (lag), toutes partitions confondues."""
    total = 0
    for tp in consommateur.assignment():
        bas, haut = consommateur.get_watermark_offsets(tp, timeout=2, cached=False)
        pos = consommateur.position([tp])[0].offset
        if pos < 0:          # position pas encore connue : on part du dernier offset validé
            pos = consommateur.committed([tp], timeout=2)[0].offset
        total += max(0, haut - pos) if pos >= 0 else 0
    return total


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--groupe", default="moteur-regles")
    a = ap.parse_args(argv)
    arret = {"stop": False}
    signal.signal(signal.SIGTERM, lambda *_: arret.update(stop=True))
    signal.signal(signal.SIGINT, lambda *_: arret.update(stop=True))
    cs = session_cassandra()
    r = client_redis()
    moteur = Moteur(r, cs, creer_producteur("moteur-regles"), charger_compteurs(cs))
    print(f"[moteur] {len(moteur.info)} compteurs connus")

    def traiter_lot(lot):
        for msg in lot:
            moteur.traiter(msg.value())
        moteur.prod.poll(0)

    def sur_stats(c):
        moteur.prod.flush(10)
        s = dict(moteur.stats)
        s["horloge"] = str(moteur.horloge) if moteur.horloge else ""
        s["retard_kafka"] = retard_kafka(c)
        r.hset("sg:stats:moteur", mapping={k: v for k, v in s.items()})

    boucle(a.groupe, [TOPIC_MESURES, TOPIC_EVENEMENTS], traiter_lot, sur_stats, arret)
    print(f"[moteur] arrêt : {dict(moteur.stats)}")


if __name__ == "__main__":
    main()
