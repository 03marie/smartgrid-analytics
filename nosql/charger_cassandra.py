"""
Chargement de l'historique dans Cassandra (Partie A).

    python -m nosql.charger_cassandra --schema                 # crée seulement le keyspace et les tables
    python -m nosql.charger_cassandra --mois 2025-01           # référentiels + événements + un mois de mesures (test)
    python -m nosql.charger_cassandra --tout                   # tout l'historique (reprend où il s'était arrêté)
    python -m nosql.charger_cassandra --tout --forcer          # recharge même les mois déjà chargés

Toutes les écritures sont des upserts sur la clé primaire : relancer le script ne crée
jamais de doublons. Le journal smartgrid.journal_chargement permet de sauter les mois
déjà chargés.
"""
import argparse
import time
from collections import deque
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from .connexions import RACINE, session_cassandra
from .incidents import construire_incidents

SCHEMA = Path(__file__).parent / "cassandra" / "schema.cql"
CONCURRENCE = 32          # requêtes en vol ; à baisser (--concurrence 16) si les délais dépassés persistent
REPRISES_MAX = 6


# ----------------------------------------------------------------------------- outils
def executer_schema(session):
    texte = "\n".join(l for l in SCHEMA.read_text(encoding="utf-8").splitlines() if not l.strip().startswith("--"))
    for instr in [s.strip() for s in texte.split(";") if s.strip()]:
        session.execute(instr)
    session.set_keyspace("smartgrid")
    print("Schéma prêt : keyspace smartgrid et 8 tables.")


def en_ms(serie: pd.Series) -> list:
    """Horodatages -> millisecondes depuis 1970 (heure locale conservée telle quelle)."""
    return (pd.to_datetime(serie).astype("datetime64[ms]").astype("int64")).tolist()


def executer(session, requetes):
    """Exécute des écritures avec au plus CONCURRENCE requêtes en vol (fenêtre glissante).

    Un nœud Cassandra unique sur un PC modeste peut répondre trop lentement pendant ses
    compactions (WriteTimeout). Nos écritures étant idempotentes (upserts), on peut les
    rejouer sans risque : jusqu'à REPRISES_MAX fois, avec une attente croissante."""
    from cassandra import OperationTimedOut, ReadTimeout, Unavailable, WriteTimeout
    erreurs_transitoires = (WriteTimeout, OperationTimedOut, Unavailable, ReadTimeout)
    fenetre = deque()
    stats = {"ok": 0, "reprises": 0}

    def soumettre(st, params, essai):
        fenetre.append((session.execute_async(st, params), st, params, essai))

    def attendre_plus_ancienne():
        fut, st, params, essai = fenetre.popleft()
        try:
            fut.result()
            stats["ok"] += 1
        except erreurs_transitoires:
            if essai >= REPRISES_MAX:
                raise
            stats["reprises"] += 1
            time.sleep(min(2 ** essai, 30))          # laisse Cassandra souffler
            soumettre(st, params, essai + 1)

    for st, params in requetes:
        while len(fenetre) >= CONCURRENCE:
            attendre_plus_ancienne()
        soumettre(st, params, 0)
    while fenetre:
        attendre_plus_ancienne()
    if stats["reprises"]:
        print(f"    ({stats['reprises']} écriture(s) rejouée(s) après un délai dépassé)")
    return stats["ok"]


def ecrire(session, requete, lignes, libelle):
    """Écriture d'une liste de tuples avec une requête préparée."""
    t = time.time()
    prep = session.prepare(requete)
    executer(session, ((prep, l) for l in lignes))
    print(f"  {libelle} : {len(lignes):,} lignes ({time.time() - t:.1f} s)")


def journal(session, source, fichier, statut, nb, debut):
    session.execute("INSERT INTO journal_chargement (source, fichier, statut, nb_lignes, debut, fin) "
                    "VALUES (%s, %s, %s, %s, %s, %s)", (source, fichier, statut, nb, debut, datetime.now()))


