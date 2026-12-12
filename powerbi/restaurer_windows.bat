@echo off
chcp 65001 > nul
REM =============================================================================
REM Restaure la base SmartGrid (schéma bi) dans PostgreSQL sous Windows.
REM Prérequis : PostgreSQL 16 ou plus récent installé (https://www.postgresql.org/download/windows/).
REM Double-cliquer sur ce fichier, placé dans le même dossier que smartgrid_bi.dump.
REM =============================================================================
set "PGBIN="
for %%v in (18 17 16) do if not defined PGBIN if exist "C:\Program Files\PostgreSQL\%%v\bin\pg_restore.exe" set "PGBIN=C:\Program Files\PostgreSQL\%%v\bin"
if not defined PGBIN (
    echo PostgreSQL introuvable dans C:\Program Files\PostgreSQL\. Installez-le puis relancez.
    pause
    exit /b 1
)
echo PostgreSQL trouvé : %PGBIN%
set /p PGPASSWORD=Mot de passe de l'utilisateur postgres (choisi à l'installation) : 

echo Création de la base smartgrid...
"%PGBIN%\createdb.exe" -U postgres -h localhost smartgrid 2> nul
echo Restauration (environ 1 minute)...
"%PGBIN%\pg_restore.exe" -U postgres -h localhost -d smartgrid --clean --if-exists --no-owner --no-privileges "%~dp0smartgrid_bi.dump"
echo.
echo Vérification :
"%PGBIN%\psql.exe" -U postgres -h localhost -d smartgrid -c "SELECT count(*) AS lignes_fait_consommation FROM bi.fait_consommation;"
echo.
echo Terminé. Dans Power BI : Obtenir les données > Base de données PostgreSQL
echo   Serveur : localhost    Base de données : smartgrid    Mode : Importer
pause
