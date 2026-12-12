"""
Prépare le fichier des requêtes Q1 à Q4 avec des valeurs INTÉRESSANTES tirées de vos
données (un jour avec une coupure, la région la plus touchée, un client à plusieurs
compteurs...), pour des captures d'écran parlantes dans le rapport.

    python -m nosql.preparer_requetes
    docker exec -i sg-cassandra cqlsh < nosql/cassandra/requetes_exemples.cql
"""
import argparse
from pathlib import Path

import pandas as pd

from .connexions import RACINE
from .incidents import construire_incidents

GABARIT = """-- =============================================================================
-- Requêtes Q1 à Q4 (Partie A) : valeurs choisies automatiquement dans vos données
-- Exécution : docker exec -i sg-cassandra cqlsh < nosql/cassandra/requetes_exemples.cql
-- ou, en interactif : docker exec -it sg-cassandra cqlsh  puis copier-coller.
-- =============================================================================
USE smartgrid;
PAGING OFF;

-- Q1 : courbe de charge de {q1_cpt} le {q1_jour} ({q1_quartier})
--      Ce jour-là, une coupure commence à {q1_heure} : la tension tombe à 0 V
--      pendant la pointe du soir (la demi-heure du début n'est coupée qu'en partie).
--      Une seule partition lue : (id_compteur, jour).
SELECT horodatage, kwh, tension
FROM mesures_par_compteur_jour
WHERE id_compteur = '{q1_cpt}' AND jour = '{q1_jour}';

-- Q2 : compteurs de la zone {q2_zone} ({q2_quartier}, {q2_commune})
--      Les colonnes STATIC (quartier, commune, région) sont stockées une fois par partition.
SELECT id_compteur, quartier, segment, puissance_souscrite_kva, statut
FROM compteurs_par_zone
WHERE id_zone = {q2_zone};

SELECT COUNT(*) AS nb_compteurs FROM compteurs_par_zone WHERE id_zone = {q2_zone};

-- Q3 : coupures en région {q3_region} le {q3_jour} (jour le plus touché de la période)
SELECT horodatage, id_compteur, quartier
FROM coupures_par_region_jour
WHERE nom_region = '{q3_region}' AND jour = '{q3_jour}';

SELECT COUNT(*) AS nb_coupures FROM coupures_par_region_jour
WHERE nom_region = '{q3_region}' AND jour = '{q3_jour}';

-- Q4 : consommation journalière du client {q4_client} ({q4_nom}, {q4_nb} compteurs) en {q4_mois}
SELECT jour, id_compteur, kwh_total, nb_mesures, nb_valeurs_rejetees
FROM conso_journaliere_client
WHERE id_client = '{q4_client}' AND mois = '{q4_mois}';

-- Total du mois pour ce client : agrégat calculé DANS une seule partition (autorisé)
SELECT SUM(kwh_total) AS kwh_mois FROM conso_journaliere_client
WHERE id_client = '{q4_client}' AND mois = '{q4_mois}';

-- -----------------------------------------------------------------------------
-- Bonus pour le rapport
-- -----------------------------------------------------------------------------
-- Historique des derniers événements d'un compteur (tri décroissant)
SELECT horodatage_production, type_evenement, valeur
FROM evenements_par_compteur
WHERE id_compteur = '{q1_cpt}' AND mois = '{q1_mois}' LIMIT 10;

-- Incidents de la zone {q1_zone} en {q1_mois} (coupure + retour = un incident)
SELECT date_debut, id_compteur, duree_min, statut, type_incident, niveau_gravite, nb_compteurs_groupe
FROM incidents_par_zone
WHERE id_zone = {q1_zone} AND mois = '{q1_mois}' LIMIT 15;

-- CONTRE-EXEMPLE (à montrer dans le rapport) : Cassandra REFUSE cette requête
-- (erreur « ALLOW FILTERING ») car la clé de partition est incomplète : il manque le jour.
-- Il faudrait parcourir toutes les partitions du cluster, ce que le modèle évite justement.
-- L'erreur affichée à la fin de l'exécution est donc ATTENDUE.
SELECT * FROM mesures_par_compteur_jour WHERE id_compteur = '{q1_cpt}';
"""


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--donnees", type=Path, default=RACINE / "data")
    a = ap.parse_args(argv)
    ref = a.donnees / "raw" / "referentiels"
    zones = pd.read_csv(ref / "zones.csv").merge(pd.read_csv(ref / "regions.csv"), on="id_region")
    cpt = pd.read_csv(ref / "compteurs.csv").merge(zones, on="id_zone")
    clients = pd.read_csv(ref / "clients.csv")
    ev = pd.concat([pd.read_csv(f, parse_dates=["horodatage_production"])
                    for f in sorted((a.donnees / "raw" / "evenements").glob("*.csv"))])
    ev = ev.drop_duplicates("id_evenement")
    coup = ev[ev.type_evenement == "COUPURE"].merge(cpt[["id_compteur", "id_zone", "quartier", "nom_region"]],
                                                    on="id_compteur")
    coup = coup[coup.horodatage_production.dt.year == coup.horodatage_production.dt.year.max()]

    # Q1 : un ménage de Cotonou coupé 2 à 3 h pendant la pointe du soir (tension à 0 visible)
    inc, _ = construire_incidents(ev, dict(zip(cpt.id_compteur, cpt.id_zone)))
    seg = pd.read_csv(ref / "clients.csv").merge(pd.read_csv(ref / "types_client.csv"), on="id_type_client")
    menages = set(cpt[cpt.id_client.isin(seg[seg.code_segment == "MENAGE"].id_client)].id_compteur)
    i1 = inc[(inc.statut == "CLOS") & inc.duree_min.between(120, 200) & inc.date_debut.dt.hour.between(17, 18)
             & (inc.date_debut.dt.year == 2025) & inc.id_compteur.isin(menages)
             & inc.id_zone.isin(zones[zones.nom_region == "Littoral"].id_zone)].iloc[0]
    c1 = pd.Series({"id_compteur": i1.id_compteur, "horodatage_production": i1.date_debut,
                    "quartier": zones.set_index("id_zone").quartier[i1.id_zone], "id_zone": i1.id_zone})
    # Q2 : la zone qui compte le plus de compteurs
    z2 = cpt.groupby("id_zone").size().idxmax()
    zr = zones.set_index("id_zone").loc[z2]
    # Q3 : le couple (région, jour) le plus touché
    coup["jour"] = coup.horodatage_production.dt.date
    r3, j3 = coup.groupby(["nom_region", "jour"]).size().idxmax()
    # Q4 : un client avec plusieurs compteurs
    multi = cpt.groupby("id_client").size()
    cl = multi[multi >= 2].index[0]

    valeurs = dict(
        q1_cpt=c1.id_compteur, q1_jour=c1.horodatage_production.date(), q1_heure=c1.horodatage_production.strftime("%H:%M"),
        q1_quartier=c1.quartier, q1_mois=c1.horodatage_production.strftime("%Y-%m"), q1_zone=int(c1.id_zone),
        q2_zone=int(z2), q2_quartier=zr.quartier, q2_commune=zr.commune,
        q3_region=r3, q3_jour=j3,
        q4_client=cl, q4_nom=clients.set_index("id_client").nom_client[cl], q4_nb=int(multi[cl]), q4_mois="2025-03",
    )
    # Instant conseillé pour la démonstration Redis : le plus d'incidents en cours (2nd semestre 2025)
    inc = inc.dropna(subset=["date_fin"])
    grille = pd.date_range("2025-07-01", "2025-12-31 23:30", freq="30min")
    deb = inc.date_debut.sort_values().to_numpy()
    fin = inc.date_fin.sort_values().to_numpy()
    actifs = deb.searchsorted(grille.to_numpy(), side="right") - fin.searchsorted(grille.to_numpy(), side="right")
    instant_redis = grille[actifs.argmax()]

    sortie = Path(__file__).parent / "cassandra" / "requetes_exemples.cql"
    sortie.write_text(GABARIT.format(**valeurs), encoding="utf-8")
    print(f"Fichier écrit : {sortie.relative_to(RACINE)}")
    for k, v in valeurs.items():
        print(f"  {k:12} = {v}")
    print(f"\nInstant conseillé pour la démonstration Redis ({actifs.max()} compteurs coupés en même temps) :")
    print(f'  python -m nosql.reconstruire_redis --instant "{instant_redis:%Y-%m-%d %H:%M}"')


if __name__ == "__main__":
    main()
