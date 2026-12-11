"""
Contrôle visuel des données générées : quatre graphiques + quelques chiffres clés.

    python -m generateur.apercu --donnees data --sortie docs/apercu_donnees
"""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

COULEURS = {"MENAGE": "#2a6fdb", "COMMERCE": "#e07b22", "ADMINISTRATION": "#2e9e5b", "INDUSTRIE": "#8a4fbf"}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--donnees", type=Path, default=Path("data"))
    ap.add_argument("--sortie", type=Path, default=Path("docs/apercu_donnees"))
    a = ap.parse_args(argv)
    a.sortie.mkdir(parents=True, exist_ok=True)
    ref, vt = a.donnees / "raw" / "referentiels", a.donnees / "verite_terrain"

    cpt = (pd.read_csv(ref / "compteurs.csv")
           .merge(pd.read_csv(ref / "clients.csv")[["id_client", "id_type_client"]], on="id_client")
           .merge(pd.read_csv(ref / "types_client.csv")[["id_type_client", "code_segment"]], on="id_type_client"))
    zones = pd.read_csv(ref / "zones.csv")
    cpt = cpt.merge(zones[["id_zone", "commune"]], on="id_zone")
    an = pd.read_csv(vt / "anomalies_compteurs.csv", parse_dates=["debut"])
    fraude = an[an.type_anomalie == "FRAUDE"].iloc[0]

    # Lecture mois par mois avec agrégation immédiate (mémoire maîtrisée)
    fichiers = sorted((a.donnees / "raw" / "mesures").glob("mesures_*"))
    lire = pd.read_parquet if fichiers[0].suffix == ".parquet" else pd.read_csv
    seg = cpt.set_index("id_compteur").code_segment
    com = cpt.set_index("id_compteur").commune
    prof_l, jour_l, fraude_l, n_mes, total = [], [], [], 0, 0.0
    for f in fichiers:
        m = lire(f)
        m["horodatage"] = pd.to_datetime(m.horodatage)
        m["id_compteur"] = m.id_compteur.astype(str)
        m = m.drop_duplicates(["id_compteur", "horodatage"])
        m = m[m.kwh.between(0, 5000) & (m.tension < 400)]      # écarte les aberrations injectées
        m["seg"] = m.id_compteur.map(seg)
        m["com"] = m.id_compteur.map(com)
        m["jour"] = m.horodatage.dt.date
        n_mes += len(m); total += m.kwh.sum()
        o = m[m.horodatage.dt.dayofweek < 5]
        prof_l.append(o.groupby(["seg", o.horodatage.dt.hour * 2 + o.horodatage.dt.minute // 30]).kwh.agg(["sum", "count"]))
        jour_l.append(m[m.com == "Cotonou"].groupby("jour").kwh.sum())
        fraude_l.append(m[m.id_compteur == fraude.id_compteur].groupby("jour").kwh.sum())

    # 1. Profil moyen par segment (jours ouvrés)
    p = pd.concat(prof_l).groupby(level=[0, 1]).sum()
    prof = p["sum"] / p["count"]
    fig, ax = plt.subplots(figsize=(9, 4.5))
    for sg, sr in prof.groupby(level=0):
        sr = sr.droplevel(0)
        ax.plot(sr.index / 2, sr / sr.mean(), label=sg.capitalize(), color=COULEURS[sg], lw=2)
    ax.set(title="Profil de charge moyen d'un jour ouvré (indice, moyenne = 1)", xlabel="Heure", ylabel="Indice")
    ax.set_xticks(range(0, 25, 2)); ax.grid(alpha=.3); ax.legend()
    fig.tight_layout(); fig.savefig(a.sortie / "1_profils_segments.png", dpi=110); plt.close(fig)

    # 2. Consommation journalière vs température (Cotonou)
    met = pd.read_csv(ref / "meteo_horaire.csv", parse_dates=["horodatage"])
    met = met[met.ville == "Cotonou"]
    tj = met.groupby(met.horodatage.dt.date).temperature_c.max()
    cj = pd.concat(jour_l).groupby(level=0).sum() / 1000
    fig, ax = plt.subplots(figsize=(10, 4.5))
    ax.plot(pd.to_datetime(cj.index), cj.values, color="#2a6fdb", lw=1.2)
    ax.set_ylabel("Consommation (MWh / jour)", color="#2a6fdb")
    ax2 = ax.twinx()
    ax2.plot(pd.to_datetime(tj.index), tj.values, color="#d64545", lw=1, alpha=.7)
    ax2.set_ylabel("Température max (°C)", color="#d64545")
    ax.set_title("Cotonou : consommation journalière (bleu) et température maximale (rouge)")
    ax.grid(alpha=.3)
    fig.tight_layout(); fig.savefig(a.sortie / "2_conso_vs_temperature.png", dpi=110); plt.close(fig)

    # 3. Coupures par zone (zones fragiles en rouge)
    ev = pd.concat([pd.read_csv(f) for f in sorted((a.donnees / "raw" / "evenements").glob("*.csv"))])
    ev = ev.drop_duplicates("id_evenement")
    cp = ev[ev.type_evenement == "COUPURE"].merge(cpt[["id_compteur", "id_zone"]], on="id_compteur")
    par_zone = (cp.groupby("id_zone").size() / cpt.groupby("id_zone").size()).fillna(0)
    par_zone = par_zone.rename("coupures_par_compteur").reset_index().merge(zones, on="id_zone")
    fragiles = set(pd.read_csv(vt / "zones_fragiles.csv").id_zone)
    par_zone = par_zone.sort_values("coupures_par_compteur", ascending=True)
    fig, ax = plt.subplots(figsize=(8, 9))
    ax.barh(par_zone.quartier + " (" + par_zone.commune + ")", par_zone.coupures_par_compteur,
            color=["#d64545" if z in fragiles else "#9aa5b1" for z in par_zone.id_zone])
    ax.set(title="Coupures reçues par compteur sur la période\n(rouge = zones fragiles de la vérité terrain)",
           xlabel="Coupures / compteur")
    ax.grid(axis="x", alpha=.3)
    fig.tight_layout(); fig.savefig(a.sortie / "3_coupures_par_zone.png", dpi=110); plt.close(fig)

    # 4. Exemple de compteur frauduleux
    f = fraude
    s = pd.concat(fraude_l).groupby(level=0).sum()
    fig, ax = plt.subplots(figsize=(10, 4))
    ax.plot(pd.to_datetime(s.index), s.values, color="#2a6fdb")
    ax.axvline(f.debut, color="#d64545", ls="--", label=f"Début de la fraude (consommation x {f.facteur})")
    ax.set(title=f"Compteur {f.id_compteur} : consommation journalière (kWh)", ylabel="kWh / jour")
    ax.legend(); ax.grid(alpha=.3)
    fig.tight_layout(); fig.savefig(a.sortie / "4_exemple_fraude.png", dpi=110); plt.close(fig)

    # Chiffres clés
    n_clients = cpt.id_client.nunique()
    print(f"Mesures valides : {n_mes:,}  |  Consommation totale : {total / 1000:,.0f} MWh")
    print(f"Coupures (événements COUPURE) : {len(cp):,}  ->  SAIFI approx. : {len(cp) / len(cpt):.1f} coupures/compteur")
    print(f"Clients : {n_clients:,}  |  Compteurs : {len(cpt):,}")
    print(f"Graphiques écrits dans {a.sortie}/")


if __name__ == "__main__":
    main()
