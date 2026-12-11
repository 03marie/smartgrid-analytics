"""
Scénario de la période : tout ce qui « arrive » au réseau, tiré une seule fois
pour toute la période (les événements peuvent chevaucher deux mois).

Les temps internes sont en MINUTES depuis le début de la période (entiers).
Le résultat sert à fabriquer les mesures mois par mois, et une partie est
exportée comme VÉRITÉ TERRAIN (cachée à l'ETL, utile pour évaluer les détections).
"""
from dataclasses import dataclass
from datetime import timedelta

import numpy as np
import pandas as pd

from .config import Config

MIN_JOUR = 24 * 60


@dataclass
class Scenario:
    t0: pd.Timestamp
    n_minutes: int
    zones_fragiles: list
    coupures: pd.DataFrame          # une ligne par coupure réelle (vérité terrain)
    coupures_compteurs: pd.DataFrame  # intervalles fusionnés par compteur : idx, debut, fin, id_coupure
    anomalies: pd.DataFrame          # idx, type, debut, fin, facteur
    silences: pd.DataFrame           # idx, debut, fin
    surconsos: pd.DataFrame          # idx, debut, nb_demi_heures, intensite
    pose_min: np.ndarray             # minute de pose (<= 0 si avant la période)
    resil_min: np.ndarray            # minute de résiliation (n_minutes si aucune)
    suspensions: pd.DataFrame        # idx, debut, fin
    statuts_ajoutes: pd.DataFrame    # statuts EN_MAINTENANCE issus des pannes


def _en_minutes(t0, d):
    return int((pd.Timestamp(d) - t0) / pd.Timedelta(minutes=1))


