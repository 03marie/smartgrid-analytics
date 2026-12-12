#!/bin/bash
# =============================================================================
# Prépare le KIT POWER BI à copier sous Windows (à lancer sous Linux, services démarrés).
#   ./powerbi/exporter_pour_windows.sh        (ou : make export-powerbi)
# Résultat : data/export/kit_powerbi.zip, qui contient :
#   - smartgrid_bi.dump         sauvegarde du schéma bi (option A : PostgreSQL sous Windows)
#   - csv/*.csv                 les mêmes tables en CSV (option B : sans PostgreSQL)
#   - restaurer_windows.bat, GUIDE_POWERBI.md, mesures_dax.md, theme_smartgrid.json, maquettes/
# =============================================================================
set -euo pipefail
cd "$(dirname "$0")/.."
PSQL="docker exec -i sg-postgres psql -U smartgrid -d smartgrid -v ON_ERROR_STOP=1"
SORTIE=data/export/kit_powerbi
rm -rf "$SORTIE" && mkdir -p "$SORTIE/csv"

echo "1/4 Construction du schéma bi (copie pour Power BI, environ 1 à 3 min)..."
$PSQL -q < sql/decisionnel/03_schema_bi.sql

echo "2/4 Sauvegarde PostgreSQL (pg_dump du schéma bi)..."
docker exec sg-postgres pg_dump -U smartgrid -d smartgrid -Fc -Z 6 -n bi --no-owner --no-privileges \
    > "$SORTIE/smartgrid_bi.dump"

echo "3/4 Export CSV (séparateur virgule, UTF-8, avec en-têtes)..."
for t in $($PSQL -At -c "SELECT tablename FROM pg_tables WHERE schemaname = 'bi' ORDER BY 1"); do
    $PSQL -c "\copy bi.$t TO STDOUT WITH (FORMAT csv, HEADER, ENCODING 'UTF8')" > "$SORTIE/csv/$t.csv"
    echo "   $t.csv"
done

echo "4/4 Ajout du guide, des mesures DAX, du thème et des maquettes..."
cp powerbi/restaurer_windows.bat powerbi/GUIDE_POWERBI.md powerbi/mesures_dax.md powerbi/theme_smartgrid.json "$SORTIE/"
cp -r powerbi/maquettes "$SORTIE/"
(cd data/export && python3 -m zipfile -c kit_powerbi.zip kit_powerbi)
echo
echo "Kit prêt : data/export/kit_powerbi.zip ($(du -h data/export/kit_powerbi.zip | cut -f1))"
echo "Copiez-le sous Windows (clé USB, ou partition Windows visible depuis Linux), puis suivez GUIDE_POWERBI.md."
