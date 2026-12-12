# Partie B : entrepôt de données (brouillon de la section du rapport)

> Brouillon à relire et à s'approprier. Schéma : `docs/modele/modele_entrepot.png`.
> Dictionnaire de données complet : `docs/modele/dictionnaire_donnees.md`. **[CAPTURE]** marque
> les emplacements des captures.

## B.1 Pourquoi un entrepôt en plus de Cassandra

Cassandra répond très vite à des questions **connues d'avance**, posées sur une partition à la
fois. Les décideurs posent au contraire des questions **transversales et imprévues** : la
consommation par région et par mois, le croisement segment × tranche horaire, l'évolution par
rapport à l'an dernier. Ces questions demandent des jointures, des agrégations sur des millions de
lignes et un historique cohérent (prix, statuts). C'est le rôle de l'entrepôt PostgreSQL, organisé
en modèle dimensionnel.

## B.2 Grain et tables de faits

| Table de faits | Type | Grain (une ligne =) | Mesures |
|---|---|---|---|
| `fait_consommation` | snapshot périodique | la consommation d'un compteur pendant une demi-heure | `kwh`, `montant_estime`, `est_heure_pleine` (et la tension, indicateur de qualité) |
| `fait_incidents` | transactionnelle | une coupure subie par un compteur | `duree_minutes`, `nb_clients_impactes` |

**Choix du grain de `fait_incidents`.** Le sujet demande « une ligne = une coupure ». Nous l'avons
fixée au niveau le plus fin, **la coupure vue par un point de livraison**. Les coupures simultanées
d'une même zone partagent un `id_groupe`, qui correspond à l'incident collectif. On peut ainsi
analyser à la fois l'incident (en regroupant par `id_groupe`) et l'impact client, indispensable pour
le SAIDI et le SAIFI :

- SAIDI = Σ (`duree_minutes` × `nb_clients_impactes`) / nombre de clients ;
- SAIFI = Σ `nb_clients_impactes` / nombre de clients.

Un grain plus grossier (une ligne par incident collectif) obligerait à choisir une durée unique pour
des dizaines de clients, et empêcherait de filtrer par segment de clientèle.

## B.3 Dimensions : un modèle en flocon

| Dimension | Clé | Particularité |
|---|---|---|
| `dim_date` | AAAAMMJJ | **générée par script** (2024 à 2026) ; jours fériés du Bénin marqués par l'ETL |
| `dim_temps` | 0 à 47 | **48 demi-heures générées** ; tranche, heures pleines/creuses, pointe du soir |
| `dim_compteur` | substitution | **SCD type 2 sur le statut** |
| `dim_client` → `dim_type_client` | substitution | flocon : le segment est une dimension à part |
| `dim_zone` → `dim_region` | stable | flocon : hiérarchie géographique quartier → commune → région |
| `dim_tarif` | substitution | **SCD type 2 sur les prix** (révision du 1ᵉʳ juillet 2025) |
| `dim_meteo` | substitution | une ligne par ville et par heure ; rattachée par date et heure |

**Flocon ou étoile ?** Les hiérarchies Client → Segment et Zone → Région sont normalisées (flocon),
comme le demande le sujet : un segment ou une région n'est décrit qu'une fois. En revanche, les
faits portent **en plus** `id_client` et `id_zone`, bien que l'on puisse les retrouver via le
compteur. Ce « raccourci » évite à Power BI une chaîne de filtres Fait → Compteur → Client
(relations ambiguës, filtres plus lents). C'est un compromis courant et assumé.

**Clés de substitution.** Les faits ne référencent jamais les codes des sources (`CPT-000001`),
mais des clés entières générées par l'entrepôt. C'est indispensable pour le SCD type 2, car un
même compteur possède plusieurs versions, donc plusieurs clés. Cela isole aussi l'entrepôt des
changements de codification des sources, et les jointures sur des entiers sont plus rapides.

## B.4 Dimensions à évolution lente (SCD type 2)

