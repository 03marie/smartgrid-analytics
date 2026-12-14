# Mesures DAX : SmartGrid Analytics

**Comment les ajouter :** dans Power BI, sélectionnez la table **`_Mesures`** (étape 6 du guide), puis
cliquez sur **Nouvelle mesure**. Collez **une mesure à la fois**, appuyez sur Entrée, puis rangez-la
dans le *dossier d'affichage* indiqué (volet Modèle → Propriétés → Dossier d'affichage).

> **Séparateurs.** Ces formules utilisent la virgule `,` entre les arguments. Si Power BI signale une
> erreur de syntaxe partout, allez dans *Fichier → Options → Paramètres régionaux* et choisissez
> **« Séparateurs DAX : recommandés »** (ou remplacez `,` par `;`).

Les noms de tables supposent que vous les avez renommées comme à l'étape 3 du guide.

---

## Colonnes calculées (à créer AVANT les mesures)

Dans la table **Dim_Zone**, bouton *Nouvelle colonne* :
```dax
Région = RELATED ( Dim_Region[nom_region] )
```
Elle sert à créer la hiérarchie géographique Région → Commune → Quartier dans une seule table.

---

## 1. Consommation (dossier « 1 Consommation »)

```dax
Consommation (kWh) = SUM ( Fait_Consommation[kwh] )
```
```dax
Consommation (MWh) = DIVIDE ( [Consommation (kWh)], 1000 )
```
```dax
Consommation N-1 (MWh) =
CALCULATE ( [Consommation (MWh)], SAMEPERIODLASTYEAR ( Dim_Date[date] ) )
```
```dax
Variation N-1 % =
VAR n1 = [Consommation N-1 (MWh)]
RETURN IF ( NOT ISBLANK ( n1 ), DIVIDE ( [Consommation (MWh)] - n1, n1 ) )
```
Comparaison à **périmètre comparable** : on ne garde que les mois qui ont aussi des données l'année
précédente. Sans ce garde-fou, l'année 2025 entière serait comparée au seul second semestre 2024, soit
+110 %, ce qui est faux.
```dax
Variation N-1 % (comparable) =
VAR mois = FILTER ( VALUES ( Dim_Date[annee_mois] ), NOT ISBLANK ( [Consommation N-1 (MWh)] ) )
VAR n  = SUMX ( mois, [Consommation (MWh)] )
VAR n1 = SUMX ( mois, [Consommation N-1 (MWh)] )
RETURN DIVIDE ( n - n1, n1 )
```
```dax
Part HC % =
DIVIDE (
    CALCULATE ( [Consommation (kWh)], Dim_Temps[est_heure_pleine] = FALSE () ),
    [Consommation (kWh)]
)
```
```dax
kWh moyen par compteur = DIVIDE ( [Consommation (kWh)], SUM ( Fait_Consommation[nb_mesures] ) )
```
(consommation moyenne d'un compteur pendant une demi-heure : la bonne mesure pour les profils de charge)
```dax
Indice de charge =
DIVIDE ( [kWh moyen par compteur], CALCULATE ( [kWh moyen par compteur], ALL ( Dim_Temps ) ) )
```
(consommation d'une demi-heure rapportée à la moyenne journalière du même segment : 2 = le double de la
moyenne ; permet de comparer sur un même graphique des segments de tailles très différentes)
```dax
Facteur de pointe =
DIVIDE (
    CALCULATE ( [kWh moyen par compteur], Dim_Temps[est_pointe] = TRUE () ),
    [kWh moyen par compteur]
)
```
```dax
Part reconstituée % = DIVIDE ( SUM ( Fait_Consommation[kwh_reconstitue] ), [Consommation (kWh)] )
```

## 2. Chiffre d'affaires (dossier « 2 Chiffre d'affaires »)

```dax
CA estimé (M FCFA) = DIVIDE ( SUM ( Fait_Consommation[montant_estime] ), 1000000 )
```
```dax
CA N-1 (M FCFA) = CALCULATE ( [CA estimé (M FCFA)], SAMEPERIODLASTYEAR ( Dim_Date[date] ) )
```
```dax
Variation CA N-1 % (comparable) =
VAR mois = FILTER ( VALUES ( Dim_Date[annee_mois] ), NOT ISBLANK ( [CA N-1 (M FCFA)] ) )
VAR n  = SUMX ( mois, [CA estimé (M FCFA)] )
VAR n1 = SUMX ( mois, [CA N-1 (M FCFA)] )
RETURN DIVIDE ( n - n1, n1 )
```
```dax
Prix moyen (FCFA/kWh) = DIVIDE ( SUM ( Fait_Consommation[montant_estime] ), [Consommation (kWh)] )
```

## 3. Qualité de service (dossier « 3 Qualité de service »)

```dax
Nb clients = DISTINCTCOUNT ( Dim_Client[id_client] )
```
```dax
Minutes client perdues =
SUMX ( Fait_Incidents, Fait_Incidents[duree_minutes] * Fait_Incidents[nb_clients_impactes] )
```
```dax
SAIDI (min) = DIVIDE ( [Minutes client perdues], [Nb clients] )
```
```dax
SAIDI (h) = DIVIDE ( [SAIDI (min)], 60 )
```
```dax
SAIFI = DIVIDE ( SUM ( Fait_Incidents[nb_clients_impactes] ), [Nb clients] )
```
Ramener à une année permet de comparer des périodes de longueurs différentes avec l'objectif annuel :
```dax
Jours avec données = CALCULATE ( DISTINCTCOUNT ( Fait_Consommation[id_date] ) )
```
```dax
SAIDI annualisé (h) = [SAIDI (h)] * DIVIDE ( 365, [Jours avec données] )
```
```dax
SAIFI annualisé = [SAIFI] * DIVIDE ( 365, [Jours avec données] )
```
```dax
Nb incidents = DISTINCTCOUNT ( Fait_Incidents[id_groupe] )
```
```dax
Nb coupures client = COUNTROWS ( Fait_Incidents )
```
```dax
Durée moyenne coupure (min) = AVERAGE ( Fait_Incidents[duree_minutes] )
```
```dax
Part coupures sous la pluie % =
DIVIDE (
    CALCULATE ( [Nb coupures client], Dim_Meteo[categorie] IN { "Orageux", "Pluvieux" } ),
    [Nb coupures client]
)
```

## 4. Contrôle des pertes (dossier « 4 Pertes »)

```dax
Nb compteurs actifs =
CALCULATE (
    DISTINCTCOUNT ( Dim_Compteur[code_compteur] ),
    Dim_Compteur[est_courant] = TRUE (),
    Dim_Compteur[statut] <> "RESILIE"
)
```
```dax
Nb compteurs à contrôler = COUNTROWS ( Compteurs_A_Controler )
```
```dax
Taux compteurs suspects % = DIVIDE ( [Nb compteurs à contrôler], [Nb compteurs actifs] )
```
```dax
kWh courbe = SUM ( Courbe_Charge[kwh] )
```
```dax
Tension moyenne (V) = AVERAGE ( Courbe_Charge[tension_v] )
```

## 5. Couleurs des seuils (dossier « 5 Couleurs »)

À utiliser dans *Mise en forme conditionnelle → Couleur → Valeur du champ*.
Les seuils sont ceux des fiches KPI, des hypothèses du projet à faire valider par la direction.
```dax
Couleur SAIDI =
VAR v = [SAIDI annualisé (h)]
RETURN SWITCH ( TRUE (), ISBLANK ( v ), BLANK (), v <= 20, "#2E9E5B", v <= 30, "#E0A422", "#D64545" )
```
```dax
Couleur SAIFI =
VAR v = [SAIFI annualisé]
RETURN SWITCH ( TRUE (), ISBLANK ( v ), BLANK (), v <= 12, "#2E9E5B", v <= 18, "#E0A422", "#D64545" )
```
```dax
Couleur Variation N-1 =
VAR v = [Variation N-1 % (comparable)]
RETURN SWITCH ( TRUE (), ISBLANK ( v ), BLANK (),
    v >= 0.02 && v <= 0.08, "#2E9E5B",
    v >= 0 && v <= 0.12, "#E0A422",
    "#D64545" )
```
```dax
Couleur Part HC =
VAR v = [Part HC %]
RETURN SWITCH ( TRUE (), ISBLANK ( v ), BLANK (), v >= 0.20, "#2E9E5B", v >= 0.15, "#E0A422", "#D64545" )
```
```dax
Couleur Facteur de pointe =
VAR v = [Facteur de pointe]
RETURN SWITCH ( TRUE (), ISBLANK ( v ), BLANK (), v <= 1.10, "#2E9E5B", v <= 1.20, "#E0A422", "#D64545" )
```
```dax
Couleur Taux suspects =
VAR v = [Taux compteurs suspects %]
RETURN SWITCH ( TRUE (), ISBLANK ( v ), BLANK (), v < 0.005, "#2E9E5B", v < 0.01, "#E0A422", "#D64545" )
```

## 6. Titres-messages (dossier « 6 Titres »)

Un bon titre dit **ce qu'il faut retenir**, pas ce que montre le graphique. Ces mesures se
mettent à jour avec les filtres. Pour les utiliser : sélectionnez le visuel → *Format → Général →
Titre → bouton fx* → *Valeur du champ* → choisissez la mesure.
```dax
Titre Consommation =
VAR v = [Variation N-1 % (comparable)]
RETURN
    IF ( ISBLANK ( v ),
        "Consommation : " & FORMAT ( [Consommation (MWh)], "#,0" ) & " MWh",
        "La consommation " & IF ( v >= 0, "progresse de ", "recule de " )
            & FORMAT ( ABS ( v ), "0.0 %" ) & " sur un an (à périmètre comparable)" )
```
```dax
Titre CA =
"Chiffre d'affaires estimé : " & FORMAT ( [CA estimé (M FCFA)], "#,0" ) & " millions de FCFA"
```
```dax
Titre Pointe ménages =
VAR r = CALCULATE ( [Facteur de pointe], Dim_TypeClient[code_segment] = "MENAGE" )
RETURN "À la pointe du soir, un ménage consomme " & FORMAT ( r, "0.0" ) & " fois sa moyenne"
```
```dax
Titre Heures creuses =
"Seulement " & FORMAT ( [Part HC %], "0 %" ) & " de la consommation en heures creuses (objectif : 20 %)"
```
```dax
Titre Zones fragiles =
VAR top6 = TOPN ( 6, ALL ( Dim_Zone[quartier] ), [Minutes client perdues] )
VAR part = DIVIDE (
    CALCULATE ( [Minutes client perdues], top6 ),
    CALCULATE ( [Minutes client perdues], ALL ( Dim_Zone ) ) )
RETURN "6 quartiers sur 34 concentrent " & FORMAT ( part, "0 %" ) & " des minutes de coupure"
```
```dax
Titre SAIDI =
"Chaque client a perdu en moyenne " & FORMAT ( [SAIDI (h)], "0.0" ) & " h de courant sur la période"
```
```dax
Titre Pertes =
FORMAT ( [Nb compteurs à contrôler], "0" ) & " compteurs à contrôler en priorité ("
    & FORMAT ( [Taux compteurs suspects %], "0.0 %" ) & " du parc)"
```
```dax
Titre Courbe =
"Courbe de charge de " & SELECTEDVALUE ( Compteurs_A_Controler[code_compteur], "plusieurs compteurs" )
    & " - " & SELECTEDVALUE ( Compteurs_A_Controler[nom_client], "" )
```

---

## Contrôle de cohérence

Après avoir créé les mesures, comparez-les à la table **KPI_Mois** (calculée par PostgreSQL) : mettez
un tableau avec `Dim_Date[annee_mois]`, `[Consommation (MWh)]` et `[Part HC %]` à côté d'un tableau
`KPI_Mois` (`conso_mwh`, `part_hc_pct`). Les valeurs doivent être identiques. Valeurs attendues :
14 727 MWh en 2025 ; +4,7 % de juillet à décembre 2025 par rapport à 2024 ; SAIDI 2025 de 22,4 h ;
SAIFI 2025 de 14,7.
