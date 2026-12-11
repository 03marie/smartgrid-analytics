"""
Construction des incidents à partir des événements COUPURE / RETOUR_TENSION.

Règles (paramétrables, ce sont des hypothèses du projet) :
- Idempotence : un événement déjà vu (même id_evenement) est ignoré.
- Ordre : les événements d'un compteur sont traités dans l'ordre de PRODUCTION,
  ce qui corrige les arrivées tardives ou désordonnées.
- COUPURE sans incident ouvert             -> ouvre un incident.
- RETOUR_TENSION avec incident ouvert      -> clôt l'incident, calcule la durée.
- COUPURE alors qu'un incident est ouvert  -> le retour précédent a été perdu :
  l'incident précédent passe en CLOTURE_INCONNUE (date de fin inconnue) et un
  nouvel incident est ouvert.
- RETOUR_TENSION sans incident ouvert       -> orphelin (la coupure n'a pas été reçue),
  compté mais sans incident créé.
- Regroupement : les coupures d'une même zone qui commencent à moins de
  FENETRE_GROUPE_MIN minutes d'intervalle forment un incident collectif.

Ce module est partagé par le chargement historique et par le consommateur Kafka.
"""
import uuid
from dataclasses import dataclass

import pandas as pd

ESPACE_UUID = uuid.UUID("5f0c1b8e-6a1d-4c0e-9a51-7d2f3e8b9c10")   # rend les identifiants reproductibles
FENETRE_GROUPE_MIN = 10
SEUIL_GROUPE_MOYEN, SEUIL_GROUPE_ELEVE = 20, 50
SEUIL_DUREE_MOYENNE_MIN, SEUIL_DUREE_ELEVEE_MIN = 60, 180


def id_incident(id_evenement_coupure) -> uuid.UUID:
    """Identifiant déterministe : recharger les mêmes événements redonne les mêmes incidents."""
    return uuid.uuid5(ESPACE_UUID, str(id_evenement_coupure))


def gravite(nb_compteurs: int, duree_min) -> str:
    if nb_compteurs >= SEUIL_GROUPE_ELEVE or (duree_min is not None and duree_min >= SEUIL_DUREE_ELEVEE_MIN):
        return "ELEVEE"
    if nb_compteurs >= SEUIL_GROUPE_MOYEN or (duree_min is not None and duree_min >= SEUIL_DUREE_MOYENNE_MIN):
        return "MOYENNE"
    return "FAIBLE"


@dataclass
class BilanIncidents:
    evenements_recus: int = 0
    doublons_ignores: int = 0
    incidents: int = 0
    clos: int = 0
    ouverts: int = 0
    cloture_inconnue: int = 0
    retours_orphelins: int = 0


def construire_incidents(evenements: pd.DataFrame, zone_par_compteur: dict):
    """evenements : colonnes id_evenement, id_compteur, type_evenement, horodatage_production.
    Retourne (DataFrame des incidents, BilanIncidents)."""
    b = BilanIncidents(evenements_recus=len(evenements))
    ev = evenements[evenements.type_evenement.isin(["COUPURE", "RETOUR_TENSION"])]
    avant = len(ev)
    ev = ev.drop_duplicates("id_evenement")
    b.doublons_ignores = int(avant - len(ev))
    ev = ev.sort_values(["id_compteur", "horodatage_production", "type_evenement"])

    lignes = []
    for cpt, g in ev.groupby("id_compteur", sort=False):
        ouvert = None
        for ide, typ, t in zip(g.id_evenement, g.type_evenement, g.horodatage_production):
            if typ == "COUPURE":
                if ouvert is not None:
                    ouvert.update(statut="CLOTURE_INCONNUE")
                    lignes.append(ouvert)
                ouvert = {"id_incident": id_incident(ide), "id_compteur": cpt,
                          "id_zone": zone_par_compteur.get(cpt), "date_debut": t, "date_fin": pd.NaT,
                          "statut": "OUVERT", "id_evenement_coupure": uuid.UUID(str(ide)),
                          "id_evenement_retour": None}
            else:  # RETOUR_TENSION
                if ouvert is None:
                    b.retours_orphelins += 1
                    continue
                ouvert.update(date_fin=t, statut="CLOS", id_evenement_retour=uuid.UUID(str(ide)))
                lignes.append(ouvert)
                ouvert = None
        if ouvert is not None:
            lignes.append(ouvert)

    inc = pd.DataFrame(lignes)
    if inc.empty:
        return inc, b
    inc["duree_min"] = (inc.date_fin - inc.date_debut).dt.total_seconds() / 60

    # Regroupement des coupures simultanées d'une même zone (incident collectif)
    inc = inc.sort_values(["id_zone", "date_debut"]).reset_index(drop=True)
    groupe, debut_groupe, zone_prec = [], None, None
    courant = None
    for z, t, idi in zip(inc.id_zone, inc.date_debut, inc.id_incident):
        if z != zone_prec or (t - debut_groupe) > pd.Timedelta(minutes=FENETRE_GROUPE_MIN):
            courant, debut_groupe, zone_prec = uuid.uuid5(ESPACE_UUID, "groupe-" + str(idi)), t, z
        groupe.append(courant)
    inc["id_groupe"] = groupe
    inc["nb_compteurs_groupe"] = inc.groupby("id_groupe").id_incident.transform("count").astype(int)
    inc["type_incident"] = ["COUPURE_COLLECTIVE" if n > 1 else "COUPURE_INDIVIDUELLE" for n in inc.nb_compteurs_groupe]
    inc["niveau_gravite"] = [gravite(n, None if pd.isna(d) else d)
                             for n, d in zip(inc.nb_compteurs_groupe, inc.duree_min)]
    inc["source_detection"] = "COMPTEUR"
    inc["mois"] = inc.date_debut.dt.strftime("%Y-%m")

    b.incidents = len(inc)
    b.clos = int((inc.statut == "CLOS").sum())
    b.ouverts = int((inc.statut == "OUVERT").sum())
    b.cloture_inconnue = int((inc.statut == "CLOTURE_INCONNUE").sum())
    return inc, b
