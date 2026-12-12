# Guide Power BI : SmartGrid Analytics

Durée : environ 3 à 4 heures la première fois, dont la moitié pour construire les pages.
Les maquettes sont dans `maquettes/`, les mesures dans `mesures_dax.md`.

## Vue d'ensemble

```
Linux : entrepôt (51 M lignes) ──make export-powerbi──► kit_powerbi.zip (≈ 50 Mo)
                                                            │ clé USB / partition Windows
Windows : PostgreSQL (schéma bi, 3 M lignes) ──Importer──► Power BI Desktop ──► smartgrid.pbix
```

Power BI n'importe **pas** les 51 millions de mesures demi-horaires. Il importe le schéma `bi` :
- les dimensions, telles quelles (modèle en flocon conservé) ;
- la consommation **agrégée** par jour × demi-heure × zone × segment (3 millions de lignes) ;
- les incidents et la liste des compteurs à contrôler ;
- la courbe de charge détaillée des seuls compteurs signalés (et de 20 compteurs témoins), pour la
  page de descente.

C'est un choix d'architecture à défendre à la soutenance : un modèle léger, rapide sur un PC de
16 Go, qui répond à toutes les questions des tableaux de bord sans perte d'information pour les
décideurs.

---

## Étape 1 : préparer le kit (sous Linux)

```bash
cd ~/Téléchargements/smartgrid-analytics
source .venv/bin/activate
make export-powerbi
```
Résultat : `data/export/kit_powerbi.zip`.

**Le copier vers Windows :**
- **avec une clé USB** : c'est le plus simple ;
- **sans clé** : dans le gestionnaire de fichiers de Linux, *Autres emplacements* → disque Windows →
  `Utilisateurs/<votre nom>/Documents`. Si le disque Windows est en lecture seule, Windows n'a pas été
  complètement arrêté (démarrage rapide) : utilisez une clé USB, ou désactivez le démarrage rapide
  dans Windows.

Sous Windows, **extrayez** le zip (clic droit → *Extraire tout*), par exemple dans
`Documents\kit_powerbi`.

## Étape 2 : installer les logiciels (sous Windows, une seule fois)

1. **Power BI Desktop** : gratuit, depuis le Microsoft Store (rechercher « Power BI Desktop »).
2. **PostgreSQL 16 ou plus récent** : https://www.postgresql.org/download/windows/ (installateur
   EDB). Pendant l'installation :
   - **notez le mot de passe** de l'utilisateur `postgres` ;
   - gardez le port **5432** ;
   - décochez *Stack Builder* à la fin, il est inutile ici.

