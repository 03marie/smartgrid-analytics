"""
TRANSFORMATION des mesures d'un mois (politique documentée, hypothèses du projet) :

1. Doublons : une seule mesure par (compteur, demi-heure) ; la dernière reçue est gardée.
2. Valeurs aberrantes : kWh négatif, kWh supérieur à ce que la puissance souscrite permet
   en 30 min (+ 50 % de marge), tension négative ou > 400 V. Elles ne sont jamais chargées
   telles quelles.
3. Valeurs manquantes : on construit la grille attendue (toutes les demi-heures où le
   compteur est en service, entre sa pose et sa résiliation) et on repère les trous.
   - Trou COURT (1 ou 2 demi-heures, soit au plus 1 h) encadré par deux mesures valides :
     interpolation linéaire (qualite = INTERPOLE ; CORRIGE si la valeur était aberrante).
   - Trou LONG : laissé vide. Un long silence signale une panne de communication ou de
     compteur : inventer des valeurs masquerait le problème et fausserait les analyses.
     L'interpolation n'est utilisée que lorsqu'elle est justifiable.
"""
import numpy as np
import pandas as pd

TROU_MAX_INTERPOLE = 2          # demi-heures
MARGE_PHYSIQUE = 1.5            # 150 % de la puissance souscrite sur 30 min


def nettoyer_mesures(brut: pd.DataFrame, compteurs: pd.DataFrame, debut: pd.Timestamp, fin: pd.Timestamp):
    st = {"lignes_source": len(brut)}
    m = brut.drop_duplicates(["id_compteur", "horodatage"], keep="last")
    st["doublons"] = st["lignes_source"] - len(m)

    ref = compteurs.set_index("id_compteur")
    m = m[m.id_compteur.isin(ref.index)]
    st["compteurs_inconnus"] = st["lignes_source"] - st["doublons"] - len(m)
    max_phys = m.id_compteur.map(ref.puissance_souscrite_kva).to_numpy() * 0.5 * MARGE_PHYSIQUE
    kwh, tension = m.kwh.to_numpy(float), m.tension.to_numpy(float)
    aberrant = (~np.isfinite(kwh)) | (kwh < 0) | (kwh > max_phys) | (tension < 0) | (tension > 400)
    st["aberrantes"] = int(aberrant.sum())

    # ---- grille compteurs x demi-heures du mois
    ids = ref.index.to_numpy()
    pos = {c: i for i, c in enumerate(ids)}
    slots = pd.date_range(debut, fin, freq="30min", inclusive="left")
    S, n = len(slots), len(ids)
    ci = m.id_compteur.map(pos).to_numpy()
    si = ((m.horodatage - debut) / pd.Timedelta(minutes=30)).to_numpy().astype(int)
    dans = (si >= 0) & (si < S)
    ci, si, kwh, tension, aberrant = ci[dans], si[dans], kwh[dans], tension[dans], aberrant[dans]

    K = np.full((n, S), np.nan)
    T = np.full((n, S), np.nan)
    present = np.zeros((n, S), bool)
    valide = np.zeros((n, S), bool)
    K[ci, si], T[ci, si] = kwh, tension
    present[ci, si] = True
    valide[ci, si] = ~aberrant

    # demi-heures attendues : compteur posé et pas encore résilié
    t_slots = slots.to_numpy()
    pose = ref.date_pose.to_numpy(dtype="datetime64[ns]")
    resil = ref.date_resiliation.fillna(pd.Timestamp("2262-01-01")).to_numpy(dtype="datetime64[ns]")
    attendu = (t_slots[None, :] >= pose[:, None]) & (t_slots[None, :] < resil[:, None])
    st["attendues"] = int(attendu.sum())
    st["manquantes"] = int((attendu & ~present).sum())
    st["kwh_source_valide"] = float(np.round(K[valide].sum(), 3))
    st["mesures_valides"] = int(valide.sum())

    # ---- interpolation des trous courts (absents ou aberrants) encadrés par deux valeurs valides
    a_combler = attendu & ~valide
    qualite = np.full((n, S), "", dtype=object)
    qualite[valide] = "MESURE"
    interpole = corrige = 0
    lignes = np.flatnonzero(a_combler.any(axis=1))
    for i in lignes:
        trou = a_combler[i].astype(np.int8)
        bords = np.diff(np.concatenate([[0], trou, [0]]))
        for a, b in zip(np.flatnonzero(bords == 1), np.flatnonzero(bords == -1)):   # trou = [a, b[
            if b - a > TROU_MAX_INTERPOLE or a == 0 or b >= S or not (valide[i, a - 1] and valide[i, b]):
                continue
            k0, k1 = K[i, a - 1], K[i, b]
            for j in range(a, b):
                K[i, j] = round(k0 + (k1 - k0) * (j - a + 1) / (b - a + 1), 3)
                if present[i, j]:
                    qualite[i, j] = "CORRIGE"
                    corrige += 1
                else:
                    qualite[i, j] = "INTERPOLE"
                    interpole += 1
                T[i, j] = np.nan                        # la tension n'est pas reconstituée
    st["interpolees"] = interpole
    st["corrigees"] = corrige
    st["aberrantes_ecartees"] = st["aberrantes"] - corrige
    st["trous_non_combles"] = st["manquantes"] - interpole

    ii, jj = np.nonzero(qualite != "")
    sortie = pd.DataFrame({"id_compteur": ids[ii], "horodatage": slots[jj], "kwh": np.round(K[ii, jj], 3),
                           "tension": np.round(T[ii, jj], 1), "qualite": qualite[ii, jj]})
    st["lignes_preparees"] = len(sortie)
    return sortie, st