def deja_charge(session, source, fichier) -> bool:
    r = session.execute("SELECT statut FROM journal_chargement WHERE source=%s AND fichier=%s",
                        (source, fichier)).one()
    return r is not None and r.statut == "TERMINE"


# ----------------------------------------------------------------------------- référentiels
def lire_referentiels(donnees: Path):
    ref = donnees / "raw" / "referentiels"
    zones = pd.read_csv(ref / "zones.csv").merge(pd.read_csv(ref / "regions.csv"), on="id_region")
    types = pd.read_csv(ref / "types_client.csv")
    clients = pd.read_csv(ref / "clients.csv").merge(types[["id_type_client", "code_segment"]], on="id_type_client")
    cpt = pd.read_csv(ref / "compteurs.csv", parse_dates=["date_pose"])
    cpt = cpt.merge(clients[["id_client", "code_segment"]], on="id_client").merge(
        zones[["id_zone", "code_zone", "quartier", "commune", "nom_region"]], on="id_zone")
    statuts = pd.read_csv(ref / "compteurs_statuts.csv", parse_dates=["date_effet"])
    dernier = statuts.sort_values("date_effet").groupby("id_compteur").statut.last()
    cpt["statut"] = cpt.id_compteur.map(dernier).fillna("ACTIF")
    return zones, cpt


def charger_compteurs(session, cpt):
    lignes = [(int(r.id_zone), r.id_compteur, r.code_zone, r.quartier, r.commune, r.nom_region, r.id_client,
               r.code_segment, r.modele, r.type_raccordement, int(r.puissance_souscrite_kva), r.code_tarif,
               r.date_pose.date(), r.statut) for r in cpt.itertuples()]
    ecrire(session, "INSERT INTO compteurs_par_zone (id_zone, id_compteur, code_zone, quartier, commune, nom_region, "
                    "id_client, segment, modele, type_raccordement, puissance_souscrite_kva, code_tarif, date_pose, "
                    "statut) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", lignes, "compteurs_par_zone (Q2)")


