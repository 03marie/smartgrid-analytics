"""
CONTRÔLE QUALITÉ : contrôles calculés à chaque lot (table etl.controle_qualite) et
rapport qualité généré automatiquement (docs/qualite/rapport_qualite.md + graphique).
"""
from datetime import datetime

from nosql.connexions import RACINE

SORTIE = RACINE / "docs" / "qualite"


def enregistrer(cx, id_lot, controle, source, cible, statut, commentaire=""):
    ecart = None if source is None or cible is None else round(float(cible) - float(source), 3)
    cx.execute("""INSERT INTO etl.controle_qualite (id_lot, controle, valeur_source, valeur_cible, ecart, statut, commentaire)
                  VALUES (%s, %s, %s, %s, %s, %s, %s)
                  ON CONFLICT (id_lot, controle) DO UPDATE SET valeur_source = EXCLUDED.valeur_source,
                  valeur_cible = EXCLUDED.valeur_cible, ecart = EXCLUDED.ecart, statut = EXCLUDED.statut,
                  commentaire = EXCLUDED.commentaire""",
               (id_lot, controle, source, cible, ecart, statut, commentaire))


def controler_mois(cx, id_lot, partition, st, nb_inseres, nb_orphelins, inc_source, inc_inseres):
    """Contrôles d'un lot mensuel. Retourne le nombre de contrôles en ERREUR."""
    kwh_cible, n_mesures, montant = cx.execute(
        f"SELECT coalesce(sum(kwh) FILTER (WHERE qualite = 'MESURE'), 0), "
        f"count(*) FILTER (WHERE qualite = 'MESURE'), coalesce(sum(montant_estime), 0) FROM dw.{partition}").fetchone()
    taux_manq = st["manquantes"] / max(st["attendues"], 1)
    taux_ab = st["aberrantes"] / max(st["lignes_source"], 1)
    ctl = [
        ("1_volume_source_vers_cible", st["lignes_preparees"], nb_inseres,
         "OK" if nb_orphelins == 0 else "ERREUR",
         "lignes préparées par la transformation / lignes chargées dans la partition"
         + (f" ; {nb_orphelins} sans correspondance dans les dimensions" if nb_orphelins else "")),
        ("2_mesures_valides_chargees", st["mesures_valides"], n_mesures,
         "OK" if st["mesures_valides"] == n_mesures else "ERREUR", "mesures reçues valides / lignes qualite = MESURE"),
        ("3_somme_kwh_mesures", st["kwh_source_valide"], float(kwh_cible),
         "OK" if abs(float(kwh_cible) - st["kwh_source_valide"]) < 0.01 else "ERREUR",
         "somme de contrôle des kWh mesurés (source valide / entrepôt)"),
        ("4_taux_valeurs_manquantes_pct", None, round(100 * taux_manq, 3),
         "OK" if taux_manq < 0.01 else ("ATTENTION" if taux_manq < 0.05 else "ERREUR"),
         f"{st['manquantes']} demi-heures manquantes sur {st['attendues']} attendues ; "
         f"{st['interpolees']} interpolées, {st['trous_non_combles']} laissées vides (trous longs)"),
        ("5_taux_valeurs_aberrantes_pct", None, round(100 * taux_ab, 4),
         "OK" if taux_ab < 0.001 else "ATTENTION",
         f"{st['aberrantes']} aberrantes : {st['corrigees']} corrigées par interpolation, "
         f"{st['aberrantes_ecartees']} écartées"),
        ("6_doublons_source", None, st["doublons"], "OK",
         "mesures en double dans la source (une seule conservée)"),
        ("7_compteurs_inconnus", None, st["compteurs_inconnus"], "OK" if st["compteurs_inconnus"] == 0 else "ATTENTION",
         "mesures de compteurs absents du référentiel"),
        ("8_incidents", inc_source, inc_inseres, "OK" if inc_source == inc_inseres else "ATTENTION",
         "incidents du mois lus dans Cassandra / chargés dans fait_incidents"),
        ("9_montant_estime_fcfa", None, float(montant), "OK" if float(montant) > 0 else "ERREUR",
         "chiffre d'affaires estimé du mois"),
    ]
    for c in ctl:
        enregistrer(cx, id_lot, *c)
    return sum(1 for c in ctl if c[3] == "ERREUR")


def nb(x, dec=0):
    """Nombre au format français : espace pour les milliers, virgule décimale."""
    return f"{x:,.{dec}f}".replace(",", "\u202f").replace(".", ",")


