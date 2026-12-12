"""
EXTRACTION : référentiels CSV -> staging ; mesures et incidents <- Cassandra.

Les mesures sont lues dans Cassandra partition par partition (compteur, jour) : on
connaît toutes les clés à l'avance (liste des compteurs x jours du mois), ce qui est
exactement l'accès pour lequel la table Q1 a été modélisée. Aucune requête ne parcourt
le cluster entier (pas d'ALLOW FILTERING).

Mode de secours --source fichiers : lit les mêmes données dans les fichiers générés
(utile pour tester l'ETL sans Cassandra). Le mode normal est --source cassandra.
"""
from datetime import timedelta

import pandas as pd

from .base import copier

REFERENTIELS = {
    # fichier CSV -> (table de staging, colonnes de dates)
    "regions.csv": ("staging.regions", []),
    "zones.csv": ("staging.zones", []),
    "types_client.csv": ("staging.types_client", []),
    "clients.csv": ("staging.clients", ["date_souscription"]),
    "compteurs.csv": ("staging.compteurs", ["date_pose"]),
    "compteurs_statuts.csv": ("staging.compteurs_statuts", ["date_effet"]),
    "tarifs.csv": ("staging.tarifs", ["date_effet"]),
    "jours_feries.csv": ("staging.jours_feries", ["date"]),
    "meteo_horaire.csv": ("staging.meteo", []),
}


def charger_referentiels(cx, donnees):
    """Copie chaque CSV dans sa table de staging. Retourne {fichier: (lus, rejetés)}."""
    ref = donnees / "raw" / "referentiels"
    bilan = {}
    for fichier, (table, dates) in REFERENTIELS.items():
        df = pd.read_csv(ref / fichier)
        lus = len(df)
        cle = df.columns[0]
        df = df.dropna(subset=[cle]).drop_duplicates()        # lignes sans clé ou en double : rejetées
        for c in dates:
            df[c] = pd.to_datetime(df[c]).dt.date
        if fichier == "zones.csv":
            df = df.drop(columns=[c for c in df.columns if c.startswith("_")])
        copier(cx, df, table)
        bilan[fichier] = (lus, lus - len(df))
    return bilan


def referentiels_compteurs(donnees):
    ref = donnees / "raw" / "referentiels"
    cpt = pd.read_csv(ref / "compteurs.csv", parse_dates=["date_pose"])
    st = pd.read_csv(ref / "compteurs_statuts.csv", parse_dates=["date_effet"])
    resil = st[st.statut == "RESILIE"].groupby("id_compteur").date_effet.min()
    cpt["date_resiliation"] = cpt.id_compteur.map(resil)
    return cpt


# ----------------------------------------------------------------------------- Cassandra
def extraire_mesures_cassandra(cs, compteurs, debut, fin, concurrence=48):
    """Lit les partitions (compteur, jour) du mois. Retourne un DataFrame brut."""
    from nosql.reconstruire_redis import lire_par_paquets

    req = cs.prepare("SELECT id_compteur, horodatage, kwh, tension FROM mesures_par_compteur_jour "
                     "WHERE id_compteur = ? AND jour = ?")
    jours = pd.date_range(debut, fin - timedelta(days=1), freq="D")
    actifs = compteurs[(compteurs.date_pose < fin) &
                       (compteurs.date_resiliation.isna() | (compteurs.date_resiliation > debut))]
    # Toutes les partitions possibles du mois (une partition vide ne coûte presque rien)
    cles = [(c, j.date()) for c in actifs.id_compteur for j in jours]
    ids, horo, kwh, tension = [], [], [], []
    pas = 20_000                                     # par paquets : mémoire maîtrisée
    for i in range(0, len(cles), pas):
        for lignes in lire_par_paquets(cs, req, cles[i:i + pas], concurrence=concurrence):
            for c, h, k, t in lignes:
                ids.append(c)
                horo.append(h)
                kwh.append(k)
                tension.append(t)
    return pd.DataFrame({"id_compteur": ids, "horodatage": pd.to_datetime(horo), "kwh": kwh,
                         "tension": tension}), len(cles)


def extraire_incidents_cassandra(cs, zones, mois: str):
    lignes = []
    for z in zones:
        lignes += [r._asdict() for r in cs.execute(
            "SELECT id_incident, id_zone, id_compteur, date_debut, date_fin, duree_min, statut, type_incident, "
            "niveau_gravite, id_groupe, nb_compteurs_groupe FROM incidents_par_zone WHERE id_zone = %s AND mois = %s",
            (int(z), mois))]
    return pd.DataFrame(lignes)


def mois_disponibles_cassandra(cs):
    """Mois dont les mesures sont entièrement chargées dans Cassandra (journal de chargement)."""
    rows = cs.execute("SELECT fichier, statut FROM journal_chargement WHERE source = 'mesures'")
    return sorted(r[0][len("mesures_"):len("mesures_") + 7] for r in rows if r[1] == "TERMINE")


# ----------------------------------------------------------------------------- mode fichiers (secours / tests)
def extraire_mesures_fichiers(donnees, mois: str):
    f = donnees / "raw" / "mesures" / f"mesures_{mois}.parquet"
    m = pd.read_parquet(f)
    m["id_compteur"] = m.id_compteur.astype(str)
    return m, None


def extraire_incidents_fichiers(donnees, compteurs, mois: str):
    from nosql.incidents import construire_incidents
    ev = pd.concat([pd.read_csv(f, parse_dates=["horodatage_production"])
                    for f in sorted((donnees / "raw" / "evenements").glob("*.csv"))])
    inc, _ = construire_incidents(ev, dict(zip(compteurs.id_compteur, compteurs.id_zone)))
    inc = inc[inc.mois == mois]
    return inc


def mois_disponibles_fichiers(donnees):
    return sorted(f.stem[len("mesures_"):] for f in (donnees / "raw" / "mesures").glob("mesures_*.parquet"))


def normaliser_incidents(inc: pd.DataFrame) -> pd.DataFrame:
    cols = ["id_incident", "id_zone", "id_compteur", "date_debut", "date_fin", "duree_min", "statut", "type_incident",
            "niveau_gravite", "id_groupe", "nb_compteurs_groupe"]
    if inc.empty:
        return pd.DataFrame(columns=cols)
    inc = inc[cols].copy()
    inc["id_incident"] = inc.id_incident.astype(str)
    inc["id_groupe"] = inc.id_groupe.astype(str)
    inc["date_fin"] = pd.to_datetime(inc.date_fin)
    inc["nb_compteurs_groupe"] = inc.nb_compteurs_groupe.astype(int)
    inc["id_zone"] = inc.id_zone.astype(int)
    return inc