def construire_scenario(cfg: Config, rng: np.random.Generator, zones: pd.DataFrame,
                        compteurs: pd.DataFrame, statuts: pd.DataFrame, meteo: pd.DataFrame) -> Scenario:
    t0 = pd.Timestamp(cfg.date_debut)
    n_minutes = ((cfg.date_fin - cfg.date_debut).days + 1) * MIN_JOUR
    n_jours = n_minutes // MIN_JOUR
    n = len(compteurs)
    idx_par_id = {c: i for i, c in enumerate(compteurs.id_compteur)}

    # --- Cycle de vie ---------------------------------------------------------
    pose_min = np.array([_en_minutes(t0, d) for d in compteurs.date_pose])
    resil_min = np.full(n, n_minutes)
    susp = []
    for cid, g in statuts.sort_values("date_effet").groupby("id_compteur"):
        i = idx_par_id[cid]
        debut_s = None
        for st, d in zip(g.statut, g.date_effet):
            m = _en_minutes(t0, d)
            if st == "RESILIE":
                resil_min[i] = m
            elif st == "SUSPENDU":
                debut_s = m
            elif st == "ACTIF" and debut_s is not None:
                susp.append((i, debut_s, m))
                debut_s = None
    suspensions = pd.DataFrame(susp, columns=["idx", "debut", "fin"])

    # --- Zones fragiles (vétusté du réseau) -----------------------------------
    zones_fragiles = sorted(rng.choice(zones.id_zone.values, size=cfg.nb_zones_fragiles, replace=False).tolist())

    # --- Coupures collectives par zone ----------------------------------------
    pluie_jour = (meteo.assign(jour=meteo.horodatage.dt.normalize())
                  .groupby(["ville", "jour"]).precipitations_mm.sum())
    zone_cpts = {z: np.where(compteurs.id_zone.values == z)[0] for z in zones.id_zone}
    poids_h_normal = np.ones(24); poids_h_normal[18:23] = 3.0          # surcharge à la pointe du soir
    poids_h_orage = poids_h_normal.copy(); poids_h_orage[13:21] += 4.0   # orages
    coupures, liens = [], []
    id_c = 1
    for _, z in zones.iterrows():
        mult = cfg.mult_zone_fragile if z.id_zone in zones_fragiles else 1.0
        cpts = zone_cpts[z.id_zone]
        if len(cpts) == 0:
            continue
        for j in range(n_jours):
            jour = t0 + pd.Timedelta(days=j)
            orage = pluie_jour.get((z.commune, jour), 0.0) >= 5.0
            taux = cfg.taux_coupure_zone_jour * mult * (cfg.mult_orage if orage else 1.0)
            for _ in range(rng.poisson(taux)):
                p = poids_h_orage if orage else poids_h_normal
                debut = j * MIN_JOUR + int(rng.choice(24, p=p / p.sum())) * 60 + int(rng.integers(0, 60))
                duree = _duree(rng, cfg.duree_coupure_mediane_min, cfg)
                touches = rng.choice(cpts, size=max(1, int(len(cpts) * rng.uniform(0.3, 1.0))), replace=False)
                cause = "Intempéries" if orage else str(rng.choice(
                    ["Surcharge transformateur", "Défaut câble", "Maintenance non planifiée", "Délestage"],
                    p=[0.4, 0.3, 0.1, 0.2]))
                coupures.append((id_c, "COLLECTIVE", z.id_zone, debut, min(debut + duree, n_minutes), cause, len(touches)))
                liens += [(id_c, int(i)) for i in touches]
                id_c += 1

    # --- Coupures individuelles (branchement, disjoncteur...) ------------------
    annees = n_jours / 365.0
    for i in range(n):
        for _ in range(rng.poisson(cfg.coupures_indiv_par_an * annees)):
            debut = int(rng.integers(0, n_minutes - 60))
            duree = _duree(rng, 40.0, cfg)
            coupures.append((id_c, "INDIVIDUELLE", int(compteurs.id_zone[i]), debut,
                             min(debut + duree, n_minutes), "Défaut branchement client", 1))
            liens.append((id_c, i))
            id_c += 1

    coupures = pd.DataFrame(coupures, columns=["id_coupure", "type_coupure", "id_zone", "debut", "fin",
                                               "cause", "nb_compteurs"])
    liens = pd.DataFrame(liens, columns=["id_coupure", "idx"])
    cc = liens.merge(coupures[["id_coupure", "debut", "fin"]], on="id_coupure")
    # On ne garde que les compteurs en service au moment de la coupure
    cc = cc[(cc.debut >= pose_min[cc.idx]) & (cc.debut < resil_min[cc.idx])]
    coupures_compteurs = _fusionner(cc)

    # --- Anomalies : fraudes et pannes de compteur -----------------------------
    anciens = np.where(pose_min <= 0)[0]
    anciens = anciens[resil_min[anciens] == n_minutes]
    n_fraude = int(cfg.part_fraude * n)
    n_panne = int(cfg.part_panne * n)
    choix = rng.choice(anciens, size=n_fraude + n_panne, replace=False)
    anomalies, statuts_ajoutes = [], []
    def marge(j):                       # marges réduites pour les périodes courtes
        return min(j, max(1, n_jours // 6)) * MIN_JOUR
    for i in choix[:n_fraude]:
        debut = int(rng.integers(marge(45), n_minutes - marge(30))) // MIN_JOUR * MIN_JOUR
        anomalies.append((int(i), "FRAUDE", debut, n_minutes, round(float(rng.uniform(0.05, 0.25)), 3)))
    for i in choix[n_fraude:]:
        debut = int(rng.integers(marge(45), n_minutes - marge(40)))
        fin = min(debut + int(rng.integers(5, 31)) * MIN_JOUR, n_minutes)
        anomalies.append((int(i), "PANNE_COMPTEUR", debut, fin, 0.0))
        d_fin = (t0 + pd.Timedelta(minutes=fin)).date()
        statuts_ajoutes += [{"id_compteur": compteurs.id_compteur[i], "statut": "EN_MAINTENANCE", "date_effet": d_fin},
                            {"id_compteur": compteurs.id_compteur[i], "statut": "ACTIF",
                             "date_effet": d_fin + timedelta(days=1)}]
    anomalies = pd.DataFrame(anomalies, columns=["idx", "type_anomalie", "debut", "fin", "facteur"])

    # --- Compteurs silencieux (pas de communication) -------------------------
    sil = []
    for i in rng.choice(n, size=int(cfg.part_compteurs_silencieux * n), replace=False):
        for _ in range(int(rng.integers(1, 4))):
            debut = int(rng.integers(0, n_minutes - MIN_JOUR))
            sil.append((int(i), debut, min(debut + int(rng.integers(6 * 60, 5 * MIN_JOUR)), n_minutes)))
    silences = pd.DataFrame(sil, columns=["idx", "debut", "fin"])

    # --- Pics de surconsommation --------------------------------------------
    nb = rng.poisson(cfg.surconso_par_an * annees, size=n)
    idx = np.repeat(np.arange(n), nb)
    surconsos = pd.DataFrame({
        "idx": idx,
        "debut": rng.integers(0, n_minutes // 30 - 3, size=len(idx)) * 30,
        "nb_demi_heures": rng.integers(1, 4, size=len(idx)),
        "intensite": np.round(rng.uniform(1.05, 1.6, size=len(idx)), 3),
    })

    return Scenario(t0, n_minutes, zones_fragiles, coupures, coupures_compteurs, anomalies, silences,
                    surconsos, pose_min, resil_min, suspensions, pd.DataFrame(statuts_ajoutes))


def _duree(rng, mediane, cfg):
    return int(np.clip(rng.lognormal(np.log(mediane), 0.8), 5, cfg.duree_coupure_max_min))


def _fusionner(cc: pd.DataFrame) -> pd.DataFrame:
    """Fusionne les coupures qui se chevauchent pour un même compteur
    (le compteur ne voit qu'une seule coupure continue)."""
    cc = cc.sort_values(["idx", "debut"])
    sortie = []
    for i, g in cc.groupby("idx", sort=False):
        cur = None
        for idc, d, f in zip(g.id_coupure, g.debut, g.fin):
            if cur and d <= cur[2]:
                cur[2] = max(cur[2], f)
            else:
                if cur:
                    sortie.append(tuple(cur))
                cur = [int(i), int(d), int(f), int(idc)]
        sortie.append(tuple(cur))
    return pd.DataFrame(sortie, columns=["idx", "debut", "fin", "id_coupure"])