# ----------------------------------------------------------------------------- événements et incidents
def charger_evenements(session, donnees: Path, cpt):
    import uuid
    fichiers = sorted((donnees / "raw" / "evenements").glob("evenements_*.csv"))
    ev = pd.concat([pd.read_csv(f, parse_dates=["horodatage_production", "horodatage_reception"])
                    for f in fichiers], ignore_index=True)
    print(f"Événements : {len(ev):,} lus dans {len(fichiers)} fichiers")
    info = cpt.set_index("id_compteur")
    ev["mois"] = ev.horodatage_production.dt.strftime("%Y-%m")
    ev["uuid"] = [uuid.UUID(x) for x in ev.id_evenement]
    prod, recep = en_ms(ev.horodatage_production), en_ms(ev.horodatage_reception)

    # Toutes les lignes, doublons compris : même clé primaire -> même ligne (idempotence démontrée)
    ecrire(session, "INSERT INTO evenements_par_compteur (id_compteur, mois, horodatage_production, id_evenement, "
                    "type_evenement, horodatage_reception, valeur, unite, version_format) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
           [(c, m, p, u, t, r, float(v), un, str(vf)) for c, m, p, u, t, r, v, un, vf in
            zip(ev.id_compteur, ev.mois, prod, ev.uuid, ev.type_evenement, recep, ev.valeur, ev.unite, ev.version_format)],
           "evenements_par_compteur")

    cp = ev.type_evenement.eq("COUPURE").to_numpy()
    c = ev[cp]
    ecrire(session, "INSERT INTO coupures_par_region_jour (nom_region, jour, horodatage, id_evenement, id_compteur, "
                    "id_zone, quartier, horodatage_reception) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
           [(info.nom_region[k], d.date(), p, u, k, int(info.id_zone[k]), info.quartier[k], r) for k, d, p, u, r in
            zip(c.id_compteur, c.horodatage_production, np.array(prod)[cp].tolist(), c.uuid, np.array(recep)[cp].tolist())],
           "coupures_par_region_jour (Q3)")

    inc, bilan = construire_incidents(ev, dict(zip(cpt.id_compteur, cpt.id_zone)))
    print(f"  incidents construits : {bilan}")
    debut, fin = en_ms(inc.date_debut), inc.date_fin
    fin_ms = [None if pd.isna(f) else int(pd.Timestamp(f).value // 10**6) for f in fin]
    ecrire(session, "INSERT INTO incidents_par_zone (id_zone, mois, date_debut, id_incident, id_compteur, date_fin, "
                    "duree_min, statut, type_incident, niveau_gravite, source_detection, id_groupe, nb_compteurs_groupe, "
                    "id_evenement_coupure, id_evenement_retour) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
           [(int(r.id_zone), r.mois, d, r.id_incident, r.id_compteur, f,
             None if pd.isna(r.duree_min) else float(r.duree_min), r.statut, r.type_incident, r.niveau_gravite,
             r.source_detection, r.id_groupe, int(r.nb_compteurs_groupe), r.id_evenement_coupure, r.id_evenement_retour)
            for r, d, f in zip(inc.itertuples(), debut, fin_ms)],
           "incidents_par_zone")


# ----------------------------------------------------------------------------- mesures
def lire_mesures(f: Path) -> pd.DataFrame:
    m = pd.read_parquet(f) if f.suffix == ".parquet" else pd.read_csv(f, parse_dates=["horodatage"])
    m["id_compteur"] = m.id_compteur.astype(str)
    return m


def charger_mesures_mois(session, f: Path, cpt):
    """Q1 : lots UNLOGGED regroupés par partition (compteur, jour) -> une seule écriture
    par partition côté Cassandra. Q4 : agrégat journalier par client."""
    from cassandra.query import BatchStatement, BatchType

    t = time.time()
    m = lire_mesures(f).sort_values(["id_compteur", "horodatage"], kind="stable").reset_index(drop=True)
    m["jour"] = m.horodatage.dt.normalize()
    ids = m.id_compteur.to_numpy()
    jours = m.jour.to_numpy()
    horo = en_ms(m.horodatage)
    kwh, tension = m.kwh.astype(float).tolist(), m.tension.astype(float).tolist()
    # Bornes des partitions (changement de compteur ou de jour)
    rupture = np.flatnonzero((ids[1:] != ids[:-1]) | (jours[1:] != jours[:-1])) + 1
    bornes = np.concatenate([[0], rupture, [len(m)]]).tolist()
    prep = session.prepare("INSERT INTO mesures_par_compteur_jour (id_compteur, jour, horodatage, kwh, tension) "
                           "VALUES (?, ?, ?, ?, ?)")
    jour_date = {j: pd.Timestamp(j).date() for j in np.unique(jours)}

    def lots():
        for a, b in zip(bornes[:-1], bornes[1:]):
            lot = BatchStatement(batch_type=BatchType.UNLOGGED)
            c, d = ids[a], jour_date[jours[a]]
            for i in range(a, b):
                lot.add(prep, (c, d, horo[i], kwh[i], tension[i]))
            yield lot, None

    executer(session, lots())
    print(f"  {f.name} -> mesures_par_compteur_jour (Q1) : {len(m):,} lignes, "
          f"{len(bornes) - 1:,} partitions ({time.time() - t:.0f} s)")

    # Q4 : on écarte les valeurs impossibles (négatives ou au-delà de 150 % de la puissance souscrite)
    p = cpt.set_index("id_compteur")
    m["max_phys"] = m.id_compteur.map(p.puissance_souscrite_kva) * 0.5 * 1.5
    m["valide"] = m.kwh.between(0, m.max_phys)
    m = m.drop_duplicates(["id_compteur", "horodatage"])
    agg = (m.assign(kv=m.kwh.where(m.valide)).groupby(["id_compteur", "jour"])
           .agg(kwh_total=("kv", "sum"), nb_mesures=("kwh", "size"), nb_valides=("valide", "sum"),
                kwh_max=("kv", "max")).reset_index())
    agg["id_client"] = agg.id_compteur.map(p.id_client)
    ecrire(session, "INSERT INTO conso_journaliere_client (id_client, mois, jour, id_compteur, kwh_total, nb_mesures, "
                    "nb_valeurs_rejetees, kwh_max_demi_heure) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
           [(cl, j.strftime("%Y-%m"), j.date(), c, round(float(k), 3), int(n), int(n - v),
             None if pd.isna(x) else float(x))
            for cl, j, c, k, n, v, x in zip(agg.id_client, agg.jour, agg.id_compteur, agg.kwh_total,
                                            agg.nb_mesures, agg.nb_valides, agg.kwh_max)],
           "conso_journaliere_client (Q4)")
    return len(m)


# ----------------------------------------------------------------------------- programme principal
def main(argv=None):
    ap = argparse.ArgumentParser(description="Chargement de l'historique dans Cassandra")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--schema", action="store_true", help="créer seulement le keyspace et les tables")
    g.add_argument("--mois", nargs="+", help="mois de mesures à charger, ex. 2025-01 2025-02")
    g.add_argument("--tout", action="store_true", help="charger tous les mois disponibles")
    g.add_argument("--evenements", action="store_true",
                   help="recalculer seulement les événements et les incidents (référence batch)")
    ap.add_argument("--donnees", type=Path, default=RACINE / "data")
    ap.add_argument("--forcer", action="store_true", help="recharger même ce qui est déjà marqué TERMINE")
    ap.add_argument("--concurrence", type=int, default=CONCURRENCE, help="requêtes simultanées (défaut 32)")
    a = ap.parse_args(argv)
    globals()["CONCURRENCE"] = a.concurrence

    session = session_cassandra(keyspace=None)
    executer_schema(session)
    if a.schema:
        return
    t0 = time.time()
    _, cpt = lire_referentiels(a.donnees)

    if a.forcer or not deja_charge(session, "referentiels", "compteurs.csv"):
        d = datetime.now()
        charger_compteurs(session, cpt)
        journal(session, "referentiels", "compteurs.csv", "TERMINE", len(cpt), d)
    if a.evenements:
        d = datetime.now()
        charger_evenements(session, a.donnees, cpt)
        journal(session, "evenements", "tous", "TERMINE", 0, d)
        session.cluster.shutdown()
        return
    if a.forcer or not deja_charge(session, "evenements", "tous"):
        d = datetime.now()
        charger_evenements(session, a.donnees, cpt)
        journal(session, "evenements", "tous", "TERMINE", 0, d)
    else:
        print("Événements et incidents déjà chargés (--forcer pour recharger).")

    rep = a.donnees / "raw" / "mesures"
    fichiers = sorted(rep.glob("mesures_*"))
    if a.mois:
        fichiers = [f for f in fichiers if any(f.name.startswith(f"mesures_{m}") for m in a.mois)]
    if not fichiers:
        print(f"Aucun fichier de mesures trouvé dans {rep}. Avez-vous lancé « make donnees » ?")
        return
    for f in fichiers:
        if not a.forcer and deja_charge(session, "mesures", f.name):
            print(f"  {f.name} : déjà chargé, ignoré")
            continue
        d = datetime.now()
        journal(session, "mesures", f.name, "EN_COURS", 0, d)
        n = charger_mesures_mois(session, f, cpt)
        journal(session, "mesures", f.name, "TERMINE", n, d)
    print(f"Chargement terminé en {(time.time() - t0) / 60:.1f} min.")
    session.cluster.shutdown()


if __name__ == "__main__":
    main()
