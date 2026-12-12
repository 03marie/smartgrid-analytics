"""
Évalue la détection d'anomalies (mart.compteurs_a_controler) contre la VÉRITÉ TERRAIN
du générateur (data/verite_terrain/anomalies_compteurs.csv) : précision, rappel, délai.
Compare aussi avec la règle « naïve » du sujet, sans filtre sur le statut (SCD2).

    python sql/decisionnel/evaluer_detection.py
"""
import sys
from pathlib import Path

import pandas as pd

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE))
from etl.base import connexion_pg  # noqa: E402

NAIVE = """
WITH glissant AS (
  SELECT code_compteur, debut_semaine, kwh_semaine,
         AVG(kwh_semaine) OVER (PARTITION BY code_compteur ORDER BY debut_semaine
                                ROWS BETWEEN 4 PRECEDING AND 1 PRECEDING) AS moy_4s
  FROM mart.conso_hebdo_compteur)
SELECT DISTINCT code_compteur FROM glissant WHERE kwh_semaine < 0.3 * moy_4s"""


def evaluer(signales: set, vrais: set, libelle: str):
    tp = len(signales & vrais)
    p = tp / len(signales) if signales else 0
    r = tp / len(vrais) if vrais else 0
    print(f"{libelle:<45} signalés {len(signales):>4} | vrais positifs {tp:>3} | faux positifs {len(signales - vrais):>3} "
          f"| précision {p:6.1%} | rappel {r:6.1%}")


def main():
    cx = connexion_pg()
    vt = pd.read_csv(RACINE / "data" / "verite_terrain" / "anomalies_compteurs.csv", parse_dates=["debut"])
    vrais = set(vt.id_compteur)
    s = pd.DataFrame(cx.execute("SELECT code_compteur, debut_semaine FROM mart.compteurs_a_controler").fetchall(),
                     columns=["code_compteur", "semaine"])
    naive = {r[0] for r in cx.execute(NAIVE)}
    st = pd.read_csv(RACINE / "data" / "raw" / "referentiels" / "compteurs_statuts.csv")
    print(f"Vérité terrain : {len(vrais)} compteurs en anomalie "
          f"({(vt.type_anomalie == 'FRAUDE').sum()} fraudes, {(vt.type_anomalie == 'PANNE_COMPTEUR').sum()} pannes)\n")
    evaluer(naive, vrais, "Règle du sujet (sans filtre de statut)")
    evaluer(set(s.code_compteur), vrais, "Règle retenue (semaines complètes, ACTIF)")
    fp = naive - vrais
    expl = fp & set(st[st.statut.isin(["SUSPENDU", "RESILIE", "EN_MAINTENANCE"])].id_compteur)
    print(f"\nFaux positifs de la règle du sujet expliqués par le statut (SCD2) : {len(expl)} / {len(fp)}")
    m = s.merge(vt, left_on="code_compteur", right_on="id_compteur")
    m["delai_jours"] = (pd.to_datetime(m.semaine) - m.debut.dt.normalize()).dt.days + 7
    print("\nDélai de détection (jours entre le début réel et la fin de la semaine signalée) :")
    print(m.groupby("type_anomalie").delai_jours.describe()[["count", "mean", "50%", "max"]].round(1).to_string())
    rates = vt[~vt.id_compteur.isin(s.code_compteur)]
    if len(rates):
        print("\nAnomalies non détectées :")
        print(rates[["id_compteur", "type_anomalie", "debut", "fin"]].to_string(index=False))


if __name__ == "__main__":
    main()
