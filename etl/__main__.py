"""
ETL SmartGrid Analytics : Cassandra + CSV -> staging -> entrepôt dw.

    python -m etl                      # incrémental : charge les mois pas encore chargés avec succès
    python -m etl --mois 2025-01       # un ou plusieurs mois précis (rechargés même s'ils l'étaient déjà)
    python -m etl --forcer             # recharge tous les mois
    python -m etl --rapport            # régénère seulement le rapport qualité
    python -m etl --source fichiers    # secours / test : lit les fichiers générés au lieu de Cassandra

Chaque mois est un lot tracé dans etl.etl_log. Le rechargement d'un mois vide puis
remplit sa partition : relancer l'ETL ne duplique jamais les faits.
"""
import argparse
import time
from datetime import datetime
from pathlib import Path

import pandas as pd

from nosql.connexions import RACINE
from . import extraction as ex
from .base import SQL, connexion_pg, copier, executer_fichier
from .qualite import controler_mois, generer_rapport
from .transformation import nettoyer_mesures


def ouvrir_lot(cx, traitement, periode=None, debut=None, fin=None):
    return cx.execute("INSERT INTO etl.etl_log (traitement, periode, borne_debut, borne_fin) VALUES (%s, %s, %s, %s) "
                      "RETURNING id_lot", (traitement, periode, debut, fin)).fetchone()[0]


def fermer_lot(cx, id_lot, statut, t0, source=None, charges=None, rejets=None, message=None):
    cx.execute("UPDATE etl.etl_log SET statut = %s, fin = now(), duree_s = %s, nb_lignes_source = %s, "
               "nb_lignes_chargees = %s, nb_rejets = %s, message = %s WHERE id_lot = %s",
               (statut, round(time.time() - t0, 1), source, charges, rejets, message, id_lot))


