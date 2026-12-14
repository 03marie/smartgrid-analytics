"""Exécute les requêtes Q1 à Q4 dans Cassandra et enregistre leurs résultats en images.

Remplace les captures d'écran manuelles demandées par le livrable A : le script lance
cqlsh dans le conteneur, récupère la sortie réelle et la dessine dans un style terminal.

    python -m nosql.captures_cassandra        (ou : make captures-cassandra)

Résultats dans docs/captures/ :
    cassandra_insertions_q1_q4.png / .txt   script d'insertion + Q1 à Q4 (compteur de démonstration)
    cassandra_donnees_reelles_N.png / .txt  Q1 à Q4 sur les vraies données (requetes_exemples.cql)
"""
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

RACINE = Path(__file__).resolve().parent.parent
SORTIE = RACINE / "docs" / "captures"
CONTENEUR = "sg-cassandra"
LIGNES_PAR_IMAGE = 70


def executer_cql(fichier: Path) -> str:
    """Envoie un fichier CQL à cqlsh dans le conteneur et renvoie la sortie texte."""
    with fichier.open("rb") as f:
        res = subprocess.run(["docker", "exec", "-i", CONTENEUR, "cqlsh"], stdin=f,
                             capture_output=True, timeout=300)
    texte = res.stdout.decode("utf-8", "replace")
    erreurs = res.stderr.decode("utf-8", "replace").strip()
    if res.returncode != 0 or (erreurs and "Warning" not in erreurs):
        print(f"cqlsh a signalé un problème pour {fichier.name} :\n{erreurs}", file=sys.stderr)
        if not texte.strip():
            sys.exit(1)
        texte += "\n" + erreurs
    return texte


def dessiner(lignes: list[str], titre: str, chemin: Path) -> None:
    """Dessine des lignes de texte dans un cadre façon terminal."""
    largeur = max([len(l) for l in lignes] + [len(titre), 60])
    fig = plt.figure(figsize=(max(8, largeur * 0.085), 0.9 + len(lignes) * 0.19), dpi=130)
    fig.patch.set_facecolor("#1E1E1E")
    fig.text(0.012, 1 - 0.25 / (0.9 + len(lignes) * 0.19), titre, color="#93C5FD",
             family="DejaVu Sans Mono", fontsize=9.5, weight="bold", va="top")
    y0 = 1 - 0.6 / (0.9 + len(lignes) * 0.19)
    pas = 0.19 / (0.9 + len(lignes) * 0.19)
    for i, ligne in enumerate(lignes):
        couleur = "#D4D4D4"
        if set(ligne.strip()) <= set("-+") and ligne.strip():
            couleur = "#6B7280"
        elif ligne.strip().startswith("(") and "rows" in ligne:
            couleur = "#86EFAC"
        fig.text(0.012, y0 - i * pas, ligne, color=couleur, family="DejaVu Sans Mono",
                 fontsize=8.5, va="top")
    fig.savefig(chemin, facecolor=fig.get_facecolor())
    plt.close(fig)


def produire(fichier_cql: Path, nom: str, titre: str) -> None:
    texte = executer_cql(fichier_cql)
    lignes = [l.rstrip() for l in texte.splitlines()]
    while lignes and not lignes[0].strip():
        lignes.pop(0)
    (SORTIE / f"{nom}.txt").write_text("\n".join(lignes) + "\n", encoding="utf-8")
    morceaux = [lignes[i:i + LIGNES_PAR_IMAGE] for i in range(0, len(lignes), LIGNES_PAR_IMAGE)] or [[]]
    for k, morceau in enumerate(morceaux, 1):
        suffixe = f"_{k}" if len(morceaux) > 1 else ""
        chemin = SORTIE / f"{nom}{suffixe}.png"
        dessiner(morceau, f"{titre}{f'  ({k}/{len(morceaux)})' if len(morceaux) > 1 else ''}", chemin)
        print(f"  image : {chemin.relative_to(RACINE)}")


def main() -> None:
    SORTIE.mkdir(parents=True, exist_ok=True)
    horodatage = datetime.now().strftime("%d/%m/%Y %H:%M")
    print("Script d'insertion CQL puis requêtes Q1 à Q4 (compteur de démonstration)…")
    produire(RACINE / "nosql" / "cassandra" / "insertions_exemples.cql", "cassandra_insertions_q1_q4",
             f"cqlsh < insertions_exemples.cql   ·   Q1 à Q4   ·   exécuté le {horodatage}")
    reelles = RACINE / "nosql" / "cassandra" / "requetes_exemples.cql"
    if not reelles.exists():
        subprocess.run([sys.executable, "-m", "nosql.preparer_requetes"], cwd=RACINE, check=False)
    if reelles.exists():
        print("Requêtes Q1 à Q4 sur les vraies données…")
        produire(reelles, "cassandra_donnees_reelles",
                 f"cqlsh < requetes_exemples.cql   ·   Q1 à Q4 sur les données du projet   ·   {horodatage}")
    print(f"Terminé : images et textes dans {SORTIE.relative_to(RACINE)}/")


if __name__ == "__main__":
    main()
