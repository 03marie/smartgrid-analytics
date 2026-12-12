# Partie C : processus ETL (brouillon de la section du rapport)

> Brouillon à relire et à s'approprier. Rapport qualité généré : `docs/qualite/rapport_qualite.md`.
> **[CAPTURE]** marque les emplacements des captures.

## C.1 Vue d'ensemble

```
CSV (référentiels, météo, jours fériés) ──► staging.* ──► etl.charger_dimensions() ──► dw.dim_*
Cassandra (mesures Q1, incidents)        ──► Python (nettoyage) ──► staging.mesures ──► etl.charger_faits_mois() ──► dw.fait_*
                                                                                    └─► etl.controle_qualite, etl.etl_log
```

Le code Python (`etl/`) orchestre l'ensemble, extrait les données et applique les règles de
nettoyage qui demandent un calcul ligne à ligne (interpolation). Les jointures, l'attribution des clés
de substitution et le chargement sont faits **dans PostgreSQL**, de façon ensembliste
(`sql/etl/02_procedures_etl.sql`). Les données ne font pas d'aller-retour inutile entre Python et la
base. Chaque mois forme un **lot**, tracé dans `etl.etl_log`.

## C.2 Extraction

- **Référentiels** : les 9 fichiers CSV sont copiés tels quels dans le schéma `staging` (commande
  `COPY`, des dizaines de fois plus rapide que des `INSERT`). Les lignes sans clé ou en double sont
  rejetées et comptées.
- **Mesures** : elles sont lues dans Cassandra **partition par partition** (compteur, jour). On connaît
  toutes les clés à l'avance (compteurs × jours du mois), ce qui correspond exactement à l'accès pour
  lequel la table Q1 a été modélisée. On utilise une fenêtre de 48 lectures simultanées, avec reprise
  automatique en cas de surcharge, et jamais `ALLOW FILTERING`.
- **Incidents** : partitions (zone, mois) de la table `incidents_par_zone`.
- **Mois disponibles** : déduits du journal de chargement de Cassandra (`journal_chargement`).
- **Redis n'est pas une source** de l'historique décisionnel : il ne contient que l'état courant.

Les tables de staging sont `UNLOGGED` : elles ne passent pas par le journal de transactions, ce qui
accélère le chargement. Leur contenu se recharge depuis les sources.

## C.3 Transformation : la politique de qualité des données

| Problème | Détection | Traitement | Qualité |
|---|---|---|---|
| Doublons | même (compteur, demi-heure) | on garde la dernière mesure reçue | — |
| Valeur aberrante | kWh < 0, kWh > 150 % de ce que permet la puissance souscrite en 30 min, tension < 0 ou > 400 V | remplacée par interpolation si elle est encadrée par deux valeurs valides, sinon écartée | `CORRIGE` |
| Trou court (≤ 1 h) | demi-heure attendue absente, encadrée par deux mesures valides | interpolation linéaire | `INTERPOLE` |
| Trou long (> 1 h) | silence du compteur | **laissé vide**, mais compté | — |

