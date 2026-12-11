"""
Point d'entrée du générateur.

Exemples :
    python -m generateur --echantillon                 # 200 compteurs, janvier 2025 (tests)
    python -m generateur                               # 2 000 compteurs, année 2025
    python -m generateur --compteurs 500 --debut 2025-01-01 --fin 2025-03-31 --format csv
"""
import argparse
import json
import time
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from .config import Config
from .mesures import FabriqueMesures
from .meteo import generer_meteo
from .referentiels import (construire_clients_compteurs, construire_historique_statuts,
                           construire_jours_feries, construire_regions_zones, construire_tarifs)
from .scenario import construire_scenario


def main(argv=None):
    ap = argparse.ArgumentParser(description="Générateur de données SmartGrid Analytics (option B)")
    ap.add_argument("--compteurs", type=int, default=2000)
    ap.add_argument("--debut", type=date.fromisoformat, default=date(2024, 7, 1))
    ap.add_argument("--fin", type=date.fromisoformat, default=date(2025, 12, 31))
    ap.add_argument("--graine", type=int, default=42)
    ap.add_argument("--sortie", type=Path, default=Path("data"))
    ap.add_argument("--format", choices=["parquet", "csv"], default="parquet",
                    help="format des fichiers de mesures (csv = gzip)")
    ap.add_argument("--echantillon", action="store_true", help="raccourci : 200 compteurs sur janvier 2025")
    a = ap.parse_args(argv)
    if a.echantillon:
        a.compteurs, a.debut, a.fin = 200, date(2025, 1, 1), date(2025, 1, 31)

    cfg = Config(nb_compteurs=a.compteurs, date_debut=a.debut, date_fin=a.fin, graine=a.graine)
    rng = np.random.default_rng(cfg.graine)
    t_depart = time.time()
    brut, vt = a.sortie / "raw", a.sortie / "verite_terrain"
    for d in [brut / "referentiels", brut / "mesures", brut / "evenements", vt]:
        d.mkdir(parents=True, exist_ok=True)

    print(f"Génération : {cfg.nb_compteurs} compteurs, du {cfg.date_debut} au {cfg.date_fin}")
    regions, zones = construire_regions_zones(rng)
    types, clients, compteurs = construire_clients_compteurs(cfg, rng, zones)
    statuts = construire_historique_statuts(cfg, rng, compteurs)
    tarifs = construire_tarifs(cfg)
    feries = construire_jours_feries(cfg)
    print("  météo horaire...")
    meteo = generer_meteo(cfg.date_debut, cfg.date_fin, rng)
    print("  scénario (coupures, anomalies, silences)...")
    sc = construire_scenario(cfg, rng, zones, compteurs, statuts, meteo)
    statuts = (pd.concat([statuts, sc.statuts_ajoutes], ignore_index=True)
               .sort_values(["id_compteur", "date_effet"]).reset_index(drop=True))

    # --- Référentiels (sources CSV de l'ETL) ---------------------------------
    ref = brut / "referentiels"
    regions.to_csv(ref / "regions.csv", index=False)
    zones.drop(columns="_type").to_csv(ref / "zones.csv", index=False)
    types.to_csv(ref / "types_client.csv", index=False)
    clients.to_csv(ref / "clients.csv", index=False)
    compteurs.drop(columns=["segment", "_conso_jour"]).to_csv(ref / "compteurs.csv", index=False)
    statuts.to_csv(ref / "compteurs_statuts.csv", index=False)
    tarifs.to_csv(ref / "tarifs.csv", index=False)
    feries.to_csv(ref / "jours_feries.csv", index=False)
    meteo.to_csv(ref / "meteo_horaire.csv", index=False)

    # --- Vérité terrain (NE PAS utiliser dans l'ETL : sert à évaluer les détections)
    def horo(m):
        return sc.t0 + pd.to_timedelta(m, unit="min")
    ids = compteurs.id_compteur.to_numpy()
    zones.loc[zones.id_zone.isin(sc.zones_fragiles), ["id_zone", "code_zone", "quartier", "commune"]] \
        .to_csv(vt / "zones_fragiles.csv", index=False)
    sc.coupures.assign(debut=horo(sc.coupures.debut), fin=horo(sc.coupures.fin)) \
        .to_csv(vt / "coupures_reelles.csv", index=False)
    sc.anomalies.assign(id_compteur=ids[sc.anomalies.idx], debut=horo(sc.anomalies.debut),
                        fin=horo(sc.anomalies.fin)).drop(columns="idx") \
        .to_csv(vt / "anomalies_compteurs.csv", index=False)
    sc.silences.assign(id_compteur=ids[sc.silences.idx], debut=horo(sc.silences.debut),
                       fin=horo(sc.silences.fin)).drop(columns="idx") \
        .to_csv(vt / "silences_compteurs.csv", index=False)
    compteurs[["id_compteur", "segment", "_conso_jour"]].rename(columns={"_conso_jour": "conso_jour_theorique_kwh"}) \
        .to_csv(vt / "compteurs_profil_cache.csv", index=False)

    # --- Mesures et événements, mois par mois ----------------------------------
    fab = FabriqueMesures(cfg, rng, zones, compteurs, meteo, feries, sc)
    mois = pd.date_range(pd.Timestamp(cfg.date_debut), pd.Timestamp(cfg.date_fin), freq="MS")
    if len(mois) == 0 or mois[0] != pd.Timestamp(cfg.date_debut):
        mois = mois.insert(0, pd.Timestamp(cfg.date_debut))
    bilan, aberrants = [], []
    fin_periode = pd.Timestamp(cfg.date_fin) + pd.Timedelta(days=1)
    for k, debut_mois in enumerate(mois):
        fin_mois = mois[k + 1] if k + 1 < len(mois) else fin_periode
        m0 = int((debut_mois - sc.t0) / pd.Timedelta(minutes=1))
        m1 = int((fin_mois - sc.t0) / pd.Timedelta(minutes=1))
        t = time.time()
        mes, ev, ab = fab.mois(m0, m1)
        etiquette = debut_mois.strftime("%Y-%m")
        if a.format == "parquet":
            mes.to_parquet(brut / "mesures" / f"mesures_{etiquette}.parquet", index=False)
        else:
            mes.to_csv(brut / "mesures" / f"mesures_{etiquette}.csv.gz", index=False)
        ev.to_csv(brut / "evenements" / f"evenements_{etiquette}.csv", index=False)
        aberrants.append(ab)
        bilan.append({"mois": etiquette, "mesures": len(mes), "evenements": len(ev),
                      "kwh_total": round(float(mes.kwh.clip(lower=0, upper=1e4).sum()), 1)})
        print(f"  {etiquette} : {len(mes):>10,} mesures, {len(ev):>7,} événements ({time.time() - t:.1f} s)")
    pd.concat(aberrants, ignore_index=True).to_csv(vt / "valeurs_aberrantes.csv", index=False)

    manifeste = {
        "parametres": {"nb_compteurs": cfg.nb_compteurs, "date_debut": str(cfg.date_debut),
                       "date_fin": str(cfg.date_fin), "graine": cfg.graine, "format": a.format},
        "volumes": {"regions": len(regions), "zones": len(zones), "clients": len(clients),
                    "compteurs": len(compteurs), "coupures_reelles": len(sc.coupures),
                    "anomalies": len(sc.anomalies), "mesures": sum(b["mesures"] for b in bilan),
                    "evenements": sum(b["evenements"] for b in bilan)},
        "par_mois": bilan,
        "duree_s": round(time.time() - t_depart, 1),
    }
    (a.sortie / "manifeste.json").write_text(json.dumps(manifeste, indent=2, ensure_ascii=False))
    print(f"Terminé en {manifeste['duree_s']} s : {manifeste['volumes']['mesures']:,} mesures, "
          f"{manifeste['volumes']['evenements']:,} événements.")


if __name__ == "__main__":
    main()