> **Option B, sans PostgreSQL** : le dossier `csv/` contient les mêmes tables. Dans Power BI :
> *Obtenir les données → Texte/CSV*, une table à la fois. La suite du guide est identique, mais il
> faudra vérifier les types de colonnes dans Power Query (dates, nombres décimaux). L'option A est
> recommandée : c'est l'architecture du sujet (Power BI connecté à l'entrepôt).

## Étape 3 : restaurer la base (option A)

Double-cliquez sur **`restaurer_windows.bat`** dans le dossier du kit, puis tapez le mot de passe
`postgres`. À la fin, le script doit afficher `lignes_fait_consommation : 3004128`.

## Étape 4 : connecter Power BI

1. Power BI Desktop → **Obtenir les données → Base de données PostgreSQL**.
2. Serveur : `localhost` ; Base de données : `smartgrid` ; mode : **Importer**.
3. Identifiants : onglet **Base de données**, utilisateur `postgres` et votre mot de passe.
   Si un message parle de chiffrement, choisissez **OK / Se connecter sans chiffrement**
   (connexion locale).
4. Dans le Navigateur, cochez **toutes les tables `bi.`** (14 tables), puis cliquez sur **Charger**.
   Le chargement prend environ 1 à 2 minutes.

**Renommez les tables** (clic droit → Renommer, dans le volet Données) :

| Table importée | Nouveau nom |
|---|---|
| bi fait_consommation | `Fait_Consommation` |
| bi fait_incidents | `Fait_Incidents` |
| bi dim_date | `Dim_Date` |
| bi dim_temps | `Dim_Temps` |
| bi dim_zone | `Dim_Zone` |
| bi dim_region | `Dim_Region` |
| bi dim_type_client | `Dim_TypeClient` |
| bi dim_client | `Dim_Client` |
| bi dim_compteur | `Dim_Compteur` |
| bi dim_meteo | `Dim_Meteo` |
| bi compteurs_a_controler | `Compteurs_A_Controler` |
| bi compteurs_courbe | `Compteurs_Courbe` |
| bi courbe_charge | `Courbe_Charge` |
| bi kpi_mois | `KPI_Mois` |

## Étape 5 : les relations (vue Modèle, icône à gauche)

Power BI en crée certaines automatiquement : **supprimez celles qui ne sont pas dans ce tableau**,
puis créez celles qui manquent en faisant glisser la colonne d'une table vers l'autre.
Toutes les relations sont **de 1 vers plusieurs (1 → \*)**, avec un filtrage **unique**
(dimension → fait).

| De (côté 1) | Vers (côté \*) | Rôle |
|---|---|---|
| Dim_Region[id_region] | Dim_Zone[id_region] | flocon géographique |
| Dim_Zone[id_zone] | Fait_Consommation[id_zone] | |
| Dim_Zone[id_zone] | Dim_Client[id_zone_adresse] | flocon : zone du client |
| Dim_Zone[id_zone] | Compteurs_A_Controler[id_zone] | |
| Dim_TypeClient[id_type_client] | Fait_Consommation[id_type_client] | |
| Dim_TypeClient[id_type_client] | Dim_Client[id_type_client] | flocon : segment |
| Dim_TypeClient[id_type_client] | Compteurs_A_Controler[id_type_client] | |
| Dim_Client[id_client] | Dim_Compteur[id_client] | flocon : client du compteur |
| Dim_Compteur[id_compteur] | Fait_Incidents[id_compteur] | version SCD2 du compteur |
| Dim_Date[id_date] | Fait_Consommation[id_date] | |
| Dim_Date[id_date] | Fait_Incidents[id_date_debut] | |
| Dim_Date[id_date] | Courbe_Charge[id_date] | |
| Dim_Temps[id_temps] | Fait_Consommation[id_temps] | |
| Dim_Temps[id_temps] | Fait_Incidents[id_temps_debut] | |
| Dim_Temps[id_temps] | Courbe_Charge[id_temps] | |
| Dim_Meteo[id_meteo] | Fait_Incidents[id_meteo] | |
| Compteurs_A_Controler[code_compteur] | Courbe_Charge[code_compteur] | page de descente |
| Compteurs_Courbe[code_compteur] | Courbe_Charge[code_compteur] | |

**Pourquoi pas de relation directe Fait_Incidents → Dim_Zone ou → Dim_Client ?** Il y aurait alors
deux chemins entre une zone et ses incidents (directement, et via le client), et Power BI refuse
les chemins ambigus. Les incidents sont donc filtrés **par le compteur → le client → la zone et le
segment** : c'est le flocon. `KPI_Mois` reste **sans relation** : elle sert seulement au contrôle
de cohérence.

## Étape 6 : réglages des tables

1. **Table de dates** : sélectionnez `Dim_Date` → *Outils de table* → **Marquer comme table de
   dates** → colonne `date`. Cette étape est indispensable pour `SAMEPERIODLASTYEAR` (N-1).
2. **Tris** (sélectionner la colonne → *Outils de colonne* → *Trier par colonne*) :
   - `Dim_Date[nom_mois]` par `mois` ; `Dim_Date[annee_mois]` par `tri_annee_mois` ;
     `Dim_Date[nom_jour]` par `jour_semaine` ;
   - `Dim_Temps[libelle]` par `id_temps` ; `Dim_Temps[tranche]` par `ordre_tranche`.
3. **Table des mesures** : *Accueil → Entrer des données*, nommez la table `_Mesures` et cliquez sur
   Charger. Toutes les mesures y seront rangées.
4. **Colonne calculée et mesures** : suivez `mesures_dax.md` (commencez par la colonne `Région` de
   `Dim_Zone`).
5. **Hiérarchies** (clic droit sur la première colonne → *Créer une hiérarchie*) :
   - Dim_Zone : **Région → commune → quartier** ;
   - Dim_Date : **annee → libelle_trimestre → nom_mois → date**.
6. **Catégories de données** : `Dim_Zone[latitude]` → Latitude, `Dim_Zone[longitude]` → Longitude.
7. **Masquer** les colonnes techniques (`id_*`, `id_lot`, `tri_annee_mois`) : clic droit →
   *Masquer dans la vue rapport*.
8. **Formats** : `[Consommation (MWh)]` → nombre à 0 décimale avec séparateur de milliers ; les
   mesures en % → Pourcentage à 1 décimale.

## Étape 7 : le thème

*Affichage → Thèmes → Parcourir les thèmes* → `theme_smartgrid.json`. Il applique la même
palette que les graphiques du rapport et le fond gris clair des pages.

## Étape 8 : construire les pages (voir `maquettes/`)

| Page | Maquette | Public |
|---|---|---|
| 1. Stratégique | `1_strategique.png` | Directeur général |
| 2. Tactique : commercial | `2_tactique_commercial.png` | Directeur commercial |
| 2 bis. Tactique : technique | `2bis_tactique_technique.png` | Responsable technique |
| 3. Opérationnel | `3_operationnel.png` | Contrôle des pertes |
| Courbe de charge (masquée) | `4_page_descente_courbe.png` | page de descente |

Règles du sujet à respecter :
- **5 à 7 visuels par page** au maximum ;
- **un titre qui dit le message** et non le contenu : « La pointe du soir représente 38 % » plutôt que
  « Consommation par heure ». Utilisez les mesures du dossier *6 Titres* (Format → Titre → **fx**) ;
- **couleurs des seuils** (vert, orange, rouge) par *Mise en forme conditionnelle → Valeur du champ*
  avec les mesures du dossier *5 Couleurs*.

**Page de descente (drill-through)** de la courbe de charge :
1. Créez une page nommée « Courbe de charge ».
2. Dans le volet *Visualisations → Extraction*, faites glisser
   `Compteurs_A_Controler[code_compteur]` dans **« Ajouter des champs d'extraction ici »**.
3. Construisez les visuels de la maquette 4, puis masquez la page (clic droit sur l'onglet →
   *Masquer la page*).
4. Sur la page Opérationnel, un **clic droit sur une ligne du tableau → Extraire → Courbe de
   charge** ouvre la courbe du compteur. La flèche « Retour » ramène à la liste.

## Étape 9 : vérifier les chiffres

Avant de soigner la présentation, comparez quelques valeurs avec l'entrepôt (table `KPI_Mois` et
fiches KPI) :

