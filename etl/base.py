"""Accès à PostgreSQL : connexion, exécution des scripts SQL, chargement rapide par COPY."""
import io
from pathlib import Path

import pandas as pd

from nosql.connexions import RACINE, lire_env

SQL = RACINE / "sql"


def connexion_pg():
    import psycopg
    e = lire_env()
    return psycopg.connect(host=e.get("POSTGRES_HOST", "127.0.0.1"), port=int(e.get("POSTGRES_PORT", 5432)),
                           user=e.get("POSTGRES_USER", "smartgrid"), password=e.get("POSTGRES_PASSWORD", "smartgrid_dev"),
                           dbname=e.get("POSTGRES_DB", "smartgrid"), autocommit=True)


def executer_fichier(cx, chemin: Path):
    cx.execute(chemin.read_text(encoding="utf-8"))


def copier(cx, df: pd.DataFrame, table: str, colonnes=None, vider=True):
    """Charge un DataFrame dans une table avec COPY (des dizaines de fois plus rapide que des INSERT)."""
    colonnes = colonnes or list(df.columns)
    if vider:
        cx.execute(f"TRUNCATE {table}")
    tampon = io.StringIO()
    taille = 500_000
    with cx.cursor() as cur:
        with cur.copy(f"COPY {table} ({', '.join(colonnes)}) FROM STDIN WITH (FORMAT csv, NULL '')") as cp:
            for i in range(0, len(df), taille):
                tampon.seek(0)
                tampon.truncate()
                df[colonnes].iloc[i:i + taille].to_csv(tampon, header=False, index=False)
                cp.write(tampon.getvalue())
    return len(df)
