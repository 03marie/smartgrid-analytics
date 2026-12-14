@echo off
REM =============================================================================
REM Restaure la base SmartGrid (schema bi) dans PostgreSQL sous Windows.
REM Prerequis : PostgreSQL 16 ou plus recent installe.
REM Double-cliquer sur ce fichier, place dans le meme dossier que smartgrid_bi.dump.
REM (fichier volontairement sans accents et avec des fins de ligne Windows)
REM =============================================================================
set "PGBIN="
if exist "C:\Program Files\PostgreSQL\16\bin\pg_restore.exe" set "PGBIN=C:\Program Files\PostgreSQL\16\bin"
if exist "C:\Program Files\PostgreSQL\17\bin\pg_restore.exe" set "PGBIN=C:\Program Files\PostgreSQL\17\bin"
if exist "C:\Program Files\PostgreSQL\18\bin\pg_restore.exe" set "PGBIN=C:\Program Files\PostgreSQL\18\bin"
if "%PGBIN%"=="" goto introuvable
echo PostgreSQL trouve : %PGBIN%
set /p PGPASSWORD=Mot de passe de l'utilisateur postgres : 
echo Creation de la base smartgrid...
"%PGBIN%\createdb.exe" -U postgres -h localhost smartgrid
echo Restauration (environ 1 minute)...
"%PGBIN%\pg_restore.exe" -U postgres -h localhost -d smartgrid --clean --if-exists --no-owner --no-privileges "%~dp0smartgrid_bi.dump"
echo Verification :
"%PGBIN%\psql.exe" -U postgres -h localhost -d smartgrid -c "SELECT count(*) AS lignes_fait_consommation FROM bi.fait_consommation;"
echo Termine. Dans Power BI : Obtenir les donnees, Base de donnees PostgreSQL, serveur localhost, base smartgrid.
pause
exit /b 0
:introuvable
echo PostgreSQL introuvable dans C:\Program Files\PostgreSQL\ . Installez-le puis relancez.
pause
exit /b 1
