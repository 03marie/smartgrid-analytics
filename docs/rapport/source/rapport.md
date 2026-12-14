# 1. Introduction

Un distributeur d'électricité a équipé ses clients de compteurs intelligents : ménages, commerces, industries et administrations. Chaque compteur envoie une mesure toutes les 30 minutes, ainsi que des événements (coupures, retours de tension, alertes de surconsommation). L'entreprise attend deux choses de ces données : suivre le réseau en temps réel et piloter son activité avec des indicateurs fiables.

Nous avons joué le rôle de la cellule Data de l'entreprise. Ce rapport présente la chaîne complète que nous avons construite, des bases NoSQL opérationnelles jusqu'aux tableaux de bord de la direction, puis les décisions que les données permettent d'éclairer.

**Périmètre.** Nous avons retenu l'option B du sujet : des données simulées, générées par notre propre simulateur. Le jeu couvre **2 000 compteurs** répartis dans **34 quartiers** de **4 régions** (Littoral, Atlantique, Ouémé, Borgou), de **juillet 2024 à décembre 2025**. Ces 18 mois permettent une comparaison sur un an pour le second semestre. Au total : **51,3 millions de mesures** et **41 214 coupures**. Le simulateur injecte volontairement des difficultés réalistes : valeurs aberrantes, trous de mesure, doublons, fraudes, pannes de compteur, zones au réseau fragile, effet des orages et révision tarifaire au 1ᵉʳ juillet 2025. Il conserve aussi une « vérité terrain », qui nous a permis de mesurer la qualité de nos détections.

**Environnement.** Tout tourne sur un ordinateur portable (Intel i5-7200U, 16 Go de RAM, SSD) : les services sous Linux avec Docker Compose, Power BI sous Windows. Le code complet, les scripts et le guide d'installation se trouvent dans le dépôt Git du projet.

# 2. Architecture de la solution

L'architecture suit les cinq couches d'un système d'information décisionnel : sources, préparation, entrepôt, datamarts, restitution. Le document d'architecture hybride y ajoute un **circuit temps réel**. Nous avons donc deux circuits qui partagent les mêmes données, mais pas le même rythme.

![Figure 1 : architecture de SmartGrid Analytics, avec ses deux circuits](img/architecture.png|16)

- **Le circuit temps réel** répond à la question « que se passe-t-il maintenant ? ». Les messages des compteurs passent par **Kafka**. Un moteur de règles met à jour l'état courant dans **Redis** et déclenche des alertes en quelques secondes.
- **Le circuit décisionnel** répond à la question « que s'est-il passé, et que faut-il décider ? ». Les mesures sont historisées dans **Cassandra**. Un ETL Python les nettoie et les charge chaque mois dans un **entrepôt PostgreSQL**. Des datamarts en tirent les indicateurs, restitués dans **Power BI**.

| Couche | Rôle | Technologie retenue |
|---|---|---|
| Sources opérationnelles | mesures et événements des compteurs, état courant | Kafka, Cassandra, Redis, fichiers CSV |
| Préparation | extraction, nettoyage, contrôles qualité | Python (pandas, psycopg), schéma `staging` |
| Entrepôt | historique intégré, modèle en flocon | PostgreSQL 16, schéma `dw` |
| Datamarts | agrégats et vues par domaine | vues matérialisées, schéma `mart` |
| Restitution | tableaux de bord et aide à la décision | Power BI Desktop |

Tous les services (Kafka, Cassandra, Redis, PostgreSQL) sont décrits dans un seul fichier `docker-compose.yml`. Une commande les démarre, et `make verifier` contrôle qu'ils répondent.

# 3. Bases NoSQL : Cassandra et Redis

## 3.1 Pourquoi deux bases NoSQL

Les deux bases répondent à des besoins opposés.

- **Cassandra conserve l'historique.** Le parc produit 96 000 mesures par jour, soit environ 51 millions sur 18 mois. Ces données ne sont jamais modifiées et sont relues selon des accès connus d'avance. Cassandra est conçue pour ce profil : écritures très rapides, montée en charge par ajout de nœuds, pas de point unique de défaillance.
- **Redis expose l'état courant.** L'exploitant doit savoir *maintenant* quels compteurs sont coupés et quelles alertes sont actives. Redis garde ces informations en mémoire et répond en moins d'une milliseconde. Il n'est pas la trace durable : son contenu se reconstruit à tout moment depuis Cassandra.

## 3.2 Modéliser Cassandra à partir des requêtes

Cassandra ne propose ni jointure ni filtrage libre efficace : une requête doit désigner **une partition** par sa clé complète. On inverse donc la démarche relationnelle. On liste d'abord les requêtes, puis on crée **une table par requête**, quitte à dupliquer des données. Deux règles guident le choix des clés : la **clé de partition** contient exactement ce que la requête fournit, et chaque partition doit rester **bornée** (moins de 100 000 lignes et 100 Mo).

