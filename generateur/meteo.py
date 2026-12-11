"""
Météo horaire simulée par ville.

Sud (Cotonou, Abomey-Calavi, Porto-Novo) : climat subéquatorial à deux saisons des pluies
(avril-juillet, septembre-novembre). Nord (Parakou) : une saison des pluies (mai-octobre)
et un harmattan sec de décembre à février, avec de fortes amplitudes jour/nuit.
Normales mensuelles approximatives, utilisées seulement pour la simulation.
"""
from datetime import date, timedelta

import numpy as np
import pandas as pd

#                  J     F     M     A     M     J     J     A     S     O     N     D
CLIMAT = {
    "SUD": {
        "t_moy":    [27.5, 28.5, 29.0, 28.5, 27.5, 26.5, 25.5, 25.5, 26.0, 26.5, 27.5, 27.5],
        "amplitude": [7.0, 7.0, 6.5, 6.0, 5.5, 5.0, 4.5, 4.5, 5.0, 5.5, 6.5, 7.0],
        "humidite": [72, 74, 76, 79, 83, 87, 86, 84, 84, 82, 79, 74],
        "p_pluie":  [0.05, 0.10, 0.20, 0.35, 0.50, 0.60, 0.35, 0.20, 0.30, 0.45, 0.20, 0.05],
    },
    "NORD": {
        "t_moy":    [26.0, 28.5, 30.0, 29.5, 27.5, 26.0, 25.0, 24.5, 25.0, 26.0, 26.5, 25.5],
        "amplitude": [14.0, 14.0, 12.0, 10.0, 8.5, 7.5, 6.5, 6.0, 6.5, 8.0, 11.0, 13.5],
        "humidite": [32, 33, 45, 62, 74, 80, 84, 86, 84, 76, 55, 38],
        "p_pluie":  [0.00, 0.02, 0.08, 0.20, 0.35, 0.45, 0.50, 0.55, 0.55, 0.30, 0.03, 0.00],
    },
}
VILLES = {"Cotonou": "SUD", "Abomey-Calavi": "SUD", "Porto-Novo": "SUD", "Parakou": "NORD"}


def generer_meteo(debut: date, fin: date, rng: np.random.Generator) -> pd.DataFrame:
    heures = pd.date_range(pd.Timestamp(debut), pd.Timestamp(fin + timedelta(days=1)),
                           freq="h", inclusive="left")
    n_jours = len(heures) // 24
    mois = heures.month.values - 1
    heure = heures.hour.values
    sorties = []
    for ville, zc in VILLES.items():
        c = {k: np.array(v) for k, v in CLIMAT[zc].items()}
        # Anomalie journalière persistante (AR(1)) : vagues de chaleur / jours plus frais
        anomalie = np.zeros(n_jours)
        for j in range(1, n_jours):
            anomalie[j] = 0.7 * anomalie[j - 1] + rng.normal(0, 0.6)
        anomalie_h = np.repeat(anomalie, 24)
        # Cycle diurne : minimum vers 5 h, maximum vers 14 h
        cycle = np.cos((heure - 14) / 24 * 2 * np.pi)
        temp = c["t_moy"][mois] + c["amplitude"][mois] / 2 * cycle + anomalie_h + rng.normal(0, 0.4, len(heures))
        hum = c["humidite"][mois] - 12 * cycle * (0.6 if zc == "SUD" else 1.0) + rng.normal(0, 3, len(heures))

        # Pluie : pour chaque jour pluvieux, un épisode de 1 à 4 h (souvent l'après-midi/soir)
        precip = np.zeros(len(heures))
        p_jour = c["p_pluie"][mois[::24][:n_jours]]
        jours_pluie = np.where(rng.random(n_jours) < p_jour)[0]
        for j in jours_pluie:
            debut_h = int(rng.choice(np.arange(24), p=_poids_heure_pluie()))
            duree = int(rng.integers(1, 5))
            intensite = rng.gamma(1.5, 4.0)                    # mm/h, parfois orageux
            for h in range(duree):
                t = j * 24 + debut_h + h
                if t < len(heures):
                    precip[t] += intensite * rng.uniform(0.5, 1.3)
        # La pluie rafraîchit et humidifie (effet sur l'heure et les 3 suivantes)
        effet = np.convolve((precip > 0).astype(float), [1, 0.8, 0.5, 0.25])[:len(heures)]
        temp -= 2.5 * effet
        hum += 12 * effet
        hum = np.clip(hum, 12, 100)

        categorie = np.where(precip >= 10, "Orageux",
                    np.where(precip > 0, "Pluvieux",
                    np.where((zc == "NORD") & np.isin(mois, [11, 0, 1]) & (hum < 45), "Harmattan",
                    np.where(hum > 82, "Nuageux", "Dégagé"))))
        sorties.append(pd.DataFrame({
            "ville": ville, "horodatage": heures,
            "temperature_c": np.round(temp, 1), "humidite_pct": np.round(hum, 0).astype(int),
            "precipitations_mm": np.round(precip, 1), "categorie": categorie,
        }))
    return pd.concat(sorties, ignore_index=True)


def _poids_heure_pluie():
    p = np.ones(24)
    p[13:21] = 3.0        # orages d'après-midi / début de soirée
    p[0:6] = 1.5          # pluies nocturnes (fréquentes sur la côte)
    return p / p.sum()