**Pourquoi ne pas tout interpoler ?** Une valeur manquante peut signaler une panne ou une absence de
communication (document d'architecture). Combler un silence de plusieurs heures inventerait une
consommation et masquerait le problème au responsable technique. Pour un trou d'une demi-heure entre
deux mesures normales, en revanche, l'interpolation est raisonnable et évite de sous-estimer la
consommation. Chaque ligne garde sa colonne `qualite`, donc toute analyse peut exclure les valeurs
reconstituées.

**Grille attendue.** Pour mesurer les manques, l'ETL construit la grille de toutes les demi-heures où
chaque compteur est en service, entre sa pose et sa résiliation. Une demi-heure absente avant la
pose n'est pas un manque. Une suspension pour impayé n'en est pas un non plus, car le compteur
continue d'envoyer des mesures à 0.

**Autres transformations** (faites dans PostgreSQL au chargement) :
- **clés de substitution** : la version du compteur et la version du tarif **valables à la date de
  la mesure** (SCD2), par jointure sur la période `[date_debut, date_fin[` ;
- **tranche horaire** et heures pleines/creuses, via `dim_temps` ;
- **montant estimé** = kWh × prix HP ou HC de la version du tarif ;
- **rattachement météo** : la ville de la zone et l'heure de la mesure.

## C.4 Chargement

- **Dimensions d'abord, faits ensuite.** `etl.charger_dimensions()` met à jour la géographie, les
  segments et les clients (type 1), puis rejoue chronologiquement l'historique des statuts et des
  tarifs dans les fonctions SCD2. Seuls les changements postérieurs à la version courante sont
  appliqués, ce qui rend l'opération idempotente.
- **Faits par partition.** `etl.charger_faits_mois()` **vide la partition du mois, puis la remplit**.
  Recharger un mois, après une panne ou une correction, ne crée donc jamais de doublon. Les incidents
  sont insérés en *upsert* sur leur identifiant.
- **Incrémental.** Sans option, l'ETL ne charge que les mois disponibles dans la source qui n'ont pas
  encore de lot en succès (vue `etl.dernier_succes`). Il affiche aussi la date du dernier chargement
  réussi.
- **Clés étrangères posées une seule fois**, quand tout l'historique est chargé
  (`05_apres_chargement.sql`), puis actives pour les chargements suivants.
- **Durées estimées.** Pour les incidents dont le retour de tension n'a jamais été reçu, la fin est
  estimée à la première demi-heure où la tension redevient normale (au plus 24 h). Ces durées sont
  marquées `duree_estimee = true`.

## C.5 Journal et contrôle qualité

`etl.etl_log` enregistre pour chaque lot : le statut (EN_COURS, SUCCES, ECHEC), les bornes
d'extraction, la durée, les volumes source et chargés, les rejets et le message d'erreur. Un lot dont
un contrôle est en ERREUR est marqué ECHEC : il sera rechargé au prochain passage.

Neuf contrôles sont calculés à chaque lot (`etl.controle_qualite`) : volume source → cible, mesures
valides chargées, **somme de contrôle des kWh**, taux de valeurs manquantes, taux de valeurs
aberrantes, doublons, compteurs inconnus, incidents source → cible et montant estimé. Le **rapport
qualité** est régénéré automatiquement à la fin de chaque exécution. **[CAPTURE]**

Exemple de résultat (mars 2025) :

| Contrôle | Source | Entrepôt | Statut |
|---|---|---|---|
| Volume préparé → chargé | 2 887 972 | 2 887 972 | OK |
| Somme de contrôle kWh mesurés | 1 320 614,468 | 1 320 614,468 | OK |
| Valeurs manquantes | 9 258 sur 2 888 592 attendues | 0,32 % | OK |
| — dont interpolées / trous longs | 8 639 / 619 | | |
| Valeurs aberrantes | 565, dont 564 corrigées | 0,02 % | OK |
| Doublons | 299 | | OK |
| Incidents | 1 930 | 1 930 | OK |

Rejouer le même mois donne exactement le même nombre de lignes et la même somme : le rechargement
est idempotent.

**Bilan du chargement complet (18 mois).** Les 18 lots sont en succès, et aucun contrôle n'est en
erreur ni en attention. L'entrepôt contient **51,3 millions** de faits de consommation (21 710 MWh,
environ 2,4 milliards de FCFA estimés), dont 153 547 valeurs interpolées et 9 925 corrigées, ainsi
que 41 214 incidents, dont 419 avec une durée estimée. Le taux de valeurs manquantes est stable
autour de 0,3 % par mois, et celui des valeurs aberrantes autour de 0,02 %. Les clés étrangères
ont été vérifiées en une seule passe de 57 secondes sur l'ensemble des 51 millions de lignes.

**Incident de mise au point (à citer).** Au premier essai, le chargement d'un mois a pris plus de
3 minutes au lieu de 25 secondes. La table de staging venait d'être remplie, et le planificateur de
PostgreSQL utilisait encore ses anciennes statistiques : il la croyait presque vide et choisissait
des boucles imbriquées. Un `ANALYZE` juste après le `COPY` a réglé le problème. C'est un piège
classique des ETL.

## C.6 Limites

- Le nettoyage d'un mois se fait en mémoire (environ 3 millions de lignes) : il faudrait le découper
  par groupes de compteurs pour un parc de plusieurs millions de compteurs, ou passer à Spark.
- Les seuils (trou court ≤ 1 h, marge physique de 150 %) sont des hypothèses du projet.
- Les durées estimées des incidents dépendent du pas de 30 minutes des mesures (précision
  ± 30 min).
