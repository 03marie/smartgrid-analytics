# Partie D : informatique décisionnelle (brouillon de la section du rapport)

> Brouillon à relire et à s'approprier. Chiffres calculés sur l'entrepôt (`mart.kpi_mois`,
> `sql/decisionnel/02_requetes_olap.sql`). Les objectifs et les seuils sont des **hypothèses du
> projet**, à faire valider par la direction. **[CAPTURE]** marque les emplacements des captures.

Démarche suivie : besoins → indicateurs → modèle sémantique → analyse → restitution → décision.

## D.1 Recueil des besoins décisionnels

| Décideur | Niveau | Décisions à éclairer | Questions | Indicateurs et analyses | Tableau de bord |
|---|---|---|---|---|---|
| Directeur général | Stratégique | investissements réseau, politique tarifaire, objectifs annuels | La demande progresse-t-elle comme prévu ? Quelle région investir en priorité ? La qualité de service s'améliore-t-elle ? Quel chiffre d'affaires ? | consommation, variation N/N-1, CA estimé, SAIDI, SAIFI par région | 1. Stratégique |
| Directeur commercial | Tactique | offres par segment, campagnes heures creuses | Qui consomme quand ? Quelle part en heures creuses ? Quel segment porte la pointe ? | part HC, facteur de pointe, profils horaires, CUBE segment × tranche, CA par segment | 2. Tactique (page commerciale) |
| Responsable technique | Tactique / opérationnel | priorisation des interventions, maintenance préventive | Quelles zones sont les plus fragiles ? Les coupures suivent-elles la météo ? Quels incidents durent ? | SAIDI/SAIFI par zone, classement RANK, coupures × orages, durée moyenne | 2. Tactique (page technique) |
| Responsable contrôle des pertes | Opérationnel | ciblage des contrôles de compteurs (fraude, panne) | Quels compteurs vérifier cette semaine ? Depuis quand ? Où ? | taux de compteurs suspects, liste à contrôler, courbe de charge du compteur | 3. Opérationnel |

## D.2 Fiches des indicateurs (KPI)

Valeurs observées sur 2025 (mois de juillet à décembre comparés à 2024 pour N/N-1).