| Mesure (filtre) | Valeur attendue |
|---|---|
| [Consommation (MWh)] (année 2025) | 14 727 |
| [Variation N-1 % (comparable)] (2025) | +4,7 % |
| [CA estimé (M FCFA)] (2025) | 1 672 |
| [SAIDI (h)] (2025) | 22,4 |
| [SAIFI] (2025) | 14,7 |
| [Part HC %] (2025) | ≈ 17,5 % |
| [Nb compteurs à contrôler] | 58 |

Un écart signale presque toujours une relation manquante, ou dans le mauvais sens.

## Étape 10 : enregistrer et livrer

- *Fichier → Enregistrer sous* → `smartgrid.pbix`.
- Le fichier pèsera probablement de 60 à 120 Mo. **GitHub refuse les fichiers de plus de
  100 Mo.** S'il est plus lourd, ne le mettez pas dans Git : remettez-le à part (clé USB ou lien de
  partage), et mentionnez-le dans le README.
- Pour le rapport : une capture de chaque page (*Fichier → Exporter → PDF* produit un PDF de toutes
  les pages).

## Dépannage

| Problème | Solution |
|---|---|
| « Ce connecteur nécessite l'installation d'un ou plusieurs composants » | Mettez Power BI Desktop à jour (Microsoft Store), car les versions récentes intègrent le pilote PostgreSQL ; sinon installez Npgsql. |
| Erreur de syntaxe DAX partout | Fichier → Options → Paramètres régionaux → Séparateurs DAX : **recommandés**. |
| N-1 vide | `Dim_Date` n'est pas marquée comme table de dates, ou la relation Dim_Date → Fait_Consommation manque. |
| SAIDI identique pour toutes les zones | La relation Dim_Zone → Dim_Client manque, ou Dim_Client → Dim_Compteur, ou Dim_Compteur → Fait_Incidents. |
| « Relation ambiguë » à la création | Vous avez créé une relation qui n'est pas dans le tableau de l'étape 5 : supprimez-la. |
| Mois dans le désordre | Tri de `annee_mois` par `tri_annee_mois` (étape 6). |
