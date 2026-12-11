"""
Profils de charge normalisés par segment (48 demi-heures).

Types de jour : 0 = jour ouvré, 1 = samedi, 2 = dimanche ou jour férié.
Chaque profil est normalisé pour que la moyenne d'un jour ouvré vaille 1 :
kWh(demi-heure) = conso_jour / 48 * profil.
Ce module est partagé par le générateur historique et le simulateur de flux temps réel.
"""
import numpy as np

SEGMENTS = ["MENAGE", "COMMERCE", "ADMINISTRATION", "INDUSTRIE"]

# Valeurs horaires (0 h ... 23 h), forme relative
_H = {
    "MENAGE": {
        0: [.55, .5, .5, .5, .5, .6, .85, .9, .7, .6, .6, .65, .7, .7, .65, .65, .7, .9, 1.5, 2.0, 2.1, 1.9, 1.5, .9],
        1: [.6, .55, .5, .5, .5, .55, .7, .85, .85, .85, .85, .9, .95, .95, .9, .9, .9, 1.0, 1.5, 2.0, 2.1, 1.9, 1.6, 1.0],
        2: [.65, .55, .5, .5, .5, .5, .6, .75, .9, 1.0, 1.0, 1.05, 1.1, 1.05, 1.0, .95, .95, 1.0, 1.5, 1.95, 2.0, 1.8, 1.4, .9],
    },
    "COMMERCE": {
        0: [.3, .3, .3, .3, .3, .3, .4, .8, 1.4, 1.7, 1.8, 1.8, 1.7, 1.7, 1.8, 1.8, 1.8, 1.7, 1.6, 1.4, 1.1, .7, .4, .3],
        1: [.3, .3, .3, .3, .3, .3, .4, .8, 1.5, 1.8, 1.9, 1.9, 1.8, 1.8, 1.9, 1.9, 1.8, 1.7, 1.5, 1.3, 1.0, .6, .4, .3],
        2: [.3, .3, .3, .3, .3, .3, .3, .4, .6, .8, .9, .9, .9, .9, .9, .9, .8, .8, .8, .7, .6, .4, .3, .3],
    },
    "ADMINISTRATION": {
        0: [.25, .25, .25, .25, .25, .25, .3, .9, 2.0, 2.3, 2.4, 2.4, 2.2, 2.0, 2.3, 2.3, 2.0, 1.0, .4, .3, .3, .25, .25, .25],
        1: [.25, .25, .25, .25, .25, .25, .25, .35, .6, .7, .7, .7, .5, .35, .3, .3, .3, .3, .3, .3, .25, .25, .25, .25],
        2: [.25] * 24,
    },
    "INDUSTRIE": {
        0: [.6, .6, .6, .6, .6, .7, 1.2, 1.3, 1.35, 1.35, 1.35, 1.3, 1.2, 1.3, 1.35, 1.35, 1.3, 1.3, 1.25, 1.2, 1.15, 1.1, .8, .6],
        1: [.55, .55, .55, .55, .55, .6, .9, 1.0, 1.0, 1.0, 1.0, .95, .9, .8, .7, .6, .6, .55, .55, .55, .55, .55, .55, .55],
        2: [.55] * 24,
    },
}


def _vers_48(h24):
    """Interpolation horaire -> demi-horaire (valeur au milieu de chaque demi-heure)."""
    x = np.arange(24) + 0.5
    xi = np.arange(48) / 2 + 0.25
    return np.interp(xi, x, h24, period=24)


def construire_profils() -> np.ndarray:
    """Retourne un tableau [segment, type_jour, demi_heure] (4 x 3 x 48)."""
    p = np.zeros((len(SEGMENTS), 3, 48))
    for s, seg in enumerate(SEGMENTS):
        for t in range(3):
            p[s, t] = _vers_48(np.array(_H[seg][t], dtype=float))
        p[s] /= p[s, 0].mean()        # normalisation sur le jour ouvré
    return p
