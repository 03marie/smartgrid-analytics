"""
Génère la documentation du modèle à partir du catalogue PostgreSQL (commentaires du DDL) :
  - docs/modele/dictionnaire_donnees.md   (dictionnaire de données)
  - docs/modele/modele_entrepot.dbml      (à coller sur https://dbdiagram.io pour un schéma interactif)
  - docs/modele/modele_entrepot.png/.svg  (schéma, si Graphviz est installé : sudo apt install graphviz)

    python sql/documenter_entrepot.py
"""
import shutil
import subprocess
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
from nosql.connexions import lire_env  # noqa: E402

SORTIE = RACINE / "docs" / "modele"
ORDRE = ["fait_consommation", "fait_incidents", "dim_date", "dim_temps", "dim_compteur", "dim_client",
         "dim_type_client", "dim_zone", "dim_region", "dim_tarif", "dim_meteo"]
# Relations logiques des faits (les clés étrangères de fait_consommation ne sont posées qu'après chargement)
RELATIONS_LOGIQUES = [("fait_consommation", c, d, k) for c, d, k in [
    ("id_date", "dim_date", "id_date"), ("id_temps", "dim_temps", "id_temps"),
    ("id_compteur", "dim_compteur", "id_compteur"), ("id_client", "dim_client", "id_client"),
    ("id_zone", "dim_zone", "id_zone"), ("id_tarif", "dim_tarif", "id_tarif"), ("id_meteo", "dim_meteo", "id_meteo")]]


def connexion():
    import psycopg
    e = lire_env()
    return psycopg.connect(host=e.get("POSTGRES_HOST", "127.0.0.1"), port=int(e.get("POSTGRES_PORT", 5432)),
                           user=e.get("POSTGRES_USER", "smartgrid"), password=e.get("POSTGRES_PASSWORD", "smartgrid_dev"),
                           dbname=e.get("POSTGRES_DB", "smartgrid"))


def lire_catalogue(cx):
    tables = {}
    for nom, com in cx.execute("""
            SELECT c.relname, obj_description(c.oid) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'dw' AND c.relkind IN ('r', 'p') AND NOT c.relispartition"""):
        tables[nom] = {"commentaire": com or "", "colonnes": [], "pk": set()}
    for t, col, typ, nn, com in cx.execute("""
            SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull, col_description(c.oid, a.attnum)
            FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'dw' AND a.attnum > 0 AND NOT a.attisdropped AND c.relkind IN ('r', 'p')
              AND NOT c.relispartition ORDER BY c.relname, a.attnum"""):
        tables[t]["colonnes"].append((col, typ, nn, com or ""))
    for t, col in cx.execute("""
            SELECT c.relname, a.attname FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = ANY (k.conkey)
            WHERE n.nspname = 'dw' AND k.contype = 'p' AND NOT c.relispartition"""):
        tables[t]["pk"].add(col)
    fks = {(t, c, d, k) for t, c, d, k in cx.execute("""
            SELECT c.relname, a.attname, cf.relname, af.attname FROM pg_constraint k
            JOIN pg_class c ON c.oid = k.conrelid JOIN pg_class cf ON cf.oid = k.confrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = k.conkey[1]
            JOIN pg_attribute af ON af.attrelid = cf.oid AND af.attnum = k.confkey[1]
            WHERE n.nspname = 'dw' AND k.contype = 'f' AND NOT c.relispartition""")}
    fks |= set(RELATIONS_LOGIQUES)
    return tables, sorted(fks)


def ordonner(tables):
    return [t for t in ORDRE if t in tables] + sorted(t for t in tables if t not in ORDRE)


def dictionnaire(tables, fks):
    cible = {(t, c): f"{d}.{k}" for t, c, d, k in fks}
    l = ["# Dictionnaire de données : entrepôt SmartGrid Analytics (schéma `dw`)", "",
         "Généré automatiquement depuis les commentaires du DDL (`python sql/documenter_entrepot.py`).", "",
         "Légende : **PK** clé primaire, **FK** clé étrangère, ✔ = obligatoire (NOT NULL).", ""]
    for t in ordonner(tables):
        info = tables[t]
        l += [f"## `dw.{t}`", "", info["commentaire"], "",
              "| Colonne | Type | Clé | Oblig. | Description |", "|---|---|---|---|---|"]
        for col, typ, nn, com in info["colonnes"]:
            cle = " ".join(x for x in ["PK" if col in info["pk"] else "",
                                       f"FK → `{cible[(t, col)]}`" if (t, col) in cible else ""] if x)
            l.append(f"| `{col}` | {typ} | {cle} | {'✔' if nn else ''} | {com} |")
        l.append("")
    return "\n".join(l)