| Requête | Table | Clé de partition | Tri (clustering) | Taille des partitions |
|---|---|---|---|---|
| Q1 : courbe de charge d'un compteur sur un jour | `mesures_par_compteur_jour` | (id_compteur, jour) | horodatage | 48 lignes |
| Q2 : compteurs d'une zone | `compteurs_par_zone` | id_zone | id_compteur | 33 à 82 lignes |
| Q3 : coupures d'une région un jour donné | `coupures_par_region_jour` | (région, jour) | horodatage, id_événement | 20 en moyenne, 254 au plus |
| Q4 : consommation journalière d'un client sur un mois | `conso_journaliere_client` | (id_client, mois) | jour, id_compteur | 28 à 93 lignes |
| Événements d'un compteur | `evenements_par_compteur` | (id_compteur, mois) | horodatage décroissant | 4 en moyenne |
| Incidents d'une zone | `incidents_par_zone` | (id_zone, mois) | date de début | 67 en moyenne |

**Q1 : pourquoi ajouter le jour à la clé ?** Avec le compteur seul, sa partition recevrait 17 520 lignes par an et grossirait sans fin. Elle deviendrait de plus en plus lente à lire, et le nœud qui l'héberge serait surchargé. Avec le jour, chaque partition est bornée à 48 lignes (environ 3 Ko), et la courbe d'une journée se lit en **une seule partition, déjà triée**. La stratégie de compaction *TimeWindowCompactionStrategy* est adaptée à ces séries temporelles écrites une seule fois.

**Les autres choix.**
- **Q2** déclare le quartier, la commune et la région en colonnes `STATIC` : ces valeurs, identiques pour tous les compteurs d'une zone, ne sont stockées qu'une fois par partition.
- **Q3** place l'identifiant de l'événement dans la clé : un événement reçu deux fois écrase la même ligne, ce qui rend l'écriture **idempotente**.
- **Q4** est un agrégat calculé au chargement. Sans cette table, il faudrait lire 30 partitions de Q1 par compteur et additionner côté application. Nous avons écarté le type `COUNTER`, qui n'est pas idempotent : un rechargement après une panne additionnerait deux fois les mêmes valeurs.

**Résultats observés.** Q3 renvoie 254 coupures dans le Littoral le 9 juillet 2025, jour d'orage. Q4 montre la Mairie de Cotonou avec un compteur à 0 kWh du 10 au 23 mars 2025 : c'est une panne de compteur injectée dans la simulation, exactement le type de cas que la détection d'anomalies doit signaler.

**Contre-exemple.** La requête `SELECT * FROM mesures_par_compteur_jour WHERE id_compteur = '…'` est refusée par Cassandra, car la clé de partition est incomplète. Pour y répondre, il faudrait parcourir tout le cluster. L'option `ALLOW FILTERING` forcerait ce parcours : acceptable en test, jamais en production.

## 3.3 Choix techniques du chargement