def main(argv=None):
    ap = argparse.ArgumentParser(description="ETL SmartGrid Analytics")
    ap.add_argument("--mois", nargs="+", help="mois à (re)charger, ex. 2025-01 2025-02")
    ap.add_argument("--forcer", action="store_true", help="recharger tous les mois disponibles")
    ap.add_argument("--rapport", action="store_true", help="régénérer seulement le rapport qualité")
    ap.add_argument("--source", choices=["cassandra", "fichiers"], default="cassandra")
    ap.add_argument("--donnees", type=Path, default=RACINE / "data")
    a = ap.parse_args(argv)

    cx = connexion_pg()
    if not cx.execute("SELECT to_regclass('dw.fait_consommation')").fetchone()[0]:
        raise SystemExit("L'entrepôt n'existe pas encore : lancez d'abord « make entrepot-creer ».")
    executer_fichier(cx, SQL / "etl" / "01_staging_etl.sql")
    executer_fichier(cx, SQL / "etl" / "02_procedures_etl.sql")
    if a.rapport:
        print(f"Rapport : {generer_rapport(cx).relative_to(RACINE)}")
        return

    t_global = time.time()
    cs = None
    if a.source == "cassandra":
        from nosql.connexions import session_cassandra
        cs = session_cassandra()

    # ---------------------------------------------------------------- 1. référentiels et dimensions
    t0 = time.time()
    lot = ouvrir_lot(cx, "REFERENTIELS")
    try:
        bilan = ex.charger_referentiels(cx, a.donnees)
        dims = cx.execute("SELECT * FROM etl.charger_dimensions()").fetchall()
        lus = sum(v[0] for v in bilan.values())
        rejets = sum(v[1] for v in bilan.values())
        fermer_lot(cx, lot, "SUCCES", t0, lus, lus - rejets, rejets)
        print(f"Référentiels : {lus:,} lignes lues dans {len(bilan)} CSV, {rejets} rejetées ({time.time() - t0:.1f} s)")
        print("  " + " | ".join(f"{d} {n}" for d, n in dims))
    except Exception as e:
        fermer_lot(cx, lot, "ECHEC", t0, message=str(e)[:500])
        raise

    # ---------------------------------------------------------------- 2. mois à charger (incrémental)
    dispo = ex.mois_disponibles_cassandra(cs) if cs else ex.mois_disponibles_fichiers(a.donnees)
    deja = {r[0] for r in cx.execute("SELECT periode FROM etl.dernier_succes WHERE traitement = 'MESURES'")}
    dernier = cx.execute("SELECT max(periode), max(fin) FROM etl.dernier_succes WHERE traitement = 'MESURES'").fetchone()
    if a.mois:
        a_charger = [m for m in a.mois if m in dispo]
    elif a.forcer:
        a_charger = dispo
    else:
        a_charger = [m for m in dispo if m not in deja]
    print(f"Mois disponibles dans la source : {len(dispo)} ; déjà chargés : {len(deja)} "
          f"(dernier succès : {dernier[0] or 'aucun'}) ; à charger : {len(a_charger)}")

    compteurs = ex.referentiels_compteurs(a.donnees)
    zones = sorted(compteurs.id_zone.unique())
    erreurs_qualite = 0
    for mois in a_charger:
        debut = pd.Timestamp(f"{mois}-01")
        fin = debut + pd.offsets.MonthBegin(1)
        t0 = time.time()
        lot = ouvrir_lot(cx, "MESURES", mois, debut.to_pydatetime(), fin.to_pydatetime())
        try:
            # Extraction
            if cs:
                brut, nb_part = ex.extraire_mesures_cassandra(cs, compteurs, debut, fin)
                inc = ex.extraire_incidents_cassandra(cs, zones, mois)
            else:
                brut, nb_part = ex.extraire_mesures_fichiers(a.donnees, mois)
                inc = ex.extraire_incidents_fichiers(a.donnees, compteurs, mois)
            t_ext = time.time() - t0
            # Transformation
            propre, st = nettoyer_mesures(brut, compteurs, debut, fin)
            propre.insert(0, "id_lot", lot)
            inc = ex.normaliser_incidents(inc)
            inc.insert(0, "id_lot", lot)
            t_tr = time.time() - t0 - t_ext
            # Chargement : staging puis entrepôt (dimensions déjà à jour)
            copier(cx, propre, "staging.mesures")
            copier(cx, inc, "staging.incidents")
            # Statistiques à jour AVANT les jointures : sinon le planificateur croit la table vide
            # et choisit des boucles imbriquées (chargement 10 fois plus lent)
            cx.execute("ANALYZE staging.mesures")
            cx.execute("ANALYZE staging.incidents")
            n_src, n_ins, n_orph = cx.execute("SELECT * FROM etl.charger_faits_mois(%s, %s)",
                                              (lot, debut.date())).fetchone()
            n_inc = cx.execute("SELECT etl.charger_incidents(%s)", (lot,)).fetchone()[0]
            t_ch = time.time() - t0 - t_ext - t_tr
            # Contrôles qualité
            partition = f"fait_consommation_{debut:%Y_%m}"
            n_err = controler_mois(cx, lot, partition, st, n_ins, n_orph, len(inc), n_inc)
            erreurs_qualite += n_err
            fermer_lot(cx, lot, "SUCCES" if n_err == 0 else "ECHEC", t0, st["lignes_source"], n_ins,
                       st["aberrantes_ecartees"] + n_orph,
                       None if n_err == 0 else f"{n_err} contrôle(s) qualité en erreur")
            print(f"  {mois} : {st['lignes_source']:,} lus"
                  + (f" ({nb_part:,} partitions)" if nb_part else "")
                  + f" -> {n_ins:,} chargés [{st['interpolees']} interpolés, {st['corrigees']} corrigés, "
                    f"{st['trous_non_combles']} trous longs] + {n_inc} incidents | "
                    f"extraction {t_ext:.0f} s, transformation {t_tr:.0f} s, chargement {t_ch:.0f} s"
                  + ("" if n_err == 0 else f" | {n_err} CONTRÔLE(S) EN ERREUR"))
        except Exception as e:
            fermer_lot(cx, lot, "ECHEC", t0, message=str(e)[:500])
            print(f"  {mois} : ÉCHEC ({e}). Relancez « python -m etl » pour reprendre.")
            raise

    # ---------------------------------------------------------------- 3. finalisation
    if a_charger:
        cx.execute("TRUNCATE staging.mesures")       # la zone de préparation est vidée après usage
        tous_charges = set(dispo) <= {r[0] for r in cx.execute(
            "SELECT periode FROM etl.dernier_succes WHERE traitement = 'MESURES'")}
        # Contraintes posées une seule fois, quand TOUT l'historique est chargé (une passe ensembliste)
        if tous_charges and not cx.execute("SELECT 1 FROM pg_constraint WHERE conname = 'fk_fc_date'").fetchone():
            t0 = time.time()
            print("Premier chargement : ajout des clés étrangères et de l'index secondaire (quelques minutes)...")
            executer_fichier(cx, SQL / "entrepot" / "05_apres_chargement.sql")
            print(f"  fait en {time.time() - t0:.0f} s")
        n = cx.execute("SELECT etl.estimer_durees_incidents()").fetchone()[0]
        print(f"Durées estimées pour {n} incident(s) sans retour de tension")
        if cx.execute("SELECT to_regprocedure('mart.rafraichir()')").fetchone()[0]:
            print(cx.execute("SELECT mart.rafraichir()").fetchone()[0])
    print(f"Rapport qualité : {generer_rapport(cx).relative_to(RACINE)}")
    print(f"ETL terminé en {(time.time() - t_global) / 60:.1f} min"
          + ("" if erreurs_qualite == 0 else f" ({erreurs_qualite} contrôle(s) en erreur : voir le rapport)"))
    if cs:
        cs.cluster.shutdown()


if __name__ == "__main__":
    main()