Une version est valable sur `[date_debut, date_fin[` (fin exclue). La version courante a
`date_fin = 9999-12-31` et `est_courant = true`. Un index unique partiel garantit **au plus une
version courante** par compteur et par tarif. Les fonctions `dw.scd2_compteur` et `dw.scd2_tarif`
appliquent un changement : elles ferment l'ancienne version et créent la nouvelle. Elles sont
idempotentes, car rejouer le même état ne crée pas de version. Les attributs non suivis (modèle,
puissance) sont simplement corrigés (type 1).

Démonstration (`sql/entrepot/tests_scd2.sql`) **[CAPTURE]** :

| id | Compteur | Statut | Début | Fin | Courant |
|---|---|---|---|---|---|
| 1 | CPT-TEST | ACTIF | 2023-08-17 | 2025-03-24 | non |
| 2 | CPT-TEST | EN_MAINTENANCE | 2025-03-24 | 2025-03-25 | non |
| 3 | CPT-TEST | ACTIF | 2025-03-25 | 9999-12-31 | oui |

C'est exactement l'histoire du compteur de la Mairie de Cotonou dans nos données : bloqué à
0 kWh, remplacé le 24 mars, puis remis en service.

**Que se passerait-il sans SCD type 2 sur le tarif ?** (question de réflexion) Avec une simple mise
à jour du prix au 1ᵉʳ juillet 2025, toutes les consommations passées seraient revalorisées au nouveau
prix. 10 kWh consommés en heures pleines le 30 juin vaudraient 1 210 FCFA au lieu de 1 150 FCFA, et
le chiffre d'affaires du premier semestre 2025 serait surestimé d'environ 5 %. Les rapports déjà
publiés deviendraient faux après coup, et la comparaison N / N-1 mélangerait l'effet prix et
l'effet volume. Avec le SCD2, chaque fait pointe vers la version du tarif valable à sa date. Le
montant est donc **figé au prix du moment**.

## B.5 Partitionnement de `fait_consommation`

La table est partitionnée par mois (`PARTITION BY RANGE (id_date)`), avec 18 partitions de
juillet 2024 à décembre 2025 et une partition par défaut qui sert de filet de sécurité. La fonction
`dw.creer_partition_mois` permet à l'ETL de créer la partition d'un nouveau mois. Les bénéfices :

- **élagage de partitions** (*partition pruning*) : une requête sur mars 2025 ne lit qu'environ
  1/18ᵉ de la table ;
- **chargement et rechargement** d'un mois limités à sa partition ; un mois ancien peut être archivé
  (`DETACH PARTITION`) sans toucher au reste ;
- **maintenance** (`VACUUM`, `ANALYZE`, index) partition par partition.

La clé de partitionnement fait obligatoirement partie de la clé primaire :
`(id_date, id_temps, id_compteur)`, qui correspond exactement au grain.

**Contraintes posées après le chargement initial.** Charger 51 millions de lignes avec 7 clés
étrangères et un index secondaire actifs ferait vérifier chaque ligne une par une. Le script
`05_apres_chargement.sql` les ajoute après le premier chargement : PostgreSQL les vérifie alors en
une seule passe ensembliste, beaucoup plus rapide. Elles s'appliquent ensuite aux chargements
incrémentaux.

## B.6 Choix techniques complémentaires

- Montants en `numeric`, jamais en flottant : il n'y a pas d'erreur d'arrondi sur des sommes de
  millions de lignes.
- Contraintes `CHECK` sur les domaines (statuts, segments, kWh ≥ 0, humidité entre 0 et 100) :
  l'entrepôt refuse les valeurs impossibles, même si l'ETL en laissait passer une.
- Colonne `qualite` (MESURE, INTERPOLE, CORRIGE) sur chaque fait : on sait quelles valeurs ont été
  reconstituées par l'ETL (exigence du document d'architecture).
- Colonne `id_lot` : chaque ligne est rattachée au lot ETL qui l'a chargée (`etl.etl_log`).
- Un rôle `lecteur_bi` en lecture seule est utilisé par Power BI.