def generer_rapport(cx):
    """Rapport qualité Markdown + graphique, à partir des tables etl.*."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import pandas as pd

    SORTIE.mkdir(parents=True, exist_ok=True)
    lots = pd.DataFrame(cx.execute("""
        SELECT DISTINCT ON (periode) id_lot, periode, statut, debut, duree_s, nb_lignes_source, nb_lignes_chargees, nb_rejets
        FROM etl.etl_log WHERE traitement = 'MESURES' ORDER BY periode, id_lot DESC""").fetchall(),
                        columns=["id_lot", "periode", "statut", "debut", "duree_s", "source", "charges", "rejets"])
    ctl = pd.DataFrame(cx.execute("""SELECT id_lot, controle, valeur_source, valeur_cible, statut, commentaire
                                     FROM etl.controle_qualite""").fetchall(),
                       columns=["id_lot", "controle", "source", "cible", "statut", "commentaire"])
    ctl = ctl[ctl.id_lot.isin(lots.id_lot)].merge(lots[["id_lot", "periode"]], on="id_lot")
    piv = ctl.pivot(index="periode", columns="controle", values="cible").astype(float)
    etat = ctl.pivot(index="periode", columns="controle", values="statut")
    tot = cx.execute("""SELECT (SELECT count(*) FROM dw.fait_consommation), (SELECT sum(kwh) FROM dw.fait_consommation),
                               (SELECT count(*) FROM dw.fait_incidents),
                               (SELECT count(*) FROM dw.fait_incidents WHERE duree_estimee)""").fetchone()
    q = dict(cx.execute("SELECT qualite, count(*) FROM dw.fait_consommation GROUP BY qualite").fetchall())

    l = ["# Rapport qualité de l'ETL", "", f"*Généré automatiquement le {datetime.now():%d/%m/%Y à %H:%M} "
         "(`python -m etl --rapport`).*", "",
         "## Synthèse", "",
         f"- Lots mensuels chargés : **{(lots.statut == 'SUCCES').sum()} / {len(lots)}** en succès.",
         f"- Faits de consommation : **{nb(tot[0])}** lignes, soit **{nb(float(tot[1] or 0) / 1000, 1)} MWh**.",
         f"- Qualité des lignes : {nb(q.get('MESURE', 0))} mesurées, {nb(q.get('INTERPOLE', 0))} interpolées, "
         f"{nb(q.get('CORRIGE', 0))} corrigées.",
         f"- Incidents : **{nb(tot[2])}**, dont {nb(tot[3])} avec une durée estimée (retour de tension non reçu).",
         f"- Contrôles en erreur : **{(ctl.statut == 'ERREUR').sum()}** ; en attention : {(ctl.statut == 'ATTENTION').sum()}.",
         "", "## Détail par mois", "",
         "| Mois | Statut | Durée (s) | Lignes source | Lignes chargées | Manquantes (%) | Aberrantes (%) | Doublons | Somme kWh | Contrôles |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for _, r in lots.iterrows():
        p = r.periode
        g = lambda c: piv.at[p, c] if p in piv.index and c in piv.columns else float("nan")
        e = etat.loc[p] if p in etat.index else pd.Series(dtype=str)
        resume = "✅" if (e == "OK").all() else ("⚠️" if not (e == "ERREUR").any() else "❌")
        l.append(f"| {p} | {r.statut} | {nb(float(r.duree_s or 0), 1)} | {nb(r.source or 0)} | {nb(r.charges or 0)} | "
                 f"{nb(g('4_taux_valeurs_manquantes_pct'), 2)} | {nb(g('5_taux_valeurs_aberrantes_pct'), 3)} | "
                 f"{nb(g('6_doublons_source'))} | {'OK' if e.get('3_somme_kwh_mesures') == 'OK' else 'ÉCART'} | {resume} |")
    l += ["", "## Contrôles effectués à chaque lot", "",
          "| Contrôle | Ce qui est vérifié | Seuils |", "|---|---|---|",
          "| Volume source → cible | toute ligne préparée est chargée (aucune sans correspondance dans les dimensions) | ERREUR si une ligne manque |",
          "| Mesures valides chargées | chaque mesure valide reçue se retrouve dans l'entrepôt avec qualite = MESURE | ERREUR si écart |",
          "| Somme de contrôle kWh | somme des kWh valides de la source = somme des kWh mesurés de la partition | ERREUR si écart ≥ 0,01 kWh |",
          "| Taux de valeurs manquantes | demi-heures attendues (compteur en service) sans mesure | OK < 1 %, ATTENTION < 5 % |",
          "| Taux de valeurs aberrantes | kWh négatifs ou impossibles, tension hors plage | OK < 0,1 % |",
          "| Doublons | mesures reçues deux fois | information |",
          "| Compteurs inconnus | mesures d'un compteur absent du référentiel | ATTENTION si > 0 |",
          "| Incidents | incidents lus dans Cassandra = incidents chargés | ATTENTION si écart |",
          "| Montant estimé | chiffre d'affaires du mois non nul | ERREUR si nul |",
          "", "![Qualité par mois](qualite_par_mois.png)", ""]
    (SORTIE / "rapport_qualite.md").write_text("\n".join(l), encoding="utf-8")

    if len(piv):
        fig, ax = plt.subplots(figsize=(10, 4))
        x = range(len(piv))
        ax.bar([i - 0.2 for i in x], piv.get("4_taux_valeurs_manquantes_pct", 0), width=0.4, label="Manquantes (%)", color="#e07b22")
        ax.bar([i + 0.2 for i in x], piv.get("5_taux_valeurs_aberrantes_pct", 0) * 10, width=0.4,
               label="Aberrantes (‰)", color="#8a4fbf")
        ax.axhline(1, color="#d64545", ls="--", lw=1, label="Seuil d'attention (1 %)")
        ax.set_xticks(list(x), piv.index, rotation=45, ha="right")
        ax.set_title("Qualité des mesures par mois")
        ax.legend()
        ax.grid(axis="y", alpha=.3)
        fig.tight_layout()
        fig.savefig(SORTIE / "qualite_par_mois.png", dpi=110)
        plt.close(fig)
    return SORTIE / "rapport_qualite.md"