def dbml(tables, fks):
    l = ["// Modèle de l'entrepôt SmartGrid Analytics : coller ce texte sur https://dbdiagram.io", ""]
    for t in ordonner(tables):
        l.append(f"Table dw.{t} [note: '{tables[t]['commentaire'].replace(chr(39), ' ')}'] {{")
        for col, typ, nn, com in tables[t]["colonnes"]:
            attrs = [a for a in ["pk" if col in tables[t]["pk"] else "", "not null" if nn and col not in tables[t]["pk"] else ""] if a]
            typ_d = typ.replace(" without time zone", "").replace("character varying", "varchar").replace(" ", "_")
            l.append(f"  {col} {typ_d}" + (f" [{', '.join(attrs)}]" if attrs else ""))
        l += ["}", ""]
    for t, c, d, k in fks:
        l.append(f"Ref: dw.{t}.{c} > dw.{d}.{k}")
    return "\n".join(l)


def graphviz(tables, fks):
    couleur = lambda t: "#fde2c4" if t.startswith("fait") else ("#d6e8fb" if t in (
        "dim_type_client", "dim_region") else "#e3f2e1")
    l = ['digraph G {', 'graph [rankdir=LR, fontname="Helvetica", nodesep=0.3, ranksep=1.6, splines=spline, pad=0.3, '
         'label="Entrepôt SmartGrid Analytics : modèle en flocon (schéma dw)", labelloc=t, fontsize=20];',
         'node [shape=plain, fontname="Helvetica", fontsize=10]; edge [color="#555555", arrowhead=crow, arrowtail=tee, dir=both];']
    for t in ordonner(tables):
        lignes = "".join(
            f'<tr><td align="left" port="{c}">{"<b>" if c in tables[t]["pk"] else ""}{c}'
            f'{"</b>" if c in tables[t]["pk"] else ""}</td><td align="left"><font color="#666666">'
            f'{typ.replace(" without time zone", "").replace("character varying", "varchar")}</font></td></tr>'
            for c, typ, _, _ in tables[t]["colonnes"])
        l.append(f'"{t}" [label=<<table border="0" cellborder="1" cellspacing="0" cellpadding="3">'
                 f'<tr><td colspan="2" bgcolor="{couleur(t)}"><b>{t}</b></td></tr>{lignes}</table>>];')
    for t, c, d, k in fks:
        l.append(f'"{d}":"{k}":e -> "{t}":"{c}":w;')
    l.append("}")
    return "\n".join(l)


def main():
    SORTIE.mkdir(parents=True, exist_ok=True)
    with connexion() as cx:
        tables, fks = lire_catalogue(cx)
    (SORTIE / "dictionnaire_donnees.md").write_text(dictionnaire(tables, fks), encoding="utf-8")
    (SORTIE / "modele_entrepot.dbml").write_text(dbml(tables, fks), encoding="utf-8")
    dot = graphviz(tables, fks)
    (SORTIE / "modele_entrepot.dot").write_text(dot, encoding="utf-8")
    print(f"{len(tables)} tables documentées dans {SORTIE.relative_to(RACINE)}/")
    if shutil.which("dot"):
        for fmt in ("png", "svg"):
            subprocess.run(["dot", f"-T{fmt}", "-Gdpi=110", "-o", str(SORTIE / f"modele_entrepot.{fmt}"),
                            str(SORTIE / "modele_entrepot.dot")], check=True)
        print("Schéma : docs/modele/modele_entrepot.png et .svg")
    else:
        print("Graphviz absent : schéma non dessiné (sudo apt install graphviz), "
              "ou collez modele_entrepot.dbml sur https://dbdiagram.io")


if __name__ == "__main__":
    main()
