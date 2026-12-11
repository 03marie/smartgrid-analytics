"""
Fabrication des mesures demi-horaires et des événements, mois par mois.

Convention : `horodatage` = début de la demi-heure (heure locale du Bénin, UTC+1,
sans heure d'été) ; `kwh` = énergie consommée entre horodatage et horodatage + 30 min.
"""
import uuid

import numpy as np
import pandas as pd

from .config import Config
from .profils import SEGMENTS, construire_profils
from .scenario import Scenario


class FabriqueMesures:
    def __init__(self, cfg: Config, rng: np.random.Generator, zones, compteurs, meteo, feries, sc: Scenario):
        self.cfg, self.rng, self.sc = cfg, rng, sc
        self.ids = compteurs.id_compteur.to_numpy()
        self.n = len(compteurs)
        self.seg = np.array([SEGMENTS.index(s) for s in compteurs.segment])
        self.conso_jour = compteurs._conso_jour.to_numpy()
        self.beta = np.array([cfg.beta_chaleur[s] for s in compteurs.segment])
        # Seuil de surconsommation : 90 % de la puissance souscrite sur 30 min (cos phi ~ 0,9)
        self.seuil = compteurs.puissance_souscrite_kva.to_numpy() * 0.5 * 0.9
        commune_zone = dict(zip(zones.id_zone, zones.commune))
        villes = sorted(meteo.ville.unique())
        self.ville = np.array([villes.index(commune_zone[z]) for z in compteurs.id_zone])
        self.fragile = np.isin(compteurs.id_zone.to_numpy(), sc.zones_fragiles)
        # Température horaire [ville, heure depuis t0]
        m = meteo.pivot(index="horodatage", columns="ville", values="temperature_c")[villes]
        self.temp_h = m.to_numpy().T
        self.feries = set(pd.to_datetime(feries.date).dt.date)
        self.profils = construire_profils()
        self.biais_compteur = rng.lognormal(0, 0.08, size=self.n)   # écart individuel durable
        # Coupures survenues pendant une suspension : le compteur n'est déjà plus alimenté
        cc, su = sc.coupures_compteurs, sc.suspensions
        if len(su):
            x = cc.reset_index().merge(su, on="idx", suffixes=("", "_s"))
            x = x[(x.debut >= x.debut_s) & (x.debut < x.fin_s)]
            cc = cc.drop(index=x["index"].unique())
        self.coupures_hors_susp = cc

    # ------------------------------------------------------------------
    def mois(self, m0: int, m1: int):
        """Mesures et événements pour l'intervalle [m0, m1) en minutes depuis t0."""
        cfg, rng, sc, n = self.cfg, self.rng, self.sc, self.n
        s = np.arange(m0, m1, 30)                           # début de chaque demi-heure
        S = len(s)
        ts = sc.t0 + pd.to_timedelta(s, unit="min")
        sod = (s % 1440) // 30
        jour = ts.normalize()
        dates = jour.date
        type_jour = np.where([d in self.feries for d in dates], 2,
                             np.where(ts.dayofweek == 6, 2, np.where(ts.dayofweek == 5, 1, 0)))

        # --- Consommation « normale » ------------------------------------
        prof = self.profils[self.seg[:, None], type_jour[None, :], sod[None, :]]
        temp = self.temp_h[self.ville[:, None], (s // 60)[None, :]]
        chaleur = 1 + self.beta[:, None] * np.maximum(temp - cfg.seuil_chaleur_c, 0)
        tendance = 1 + cfg.croissance_annuelle * s / (365 * 1440)
        j_idx = (s - m0) // 1440
        n_j = j_idx.max() + 1
        var_jour = rng.lognormal(0, 0.10, size=(n, n_j))[:, j_idx]       # variation jour à jour
        bruit = rng.lognormal(-0.15 ** 2 / 2, 0.15, size=(n, S))
        kwh = (self.conso_jour * self.biais_compteur)[:, None] / 48 * prof * chaleur * tendance[None, :] * var_jour * bruit

        # --- Tension : chute en pointe du soir dans les zones fragiles -------
        pointe = ((sod >= 36) & (sod < 44)).astype(float)
        chute = np.where(self.fragile[:, None], 9.0 * pointe[None, :] + 2.0, 1.0 * pointe[None, :])
        tension = cfg.tension_nominale_v - chute + rng.normal(0, 1.5, size=(n, S))

        # --- Pics de surconsommation ---------------------------------------
        for r in self._chevauchent(sc.surconsos.assign(fin=sc.surconsos.debut + 30 * sc.surconsos.nb_demi_heures), m0, m1):
            a, b = self._slots(r.debut, r.fin, m0, S)
            kwh[r.idx, a:b] = self.seuil[r.idx] * r.intensite * rng.uniform(0.95, 1.05, size=b - a)

        # --- Coupures : fraction de la demi-heure alimentée -------------------
        alim = np.ones((n, S))
        for r in self._chevauchent(sc.coupures_compteurs, m0, m1):
            k0, k1 = max(r.debut, m0), min(r.fin, m1)
            a, b = (k0 - m0) // 30, (k1 - m0 - 1) // 30
            if a == b:
                alim[r.idx, a] -= (k1 - k0) / 30
            else:
                alim[r.idx, a] -= (m0 + (a + 1) * 30 - k0) / 30
                alim[r.idx, a + 1:b] = 0
                alim[r.idx, b] -= (k1 - (m0 + b * 30)) / 30
        alim = np.clip(alim, 0, 1)
        kwh *= alim
        tension[alim == 0] = 0.0

        # --- Suspensions (impayés) : alimentation coupée par le distributeur ---
        for r in self._chevauchent(sc.suspensions, m0, m1):
            a, b = self._slots(r.debut, r.fin, m0, S)
            kwh[r.idx, a:b] = 0.0
            tension[r.idx, a:b] = 0.0

        # --- Anomalies : fraude (chute durable) et compteur bloqué ------------
        for r in self._chevauchent(sc.anomalies, m0, m1):
            a, b = self._slots(r.debut, r.fin, m0, S)
            kwh[r.idx, a:b] = kwh[r.idx, a:b] * r.facteur

        # --- Alertes de surconsommation émises par le compteur ----------------
        alerte = kwh > self.seuil[:, None]

        # --- Présence des mesures --------------------------------------------
        present = (s[None, :] >= sc.pose_min[:, None]) & (s[None, :] < sc.resil_min[:, None])
        silence = np.zeros((n, S), dtype=bool)
        for r in self._chevauchent(sc.silences, m0, m1):
            a, b = self._slots(r.debut, r.fin, m0, S)
            silence[r.idx, a:b] = True
        present &= ~silence
        present &= rng.random((n, S)) >= cfg.taux_manquant_isole

        kwh = np.round(kwh, 3)
        tension = np.round(tension, 1)
        ii, tt = np.nonzero(present)
        k = kwh[ii, tt]
        v = tension[ii, tt]

        # --- Valeurs aberrantes (transmission corrompue) ----------------------
        nb_ab = rng.binomial(len(k), cfg.taux_aberrant)
        pos = rng.choice(len(k), size=nb_ab, replace=False)
        types_ab = rng.choice(["KWH_NEGATIF", "KWH_X100", "TENSION_HORS_PLAGE"], size=nb_ab, p=[0.35, 0.4, 0.25])
        aberrants = pd.DataFrame({"id_compteur": self.ids[ii[pos]], "horodatage": ts[tt[pos]],
                                  "type_defaut": types_ab, "kwh_reel": k[pos], "tension_reelle": v[pos]})
        k[pos[types_ab == "KWH_NEGATIF"]] *= -1
        k[pos[types_ab == "KWH_NEGATIF"]] -= 0.01
        k[pos[types_ab == "KWH_X100"]] *= 100
        v[pos[types_ab == "TENSION_HORS_PLAGE"]] = 999.9

        mesures = pd.DataFrame({
            "id_compteur": pd.Categorical.from_codes(ii, categories=self.ids),
            "horodatage": ts[tt], "kwh": k, "tension": v,
        })
        # --- Doublons (retransmission) ----------------------------------------
        nb_dbl = rng.binomial(len(mesures), cfg.taux_doublon)
        if nb_dbl:
            mesures = pd.concat([mesures, mesures.iloc[rng.choice(len(mesures), nb_dbl, replace=False)]],
                                ignore_index=True)

        evenements = self._evenements(m0, m1, s, ts, alerte & present, kwh, silence)
        return mesures, evenements, aberrants

    # ------------------------------------------------------------------
    def _evenements(self, m0, m1, s, ts, alerte, kwh, silence):
        cfg, rng, sc = self.cfg, self.rng, self.sc
        lignes = []

        def muet(i, minute):
            """Le compteur ne peut pas émettre (hors service ou silencieux)."""
            if minute < sc.pose_min[i] or minute >= sc.resil_min[i]:
                return True
            if m0 <= minute < m1:
                return silence[i, (minute - m0) // 30]
            return False

        cc = self.coupures_hors_susp
        cc = cc[((cc.debut >= m0) & (cc.debut < m1)) | ((cc.fin >= m0) & (cc.fin < m1))]
        for r in cc.itertuples(index=False):
            if m0 <= r.debut < m1 and not muet(r.idx, r.debut):
                lignes.append((r.idx, "COUPURE", r.debut * 60 + int(rng.integers(0, 20)), 0.0, "V"))
            if m0 <= r.fin < m1 and r.fin < sc.n_minutes and not muet(r.idx, r.fin) \
                    and rng.random() >= cfg.taux_retour_perdu:
                lignes.append((r.idx, "RETOUR_TENSION", r.fin * 60 + int(rng.integers(0, 20)),
                               round(float(rng.normal(cfg.tension_nominale_v, 2)), 1), "V"))
        ia, ta = np.nonzero(alerte)
        for i, t in zip(ia, ta):
            lignes.append((int(i), "ALERTE_SURCONSO", int(s[t] + 30) * 60 - int(rng.integers(1, 120)),
                           float(kwh[i, t]), "kWh"))
        if not lignes:
            return pd.DataFrame()
        ev = pd.DataFrame(lignes, columns=["idx", "type_evenement", "sec", "valeur", "unite"])
        delai = rng.lognormal(np.log(4), 0.6, size=len(ev))
        tardif = rng.random(len(ev)) < cfg.taux_evenement_tardif
        delai[tardif] += rng.uniform(3600, 6 * 3600, size=tardif.sum())
        ev["horodatage_production"] = sc.t0 + pd.to_timedelta(ev.sec, unit="s")
        ev["horodatage_reception"] = ev.horodatage_production + pd.to_timedelta(np.round(delai), unit="s")
        ev["id_evenement"] = [str(uuid.UUID(bytes=rng.bytes(16), version=4)) for _ in range(len(ev))]
        ev["id_compteur"] = self.ids[ev.idx]
        ev["version_format"] = cfg.version_format
        # Retransmissions : même id_evenement reçu une seconde fois (test d'idempotence)
        dbl = ev.sample(n=rng.binomial(len(ev), cfg.taux_doublon_evenement), random_state=rng)
        dbl = dbl.assign(horodatage_reception=dbl.horodatage_reception + pd.Timedelta(seconds=30))
        ev = pd.concat([ev, dbl], ignore_index=True).sort_values("horodatage_reception")
        return ev[["id_evenement", "id_compteur", "type_evenement", "horodatage_production",
                   "horodatage_reception", "valeur", "unite", "version_format"]].reset_index(drop=True)

    @staticmethod
    def _chevauchent(df, m0, m1):
        if len(df) == 0:
            return []
        return df[(df.debut < m1) & (df.fin > m0)].itertuples(index=False)

    @staticmethod
    def _slots(debut, fin, m0, S):
        a = max(0, (debut - m0) // 30)
        b = min(S, -(-(fin - m0) // 30))
        return int(a), int(b)