### KPI 1 : Consommation totale (MWh)
- **Définition** : énergie consommée par l'ensemble des compteurs sur la période.
- **Formule** : `SUM(kwh) / 1000`. **Source** : `dw.fait_consommation` (ou l'agrégat `mart.fc_jour_zone_segment_temps`).
- **Fréquence** : quotidienne, analysée par mois. **Périmètre** : tous les compteurs, mesures et valeurs reconstituées.
- **Valeur 2025** : 14 727 MWh (1 138 à 1 325 MWh par mois).
- **Objectif** : suivre la prévision de demande. **Seuils** : se lisent avec la variation N/N-1.
- **Limite** : inclut 0,3 % de valeurs interpolées (colonne `qualite`).

### KPI 2 : Variation N / N-1 (%)
- **Formule** : `(Conso N − Conso N-1) / Conso N-1`, à période égale (mois ou cumul).
- **Source** : agrégat mensuel ; N-1 disponible de juillet à décembre 2025 seulement.
- **Valeur** : de +3,3 % à +6,1 % selon le mois ; **+4,7 %** sur le second semestre.
- **Objectif** : +3 % à +6 % (croissance prévue de la demande).
- **Seuils** : 🟢 entre +2 % et +8 % ; 🟠 entre 0 et +2 %, ou entre +8 et +12 % ; 🔴 en baisse, ou au-delà de +12 % (risque de saturation du réseau).

### KPI 3 : Facteur de pointe
- **Formule** : consommation moyenne d'une demi-heure de la tranche de pointe (18 h – 22 h) / consommation moyenne d'une demi-heure sur la journée.
- **Valeur** : 1,09 à 1,11. Il est faible au niveau global, parce que l'industrie (45 % de la consommation) a une charge plate. Chez les ménages, la pointe du soir représente **1,9 fois** leur moyenne (requête CUBE).
- **Objectif** : ≤ 1,10. **Seuils** : 🟢 ≤ 1,10 ; 🟠 ≤ 1,20 ; 🔴 > 1,20.
- **Usage** : dimensionnement du réseau et des transformateurs.

### KPI 4 : Part des heures creuses (%)
- **Formule** : consommation de 22 h à 6 h / consommation totale.
- **Valeur** : 16,2 % à 19,0 % selon le mois (plus élevée en saison des pluies).
- **Objectif** : ≥ 20 % (campagnes de déplacement des usages). **Seuils** : 🟢 ≥ 20 % ; 🟠 de 15 à 20 % ; 🔴 < 15 %.

### KPI 5 : SAIDI (minutes de coupure par client)
- **Formule** : Σ (durée de coupure × clients impactés) / nombre total de clients.
- **Source** : `dw.fait_incidents` (une ligne par coupure et par point de livraison), `dw.dim_client`.
- **Valeur 2025** : **1 343 min par client sur l'année, soit 22,4 h** ; de 71 à 156 min par mois. Le pic est en saison des pluies (orages).
- **Objectif** : ≤ 1 200 min par an (100 min par mois). **Seuils mensuels** : 🟢 ≤ 100 ; 🟠 ≤ 150 ; 🔴 > 150.
- **Limite** : 419 incidents sans retour de tension reçu ont une durée **estimée** (`duree_estimee`).

### KPI 6 : SAIFI (coupures par client)
- **Formule** : Σ clients impactés / nombre total de clients.
- **Valeur 2025** : **14,7 coupures par client sur l'année** ; de 0,72 à 1,59 par mois.
- **Objectif** : ≤ 12 par an. **Seuils mensuels** : 🟢 ≤ 1,0 ; 🟠 ≤ 1,5 ; 🔴 > 1,5.

### KPI 7 : Taux de compteurs suspects (%)
- **Formule** : compteurs signalés dans le mois (chute > 70 % par rapport à la moyenne des 4 semaines précédentes, semaine complète, compteur actif) / compteurs actifs.
- **Source** : `mart.compteurs_suspects`. **Fréquence** : hebdomadaire.
- **Valeur** : de 0 à 0,4 % par mois ; **58 compteurs** signalés sur 18 mois.
- **Seuils** : 🟢 < 0,5 % ; 🟠 < 1 % ; 🔴 ≥ 1 %.
- **Qualité de la règle** (mesurée sur la vérité terrain) : voir D.3, requête 5.

### KPI 8 : Chiffre d'affaires estimé (FCFA)
- **Formule** : Σ kWh × prix du kWh (HP ou HC, version du tarif valable à la date, SCD2).
- **Valeur 2025** : **1 672 millions de FCFA** (824,6 M au premier semestre, 847,1 M au second) ; +9,5 % sur le second semestre par rapport à 2024 (volume +4,7 % et hausse tarifaire du 1ᵉʳ juillet).
- **Objectif** : budget = N-1 + 8 %. **Seuils** : 🟢 ≥ 100 % du budget ; 🟠 ≥ 95 % ; 🔴 < 95 %.
- **Limite** : estimation hors abonnements, taxes et impayés : ce n'est pas le chiffre facturé.

## D.3 Analyse OLAP en SQL : résultats et lecture métier

Fichier : `sql/decisionnel/02_requetes_olap.sql` (`make olap`). **[CAPTURE]** de chaque résultat.

**1. ROLLUP région → zone → mois (2025).** Le Littoral consomme le plus (5 769 MWh, 39 % du total),
devant l'Atlantique (3 659), l'Ouémé (3 185) et le Borgou (2 114). Le total général est de
14 727 MWh. Les zones à vocation industrielle ou commerciale dominent : Akpakpa (2 016 MWh),
Djassin (1 497) et Kpota (1 265).

**2. CUBE segment × tranche horaire.** L'industrie représente 45 % de l'énergie, avec une charge
presque plate (0,5 à 0,9 MW). Les **ménages** concentrent leur consommation sur la **pointe du soir**
(0,64 MW, contre 0,33 MW en moyenne). Les administrations et les commerces consomment en journée.
La pointe du réseau se situe en journée et l'après-midi (2,3 MW), et la pointe du soir des ménages
s'y ajoute : c'est la cible naturelle d'une offre heures creuses pour les ménages.

**3. CORR température × consommation.** Au niveau journalier (jours ouvrés), la corrélation est
positive pour tous les segments : 0,38 pour les administrations (climatisation des bureaux), 0,30
pour les ménages, 0,27 pour les commerces et 0,23 pour l'industrie. Au niveau horaire, les valeurs
plus fortes pour les commerces (0,61) et les administrations (0,55) mélangent l'effet de la chaleur
et celui des horaires d'ouverture, qui coïncident avec les heures chaudes : **corrélation n'est pas
causalité**.

**4. RANK des zones les plus touchées (SAIDI 2025).** Le classement fait ressortir les **6 zones
fragiles** du réseau (que nous connaissons par la vérité terrain du simulateur) : Attakè (76 h par
client), Fidjrossè (55 h), Jéricho (53 h), Tankpè (45 h), Ganhi (43 h) et Vèdoko (33 h). Elles sont
premières dans leur région. Le Borgou n'a pas de zone fragile : son SAIDI maximal est de 32 h
(Zongo). → **Recommandation de maintenance préventive ciblée.**

**5. Détection d'anomalies (chute hebdomadaire > 70 %).** Nous avons adapté le squelette du sujet :

| Règle | Compteurs signalés | Vrais positifs | Faux positifs | Précision | Rappel |
|---|---|---|---|---|---|
| Squelette du sujet (toutes semaines, sans statut) | 100 | 58 | 42 | 58 % | 96,7 % |
| Règle retenue (semaines complètes, compteur ACTIF) | 58 | 58 | **0** | **100 %** | 96,7 % |

Sur les 42 faux positifs de la règle brute, 41 sont des compteurs **suspendus pour impayé ou
résiliés**. C'est le SCD2 sur le statut qui permet de les écarter. Le regroupement se fait aussi par
**code** du compteur, et non par sa clé de substitution, qui change à chaque version SCD2. Délai
moyen de détection : 9,6 jours pour une fraude, 7,9 jours pour une panne. Deux pannes courtes
(5 et 9 jours, à cheval sur deux semaines) échappent à une règle hebdomadaire. La règle temps réel
de chute anormale (circuit Kafka) complète utilement ce dispositif. (`python sql/decisionnel/evaluer_detection.py`)

**6. Performance : vues matérialisées et partitionnement (EXPLAIN ANALYZE).** Mesures faites sur le PC
du projet (i5-7200U, 16 Go, SSD) :

| Variante de la requête 1 | Partitions lues | Lignes agrégées | Temps |
|---|---|---|---|
| Table de faits, filtre sur `dim_date.annee` | 18 / 18 | 34,4 M | 123,1 s |
| Table de faits, filtre direct sur `id_date` | 12 / 18 | 34,4 M | 125,6 s |
| Vue matérialisée `mart.conso_mois_zone` | 0 | 408 | **0,83 ms** |

La vue matérialisée rend la requête environ **150 000 fois plus rapide** : elle lit 408 lignes
pré-agrégées au lieu de 34 millions. Le plan montre aussi pourquoi la version sans vue est si lente :
le tri nécessaire au `ROLLUP` déborde de la mémoire allouée (`work_mem`) et s'écrit sur disque
(*external merge*, 1,4 Go). Le prix à payer est un rafraîchissement après chaque ETL (environ 10 min
pour l'ensemble des datamarts sur ce PC).

**Élagage de partitions.** Il n'agit que si le filtre porte **directement** sur la clé de partition
(`id_date`), et non sur un attribut de `dim_date` : dans le premier plan, les 18 partitions sont
parcourues, contre 12 dans le second. Ici, le gain est nul, car le coût est dominé par le tri de
34 millions de lignes, identique dans les deux cas. En revanche, une requête sur **un seul mois ne
lit qu'une partition** sur 18 (6c). Le partitionnement sert donc surtout aux requêtes courtes et
aux opérations de maintenance (recharger, archiver un mois), pas aux agrégats sur toute une année :
ceux-là relèvent des vues matérialisées.

## D.4 Datamarts (schéma `mart`)

| Domaine | Objet | Type | Contenu |
|---|---|---|---|
| Commercial | `fc_jour_zone_segment_temps` | vue matérialisée | jour × demi-heure × zone × segment : 3 millions de lignes au lieu de 51 ; **table de faits importée dans Power BI** |
| Commercial | `profil_horaire_segment` | vue | profil moyen d'un compteur par segment et type de jour |
| Stratégique | `conso_mois_zone`, `kpi_mois` | vue matérialisée, vue | consommation mensuelle, KPI mensuels avec N-1 |
| Technique | `incidents_zone_mois` | vue | coupures, incidents collectifs, minutes perdues par zone et par mois |
| Opérationnel | `conso_hebdo_compteur`, `compteurs_suspects`, `compteurs_a_controler` | vue matérialisée, vues | détection d'anomalies et liste de contrôle |

`SELECT mart.rafraichir();` met à jour les vues matérialisées après chaque ETL.

## D.5 Restitution : modèle Power BI et tableaux de bord

**Modèle sémantique.** Power BI importe un schéma dédié, `bi`, d'environ 3 millions de lignes, et
non les 51 millions de mesures. Il contient les 8 dimensions (flocon conservé : Région → Zone,
Segment → Client → Compteur), la consommation agrégée par jour × demi-heure × zone × segment, les
incidents, la liste des compteurs à contrôler et la courbe détaillée des seuls compteurs signalés.
Ce choix garde des tableaux de bord fluides sur un PC portable, **sans perte d'information pour les
décideurs** : aucune de leurs questions ne descend au compteur, sauf la page de contrôle des
pertes, qui dispose de sa propre table détaillée.

**Relations.** Elles vont toutes de 1 vers plusieurs, avec un filtrage unique. Les incidents ne sont
reliés qu'au compteur : la zone et le segment les filtrent via le compteur puis le client, ce qui
évite un chemin ambigu. `Dim_Date` est marquée comme table de dates, ce qui permet
`SAMEPERIODLASTYEAR`.

**Mesures DAX.** Elles sont réparties en six dossiers : consommation, chiffre d'affaires, qualité de
service, pertes, couleurs des seuils et titres-messages (`powerbi/mesures_dax.md`). Deux choix
méritent d'être expliqués :
- **N-1 à périmètre comparable** : l'année 2025 n'est comparée qu'aux mois qui existent aussi en
  2024 (juillet à décembre). Sans cela, la variation affichée serait de +110 %, un chiffre absurde.
- **SAIDI et SAIFI annualisés** : ramenés à 365 jours, ils restent comparables à l'objectif annuel
  quelle que soit la période choisie.

**Trois tableaux de bord** (maquettes : `powerbi/maquettes/`) :

| Niveau | Page | Message principal |
|---|---|---|
| Stratégique | Direction générale | la demande progresse de 4,7 % ; 1 672 M FCFA ; 22,4 h de coupure par client, au-dessus de l'objectif de 20 h |
| Tactique | Commercial | à la pointe du soir, un ménage consomme 1,9 fois sa moyenne ; seulement 17,5 % en heures creuses |
| Tactique | Technique | 6 quartiers sur 34 concentrent 41 % des minutes de coupure ; les coupures suivent les pluies |
| Opérationnel | Contrôle des pertes | 58 compteurs à contrôler, avec une descente vers la courbe de charge de chacun |

**[CAPTURE]** de chaque page.