- **Idempotence.** Toutes les écritures sont des *upserts* sur la clé primaire. On peut relancer un chargement sans créer de doublons.
- **Lots par partition.** Les mesures sont envoyées par lots `UNLOGGED` de 48 lignes d'une même partition, que Cassandra applique comme une seule écriture. Mélanger des partitions dans un lot serait au contraire un anti-modèle.
- **Reprise sur incident.** Au premier chargement complet, Cassandra a renvoyé un `WriteTimeout` au cinquième mois : sur un seul nœud, les compactions ralentissent parfois les écritures. Comme les écritures sont idempotentes, le chargeur les rejoue sans risque (jusqu'à 6 fois) et limite à 32 le nombre de requêtes simultanées. Le chargement complet a pris **38 minutes**.
- **Réplication.** Le projet tourne sur un nœud, avec un facteur de réplication de 1. En production, nous recommandons `NetworkTopologyStrategy` avec un facteur de 3 et des lectures en `LOCAL_QUORUM`, pour perdre un nœud sans interruption.

## 3.4 Redis : l'état courant

| Besoin | Structure Redis | Justification |
|---|---|---|
| Dernière mesure et état d'un compteur | Hash `sg:compteur:{id}` | mise à jour d'un champ sans réécrire l'objet |
| Alertes actives | Hash avec TTL de 24 h | Redis supprime lui-même l'alerte expirée |
| Top 10 des consommateurs du jour | Sorted Set `sg:top:conso:{jour}` | classement maintenu à chaque écriture |
| Coupures en cours par zone | String avec `INCR` / `DECR` | opérations atomiques, sûres en parallèle |
| Incidents ouverts | Set + Hash | appartenance vérifiée en temps constant |

Redis est configuré avec la persistance AOF et la politique `noeviction` : si la mémoire est pleine, il refuse les écritures plutôt que d'effacer un état utile. Le script `reconstruire_redis.py` recalcule l'état complet à un instant donné à partir de Cassandra. À l'instant le plus chargé du second semestre 2025 (6 août, 12 h 30), il retrouve 180 compteurs coupés et 176 incidents actifs, en **8,6 secondes**, pour **2,2 Mo** de mémoire.

# 4. Circuit temps réel

## 4.1 Kafka comme colonne vertébrale

Kafka découple les producteurs (les compteurs, via une passerelle simulée) des consommateurs. Le moteur de règles et le service d'historisation lisent les mêmes messages, chacun à son rythme : si Cassandra ralentit, les alertes ne sont pas retardées.

| Topic | Partitions | Rétention | Contenu |
|---|---|---|---|
| `smartgrid.mesures` | 3 | 7 jours | mesures demi-horaires |
| `smartgrid.evenements` | 3 | 7 jours | coupures, retours de tension, surconsommations |
| `smartgrid.alertes` | 1 | 30 jours | alertes produites par le moteur |
| `smartgrid.rejets` | 1 | 30 jours | messages invalides et motif du rejet |

La **clé** de chaque message est l'identifiant du compteur. Tous les messages d'un compteur vont donc dans la même partition et sont lus dans l'ordre : une coupure est toujours traitée avant son retour de tension.

## 4.2 Règles et fiabilité

| Situation | Détection | Action |
|---|---|---|
| Coupure / retour de tension | événement du compteur | ouvre ou clôt un incident, met à jour la zone |
| Incident collectif | au moins 20 coupures dans une zone en moins de 10 min | une seule alerte ÉLEVÉE pour tout le groupe |
| Surconsommation | alerte du compteur | alerte MOYENNE, ÉLEVÉE au-delà de 140 % du seuil |
| Compteur silencieux | aucun message depuis 2 h | alerte de communication, sans conclure à une coupure |
| Chute anormale | 24 h glissantes sous 30 % de la référence, tension normale | signal « à investiguer » : fraude ou panne possible |

La fiabilité repose sur quatre mécanismes :
- **Au moins une fois, sans double effet.** Les offsets Kafka ne sont validés qu'après traitement. Chaque identifiant de message traité est mémorisé dans Redis, dans la même transaction que ses effets : un message relu après une panne est ignoré.
- **Événements tardifs.** Les décisions s'appuient sur l'heure de production du message, pas sur son heure d'arrivée. Une mesure plus ancienne que l'état connu ne l'écrase pas.
- **Messages invalides isolés.** Un JSON tronqué, un champ manquant ou un compteur inconnu part dans `smartgrid.rejets` avec son motif, et le traitement continue.
- **Cycle de vie des alertes.** Détection, création (Redis et Cassandra), envoi (console et SMS simulé pour la gravité ÉLEVÉE), puis acquittement par un responsable.

## 4.3 Résultats de la démonstration

Nous avons rejoué la journée du 6 août 2025, de 6 h à 18 h : 12 heures simulées en 2 min 22 s.
- **47 055 mesures** et 448 événements publiés, tous historisés dans Cassandra.
- **44 messages invalides injectés, 44 isolés**, et 7 doublons ignorés.
- 4 incidents collectifs, signalés chacun par **une seule** alerte ÉLEVÉE ; 20 alertes envoyées au total.
- Le moteur était un peu plus lent que l'envoi : jusqu'à **5 700 messages** ont attendu dans Kafka, puis ce retard a été résorbé en une quinzaine de secondes, **sans aucune perte**. C'est le rôle de tampon de Kafka.

Les incidents clos en temps réel ont été retrouvés dans le calcul par lots avec des durées identiques. Le recalcul par lots fait toutefois référence pour l'entrepôt : il intègre les coupures arrivées en retard, que le temps réel ne pouvait pas encore connaître.

# 5. Entrepôt de données

## 5.1 Pourquoi un entrepôt en plus de Cassandra

Cassandra répond très vite à des questions **connues d'avance**, partition par partition. Les décideurs posent au contraire des questions **transversales et imprévues** : la consommation par région et par mois, le croisement segment × tranche horaire, l'évolution sur un an. Ces questions demandent des jointures, des agrégations sur des millions de lignes et un historique cohérent des prix et des statuts. C'est le rôle de l'entrepôt PostgreSQL.

## 5.2 Tables de faits et grain

| Table de faits | Type | Une ligne = | Mesures |
|---|---|---|---|
| `fait_consommation` | snapshot périodique | la consommation d'un compteur pendant une demi-heure | kWh, montant estimé, tension, qualité |
| `fait_incidents` | transactionnelle | une coupure subie par un compteur | durée, clients impactés, groupe |

Pour les incidents, nous avons retenu le grain le plus fin : **la coupure vue par un point de livraison**. Les coupures simultanées d'une même zone partagent un identifiant de groupe, qui représente l'incident collectif. On peut ainsi compter les incidents (par groupe) et mesurer l'impact sur les clients, indispensable au SAIDI et au SAIFI.

## 5.3 Dimensions : un modèle en flocon

![Figure 2 : modèle de l'entrepôt (schéma dw), en flocon](../smartgrid-analytics/docs/modele/modele_entrepot.png|11.5)

| Dimension | Particularité |
|---|---|
| `dim_date`, `dim_temps` | générées par script ; jours fériés du Bénin ; 48 demi-heures avec tranche, heures pleines ou creuses, pointe du soir |
| `dim_compteur` | **SCD type 2 sur le statut** (actif, suspendu, en maintenance, résilié) |
| `dim_client` → `dim_type_client` | flocon : le segment est une dimension à part |
| `dim_zone` → `dim_region` | flocon : quartier → commune → région |
| `dim_tarif` | **SCD type 2 sur les prix** (révision du 1ᵉʳ juillet 2025) |
| `dim_meteo` | une ligne par ville et par heure |

Les hiérarchies Client → Segment et Zone → Région sont normalisées, comme le demande le sujet. Les faits portent en plus les clés du client et de la zone : ce raccourci évite à Power BI une longue chaîne de filtres. Les faits ne référencent jamais les codes des sources, mais des **clés de substitution** entières : c'est indispensable au SCD type 2, puisqu'un même compteur peut avoir plusieurs versions.

## 5.4 Historiser avec le SCD type 2

Chaque version est valable sur une période `[date_debut, date_fin[`. La version courante a pour fin le 31/12/9999. Un index unique partiel garantit au plus une version courante par compteur. Les fonctions `dw.scd2_compteur` et `dw.scd2_tarif` ferment l'ancienne version et créent la nouvelle ; elles sont idempotentes.

| Compteur | Statut | Début | Fin | Courant |
|---|---|---|---|---|
| CPT-TEST | ACTIF | 2023-08-17 | 2025-03-24 | non |
| CPT-TEST | EN_MAINTENANCE | 2025-03-24 | 2025-03-25 | non |
| CPT-TEST | ACTIF | 2025-03-25 | 9999-12-31 | oui |

Ce test reproduit l'histoire du compteur de la Mairie de Cotonou : bloqué à 0 kWh, remplacé le 24 mars, puis remis en service.

## 5.5 Optimisation physique

- **Partitionnement mensuel** de `fait_consommation` (18 partitions et une partition par défaut). Une requête sur un mois ne lit qu'une partition ; un mois se recharge ou s'archive sans toucher au reste.
- **Clés étrangères posées après le chargement initial.** Vérifier 51 millions de lignes une par une serait très lent : PostgreSQL les vérifie en une seule passe ensembliste (812 s sur notre machine). Elles s'appliquent ensuite aux chargements suivants.
- **Robustesse.** Montants en `numeric` (pas d'erreur d'arrondi), contraintes `CHECK` sur les domaines, colonne `qualite` et identifiant du lot ETL sur chaque fait.

# 6. Processus ETL

## 6.1 Principe

L'ETL est écrit en Python. Il extrait les données, applique les règles de nettoyage qui demandent un calcul ligne à ligne, puis copie le résultat dans le schéma `staging` avec la commande `COPY`. Les jointures, l'attribution des clés de substitution et le chargement sont faits **dans PostgreSQL**, en une seule passe. Chaque mois forme un **lot**, tracé dans `etl.etl_log`.

- **Extraction.** Les référentiels CSV sont copiés tels quels. Les mesures sont lues dans Cassandra **partition par partition** (compteur, jour) : toutes les clés sont connues d'avance, ce qui correspond exactement à l'accès prévu par la table Q1. Jamais d'`ALLOW FILTERING`.
- **Chargement.** Les dimensions d'abord, puis les faits. Pour chaque mois, l'ETL **vide la partition puis la remplit** : recharger un mois ne crée jamais de doublon. Sans option, il ne charge que les mois qui n'ont pas encore de lot réussi : c'est le **chargement incrémental**.

## 6.2 Politique de qualité des données

| Problème | Traitement | Marquage |
|---|---|---|
| Doublon (même compteur, même demi-heure) | on garde la dernière mesure reçue | — |
| Valeur aberrante (kWh négatif, au-delà de 150 % de la puissance souscrite, tension hors 0–400 V) | interpolée si encadrée par deux valeurs valides, sinon écartée | `CORRIGE` |
| Trou court (1 h au plus) | interpolation linéaire | `INTERPOLE` |
| Trou long (plus d'1 h) | laissé vide, mais compté | — |

**Pourquoi ne pas tout interpoler ?** Un silence de plusieurs heures peut signaler une panne ou une coupure de communication. Le combler inventerait une consommation et masquerait le problème au responsable technique. La colonne `qualite` permet à toute analyse d'exclure les valeurs reconstituées.

## 6.3 Contrôles et résultats

Neuf contrôles sont calculés à chaque lot : volumes source et cible, somme de contrôle des kWh, taux de valeurs manquantes et aberrantes, doublons, compteurs inconnus, incidents et montants. Un lot avec un contrôle en erreur est marqué en échec et sera rechargé.

| Contrôle (mars 2025) | Source | Entrepôt | Statut |
|---|---|---|---|
| Lignes préparées → chargées | 2 887 972 | 2 887 972 | OK |
| Somme de contrôle des kWh | 1 320 614,468 | 1 320 614,468 | OK |
| Valeurs manquantes | 9 258 sur 2 888 592 | 0,32 % | OK |
| Valeurs aberrantes | 565, dont 564 corrigées | 0,02 % | OK |
| Incidents | 1 930 | 1 930 | OK |

**Bilan complet : 18 lots sur 18 réussis**, sans aucun contrôle en erreur. L'entrepôt contient **51 318 321 faits** de consommation, dont 153 547 valeurs interpolées et 9 925 corrigées, et 41 214 incidents. Le taux de valeurs manquantes reste stable, autour de 0,3 % par mois.

**Un incident instructif.** Au premier essai, le chargement d'un mois prenait plus de 3 minutes au lieu de 25 secondes. PostgreSQL utilisait encore les statistiques de la table de staging vide et choisissait un mauvais plan d'exécution. Un `ANALYZE` juste après le `COPY` a réglé le problème : c'est un piège classique des ETL.

# 7. Analyse décisionnelle

## 7.1 Besoins des décideurs

| Décideur | Décisions à éclairer | Questions principales | Tableau de bord |
|---|---|---|---|
| Directeur général | investissements, tarifs, objectifs annuels | La demande progresse-t-elle ? Quelle région prioriser ? | Stratégique |
| Directeur commercial | offres par segment, heures creuses | Qui consomme quand ? Quel segment porte la pointe ? | Commercial |
| Responsable technique | maintenance, priorités d'intervention | Où le réseau est-il fragile ? Les coupures suivent-elles la météo ? | Technique |
| Responsable des pertes | contrôles de compteurs | Quels compteurs vérifier cette semaine ? | Opérationnel |

## 7.2 Indicateurs clés

Les fiches complètes (définition, formule, source, fréquence, seuils, limites) figurent dans le dépôt. Les objectifs et les seuils sont des **hypothèses de travail**, à faire valider par la direction.

| Indicateur | Formule | Valeur 2025 | Objectif |
|---|---|---|---|
| Consommation | Σ kWh / 1 000 | 14 727 MWh | suivre la prévision |
| Variation sur un an | (N − N-1) / N-1, mois comparables | +4,6 % (second semestre) | +2 % à +8 % |
| Chiffre d'affaires estimé | Σ kWh × prix valable à la date | 1 672 M FCFA | budget N-1 + 8 % |
| Facteur de pointe | conso moyenne 18 h–22 h / moyenne de la journée | 1,10 | 1,10 au plus |
| Part des heures creuses | conso 22 h–6 h / conso totale | 17,5 % | 20 % au moins |
| SAIDI | Σ (durée × clients coupés) / nb de clients | 22,4 h par client | 20 h au plus |
| SAIFI | Σ clients coupés / nb de clients | 14,7 coupures par client | 12 au plus |
| Compteurs suspects | compteurs signalés / compteurs actifs | 58 sur 18 mois ; 0 à 0,4 % par mois | moins de 0,5 % par mois |

## 7.3 Analyses OLAP en SQL

Les six requêtes du sujet sont dans `sql/decisionnel/02_requetes_olap.sql`.

- **ROLLUP région → zone → mois.** Le Littoral consomme le plus en 2025 (5 769 MWh, **39 %** du total), devant l'Atlantique (3 659), l'Ouémé (3 185) et le Borgou (2 114).
- **CUBE segment × tranche horaire.** L'industrie pèse 45 % de l'énergie, avec une charge presque plate. Les **ménages** concentrent leur consommation sur la pointe du soir : c'est la cible naturelle d'une offre en heures creuses.
- **CORR température × consommation.** Sur les jours ouvrés, la corrélation journalière est positive pour tous les segments : 0,38 pour les administrations (climatisation), 0,30 pour les ménages, 0,27 pour les commerces, 0,23 pour l'industrie. À l'échelle horaire, les valeurs plus fortes mêlent la chaleur et les horaires d'ouverture : corrélation n'est pas causalité.
- **RANK des zones par SAIDI.** Le classement fait ressortir les **six zones fragiles** du réseau : Attakè (76 h par client), Fidjrossè (55 h), Jéricho (53 h), Tankpè (45 h), Ganhi (43 h) et Vèdoko (33 h).

**Détection d'anomalies.** La règle du sujet signale un compteur dont la consommation hebdomadaire chute de plus de 70 % par rapport aux 4 semaines précédentes. Nous l'avons évaluée sur la vérité terrain du simulateur, puis améliorée.

| Règle | Signalés | Vrais positifs | Faux positifs | Précision | Rappel |
|---|---|---|---|---|---|
| Règle du sujet | 100 | 58 | 42 | 58 % | 96,7 % |
| Règle retenue : semaines complètes, compteur actif | 58 | 58 | 0 | **100 %** | 96,7 % |

Sur les 42 fausses alertes de la règle brute, 41 concernent des compteurs **suspendus pour impayé ou résiliés** : c'est le SCD type 2 sur le statut qui permet de les écarter.

## 7.4 Performance : vues matérialisées et partitionnement

| Variante de la requête ROLLUP | Partitions lues | Lignes agrégées | Temps |
|---|---|---|---|
| Table de faits, filtre sur l'année de `dim_date` | 18 sur 18 | 34,4 M | 123,1 s |
| Table de faits, filtre direct sur `id_date` | 12 sur 18 | 34,4 M | 125,6 s |
| Vue matérialisée `mart.conso_mois_zone` | — | 408 | **0,83 ms** |

La vue matérialisée rend la requête environ **150 000 fois plus rapide** : elle lit 408 lignes pré-agrégées au lieu de 34 millions. Le prix à payer est un rafraîchissement après chaque ETL. L'élagage des partitions n'agit que si le filtre porte directement sur la clé de partitionnement ; ici, le gain est nul, car le coût est dominé par le tri de 34 millions de lignes. Le partitionnement sert surtout aux requêtes courtes et à la maintenance ; les agrégats annuels relèvent des vues matérialisées.

# 8. Tableaux de bord Power BI

## 8.1 Modèle sémantique

Power BI n'importe pas les 51 millions de mesures, mais un schéma dédié, `bi`, d'environ **3 millions de lignes** : la consommation agrégée par jour, demi-heure, zone et segment, les incidents, la liste des compteurs à contrôler et la courbe détaillée des seuls compteurs signalés. Les tableaux de bord restent fluides sur un ordinateur portable, sans perte d'information pour les décideurs.

![Figure 3 : modèle sémantique Power BI (vue Modèle)](img/06_modele.png|15)

Les 18 relations vont toutes de 1 vers plusieurs, avec un filtrage dans un seul sens ; nous les avons créées par un script TMDL. Les **45 mesures DAX** sont rangées en six dossiers. Deux choix méritent d'être soulignés :
- **N-1 à périmètre comparable** : 2025 n'est comparée qu'aux mois qui existent aussi en 2024. Sans ce garde-fou, la variation affichée serait de +110 %.
- **Indice de charge** : la consommation de chaque demi-heure rapportée à la moyenne de son propre segment. Les ménages et l'industrie deviennent comparables sur un même graphique.

Chaque page respecte les règles du sujet : 5 à 7 visuels, indicateurs principaux en haut, segments cohérents, titres qui donnent le message, couleurs vert, orange ou rouge selon les seuils.

## 8.2 Vue stratégique (Direction générale)

![Figure 4 : page Stratégique, année 2025](img/01_strategique.png|15)

La demande progresse de **4,6 %** sur un an, dans la fourchette attendue. Le chiffre d'affaires estimé atteint **1 672 M FCFA**, porté d'abord par l'industrie. Le SAIDI (22,4 h) et le SAIFI (14,7) sont en orange : au-dessus des objectifs, sans atteindre le seuil rouge. Le Littoral cumule la plus forte consommation et le SAIDI le plus élevé : c'est la région à prioriser.

## 8.3 Vues tactiques (commercial et technique)

![Figure 5 : page Commercial, profils de charge par segment](img/02_commercial.png|15)

À la pointe du soir, un ménage consomme **1,9 fois** sa moyenne, alors que les administrations ne consomment presque plus rien. Seules **17,5 %** de l'énergie passent en heures creuses, sous l'objectif de 20 %. La matrice montre que la journée et l'après-midi concentrent 52 % de l'énergie.

![Figure 6 : page Technique, zones fragiles et effet de la météo](img/03_technique.png|15)

Six quartiers sur 34 concentrent **41 %** des minutes de coupure. Les coupures passent d'environ 1 700 par mois en saison sèche à près de 3 000 en mai, juin et octobre. La durée moyenne d'une coupure est de 91,5 minutes en 2025.

## 8.4 Vue opérationnelle (contrôle des pertes)

![Figure 7 : page Opérationnel, liste des compteurs à contrôler](img/04_operationnel.png|15)

La page liste les **58 compteurs** à contrôler, triés par baisse de consommation, et indique où envoyer les équipes. Un clic droit sur un compteur ouvre sa courbe de charge (page de descente).

![Figure 8 : courbe de charge du compteur CPT-000048, ouverte par descente](img/05_courbe_charge.png|15)

Pour ce ménage, la consommation tombe à zéro pendant environ deux semaines fin juin 2025, alors que la tension reste normale, vers 227 V. Le courant arrivait, mais le compteur n'a rien compté : c'est le profil d'une fraude ou d'un compteur défaillant, et non d'une coupure.

# 9. Recommandations

1. **Maintenance préventive ciblée.** Programmer l'entretien des six quartiers fragiles (Attakè, Fidjrossè, Jéricho, Tankpè, Ganhi, Vèdoko) avant chaque saison des pluies, en mars et en septembre. Ils concentrent 41 % des minutes de coupure : c'est le levier le plus direct pour ramener le SAIDI vers 20 h.
2. **Offre tarifaire « soir » pour les ménages.** Rendre la tranche 18 h–22 h plus chère et la nuit moins chère, avec une campagne d'information. L'objectif est d'atteindre 20 % de consommation en heures creuses et de soulager la pointe du réseau.
3. **Tournée de contrôle des 58 compteurs.** Commencer par les plus fortes baisses et regrouper les visites par quartier. Le résultat de chaque visite met à jour le statut du compteur, ce qui permettra de mesurer la précision réelle de la détection.
4. **Validation des seuils.** Faire valider par la direction les objectifs proposés (20 h, 12 coupures, 20 % d'heures creuses), puis les inscrire dans les fiches KPI.

# 10. Questions de réflexion

## 10.1 Pourquoi Cassandra interdit-il les jointures, alors que l'entrepôt en a besoin ?

Cassandra répartit les données entre les nœuds selon un hachage de la clé de partition. Une jointure obligerait à rassembler des lignes stockées sur des nœuds différents, avec un volume et un temps de réponse imprévisibles. Or Cassandra promet l'inverse : une latence faible et constante, quelle que soit la taille du cluster, parce que chaque requête lit une seule partition. Elle reporte donc le travail au moment de l'écriture : on duplique les données dans une table par requête.

L'entrepôt a un objectif opposé : répondre à des questions **imprévues**, qui croisent les faits avec plusieurs dimensions. Le modèle en flocon est conçu pour ces jointures : une grande table de faits et des dimensions petites, sur lesquelles l'optimiseur de PostgreSQL choisit le meilleur plan. Les deux bases ne se concurrencent pas : elles se complètent.

## 10.2 Pourquoi ne pas faire les tableaux de bord directement sur Cassandra ?

- **Les agrégats deviendraient des parcours complets.** La consommation annuelle par région demanderait de lire toutes les partitions, soit plus d'un million, avec `ALLOW FILTERING`. Notre requête ROLLUP agrège déjà 34 millions de lignes dans PostgreSQL.
- **Ni jointure ni regroupement libre.** Croiser une mesure avec le segment du client, la météo ou le tarif est impossible côté Cassandra.
- **Pas d'historique des dimensions.** Le statut d'un compteur ou le prix à une date donnée relèvent du SCD type 2 de l'entrepôt.
- **Des données brutes.** Cassandra garde les doublons et les valeurs aberrantes telles que reçues. Le nettoyage et les contrôles qualité sont faits par l'ETL.
- **Un risque pour l'exploitation.** Des requêtes analytiques lourdes ralentiraient le cluster qui reçoit les écritures des compteurs.

## 10.3 Quelle différence entre une table de faits transactionnelle et un snapshot périodique ?

Une table **transactionnelle** enregistre un événement au moment où il se produit. Notre `fait_incidents` en est un exemple : une ligne par coupure, à des dates irrégulières, et rien quand il ne se passe rien. Son volume dépend de l'activité, et ses mesures (durée, clients impactés) s'additionnent librement.

Un **snapshot périodique** enregistre une mesure à intervalle régulier, qu'il se passe quelque chose ou non. Notre `fait_consommation` en est un exemple : une ligne par compteur et par demi-heure, même si la consommation vaut 0. Son volume est prévisible (96 000 lignes par jour) et la grille complète permet de repérer les mesures manquantes. Les kWh s'additionnent dans le temps, mais une mesure d'état comme la tension ne s'additionne pas : on en calcule une moyenne.

## 10.4 Que se passerait-il sans SCD type 2 sur le tarif lors d'un changement de prix ?

Avec une simple mise à jour du prix au 1ᵉʳ juillet 2025, **toutes les consommations passées seraient revalorisées au nouveau prix**. 10 kWh consommés en heures pleines le 30 juin vaudraient 1 210 FCFA au lieu de 1 150 FCFA, et le chiffre d'affaires du premier semestre 2025 serait surestimé d'environ 5 %. Les rapports déjà publiés deviendraient faux après coup. La comparaison sur un an mélangerait aussi l'effet prix et l'effet volume : nous ne pourrions plus expliquer que la hausse du chiffre d'affaires du second semestre (+9,5 %) combine une hausse des volumes et la révision tarifaire. Avec le SCD type 2, chaque fait pointe vers la version du tarif valable à sa date : le montant reste **figé au prix du moment**.

## 10.5 Comment un décideur utiliserait-il concrètement le tableau de bord opérationnel ?

Chaque lundi matin, la responsable du contrôle des pertes ouvre la page Opérationnel :
1. Elle filtre sa région et lit la carte en haut à gauche : le nombre de compteurs à contrôler.
2. Le graphique « Où envoyer les équipes ? » lui montre les quartiers qui concentrent les cas, par exemple Dantokpa et Fidjrossè : elle organise une tournée par quartier.
3. Pour chaque compteur de la liste, triée par baisse, un clic droit ouvre sa courbe de charge. Si la consommation tombe à zéro alors que la tension reste normale, elle envoie un technicien : fraude ou panne de compteur probable. Si la tension tombe aussi, il s'agit d'une coupure : pas de contrôle à faire.
4. Après la visite, le statut du compteur est mis à jour (en maintenance, puis actif). Le compteur sort de la liste et l'historique garde la trace de l'intervention.

Le tableau de bord transforme ainsi une liste de 2 000 compteurs en une feuille de route hebdomadaire de quelques dizaines de visites, justifiées par une courbe.

## 10.6 Quelles limites ont nos indicateurs, et comment les fiabiliser ?

| Limite | Effet | Comment la réduire |
|---|---|---|
| Données simulées | les chiffres valident la méthode, pas l'état réel du réseau | raccorder les données réelles des compteurs |
| 419 coupures sans retour de tension reçu | durée estimée, à ± 30 min | signaler ces durées (colonne dédiée), réduire le pas de mesure |
| 0,3 % de valeurs interpolées | consommation légèrement reconstituée | colonne `qualite` : analyses possibles sans ces valeurs |
| Comparaison sur un an limitée au second semestre | pas encore de vision annuelle complète | elle le deviendra avec 2026 |
| Seuils et objectifs supposés | statuts vert, orange, rouge à confirmer | validation par la direction, inscrite dans les fiches KPI |
| Chiffre d'affaires estimé | hors abonnements, taxes et impayés | rapprochement mensuel avec la facturation |
| Taux de compteurs suspects | 2,9 % sur 18 mois, mais 0 à 0,4 % par mois : la période change la lecture | toujours afficher la période ; mesurer la précision réelle avec le retour des visites |

D'autres garde-fous sont déjà en place : neuf contrôles qualité automatiques à chaque chargement, des chiffres recoupés entre SQL et Power BI (SAIDI, SAIFI, consommation), et une vérité terrain pour mesurer la détection. Un léger écart reste à éclaircir sur la variation annuelle : Power BI affiche +4,6 %, la requête SQL mensuelle +4,7 %.

# 11. Limites et perspectives

- **Passage à l'échelle.** Le projet tourne sur un seul nœud par service. Pour des millions de compteurs, il faudrait un cluster Cassandra à 3 nœuds au moins, plusieurs instances du moteur de règles et un ETL distribué (Spark, par exemple).
- **Sécurité.** Il n'y a ni chiffrement ni authentification entre les services : c'est indispensable en production.
- **Détection des fraudes.** La règle hebdomadaire laisse passer deux pannes courtes. Un modèle d'apprentissage entraîné sur les résultats des visites pourrait affiner la détection.
- **Fréquence des mesures.** Avec un pas de 30 minutes, une coupure courte ou une surconsommation ne se voit pas à la seconde ; un pas de 15 minutes améliorerait la précision des indicateurs.

# Conclusion

Nous avons construit une chaîne décisionnelle complète. Les bases NoSQL absorbent le flux des compteurs et l'état du réseau en temps réel. L'ETL nettoie et contrôle les données. L'entrepôt en flocon conserve un historique fiable grâce au SCD type 2. Les tableaux de bord traduisent ces données en décisions pour chaque niveau de l'entreprise.

Le projet nous a surtout appris que chaque outil a sa place. Cassandra excelle pour des accès connus d'avance, l'entrepôt pour des questions imprévues, Redis pour l'instant présent. Les choix les plus utiles ont souvent été les plus simples : borner une partition, rendre une écriture idempotente, ajouter le statut du compteur à une règle de détection.

Les données racontent une histoire claire : une demande qui progresse, un réseau fragile dans six quartiers, une pointe du soir portée par les ménages et des pertes repérables. Trois actions ciblées permettraient d'agir sur chacun de ces points.
