# Partie A : bases NoSQL (brouillon de la section du rapport)

> Brouillon à relire et à s'approprier. Les chiffres viennent du jeu de données simulé
> (2 000 compteurs, juillet 2024 à décembre 2025). Les captures d'écran restent à insérer
> aux emplacements marqués **[CAPTURE]**.

## A.1 Rôle des deux bases dans l'architecture

SmartGrid Analytics utilise deux bases NoSQL pour des besoins opposés.

- **Cassandra conserve l'historique.** Les compteurs produisent un flux continu d'écritures
  (2 000 compteurs × 48 mesures par jour, soit 96 000 lignes par jour et environ 51 millions sur
  18 mois). Ces données ne sont jamais modifiées et sont relues selon des accès connus à l'avance.
  Cassandra est conçue pour ce profil : écritures très rapides (en mémoire, puis ajout séquentiel
  sur disque), montée en charge horizontale par ajout de nœuds, et absence de point unique de
  défaillance.
- **Redis expose l'état courant.** Le tableau de bord opérationnel doit savoir *maintenant* quels
  compteurs sont coupés, quelles alertes sont actives et qui consomme le plus aujourd'hui. Redis
  garde ces informations en mémoire et y répond en moins d'une milliseconde. Il n'est pas la trace
  durable : son contenu peut être reconstruit à tout moment depuis Cassandra (§ A.5).

## A.2 Démarche de modélisation Cassandra : partir des requêtes

En relationnel, on modélise les entités puis on écrit les requêtes avec des jointures. Cassandra ne
propose ni jointure ni filtrage libre efficace : une requête doit désigner **une partition** par sa
clé complète. On inverse donc la démarche : on liste les requêtes, puis on crée **une table par
requête**, quitte à dupliquer des informations (dénormalisation). Le stockage est bon marché ;
un parcours de tout le cluster ne l'est pas.

Deux règles guident le choix des clés :
1. la **clé de partition** contient exactement ce que la requête fournit en égalité, et elle répartit
   les données uniformément entre les nœuds ;
2. une partition doit rester **bornée** (repère courant : moins de 100 000 lignes et moins de
   100 Mo). La **clé de clustering** fixe l'ordre de tri à l'intérieur de la partition.

## A.3 Les tables et la justification de leurs clés

| Requête | Table | Clé de partition | Clustering | Taille mesurée des partitions |
|---|---|---|---|---|
| Q1 : courbe de charge d'un compteur sur une journée | `mesures_par_compteur_jour` | (id_compteur, jour) | horodatage ↑ | 48 lignes (≈ 1,1 million de partitions) |
| Q2 : compteurs d'une zone | `compteurs_par_zone` | id_zone | id_compteur | 33 à 82 lignes (34 partitions) |
| Q3 : coupures d'une région un jour donné | `coupures_par_region_jour` | (nom_region, jour) | horodatage ↑, id_evenement | 20 en moyenne, 254 au maximum |
| Q4 : consommation journalière d'un client sur un mois | `conso_journaliere_client` | (id_client, mois) | jour ↑, id_compteur | 28 à 93 lignes |
| Historique des événements d'un compteur | `evenements_par_compteur` | (id_compteur, mois) | horodatage ↓, id_evenement | 4 en moyenne, 126 au maximum |
| Incidents d'une zone | `incidents_par_zone` | (id_zone, mois) | date_debut ↑, id_incident | 67 en moyenne, 386 au maximum |

**Q1 : pourquoi (id_compteur, jour) et pas id_compteur seul ?** Avec id_compteur seul, la partition
d'un compteur recevrait 17 520 lignes par an et grossirait sans fin. Elle deviendrait de plus en
plus lente à lire et à compacter, et le nœud qui l'héberge serait surchargé (« partition chaude »).
Ajouter le jour borne chaque partition à 48 lignes (environ 3 Ko). La requête « courbe d'une
journée » lit alors **une seule partition**, déjà triée par horodatage. La table utilise la
stratégie de compaction *TimeWindowCompactionStrategy*, adaptée aux séries temporelles écrites une
fois et jamais modifiées.

**[CAPTURE]** Q1 sur un jour avec une coupure : la tension tombe à 0 V pendant la coupure.

**Q2 : colonnes STATIC.** Le quartier, la commune et la région sont identiques pour tous les
compteurs d'une zone. Déclarées `STATIC`, ces colonnes sont stockées une seule fois par partition
au lieu d'être répétées sur chaque ligne.

**Q3 : partition (région, jour).** La requête fournit la région et le jour. Le jour borne la
partition, y compris les jours d'orage (254 coupures au maximum dans le Littoral). L'identifiant de
l'événement fait partie de la clé : un événement reçu deux fois écrase la même ligne, ce qui rend
l'écriture **idempotente** (exigence du document d'architecture).

**Q4 : agrégat calculé au chargement.** Sans table dédiée, il faudrait lire 30 partitions de Q1
par compteur du client, puis additionner côté application. On calcule donc la somme journalière une
fois, au chargement, et on l'écrit. Les valeurs physiquement impossibles (kWh négatifs, ou au-delà
de 150 % de la puissance souscrite sur 30 minutes) sont écartées et comptées dans
`nb_valeurs_rejetees`. Le type `COUNTER` de Cassandra a été écarté volontairement : un compteur
n'est pas idempotent, donc un rechargement après une panne additionnerait deux fois les mêmes
valeurs. Une valeur calculée puis écrite (upsert) reste juste quel que soit le nombre de reprises.

**Tables complémentaires (architecture hybride).** `evenements_par_compteur` conserve tous les
événements, les plus récents en premier. `incidents_par_zone` associe chaque coupure à son retour de
tension pour former un incident (durée, gravité, regroupement des coupures simultanées d'une même
zone en incident collectif). C'est la source de `Fait_Incidents` dans l'entrepôt.

**Contre-exemple.** La requête `SELECT * FROM mesures_par_compteur_jour WHERE id_compteur = '…'`
est refusée par Cassandra, car la clé de partition est incomplète. Pour y répondre, il faudrait
parcourir toutes les partitions du cluster. **[CAPTURE]** du message d'erreur.

## A.4 Choix techniques transverses

- **Réplication.** Le projet tourne sur un seul nœud, donc `SimpleStrategy` avec un facteur de
  réplication de 1. En production : `NetworkTopologyStrategy` avec un facteur de 3, et des
  lectures/écritures en `LOCAL_QUORUM`, ce qui permet de perdre un nœud sans interruption ni perte
  de données.
- **Idempotence et reprise.** Toutes les écritures sont des *upserts* sur la clé primaire : on peut
  relancer le chargement sans créer de doublons. Les mesures retransmises en double par les
  compteurs disparaissent d'elles-mêmes (même clé, même ligne). La table `journal_chargement` évite
  de retraiter les mois déjà chargés.
- **Performance du chargement.** Les mesures sont envoyées par lots `UNLOGGED` regroupés **par
  partition** (48 lignes d'un même compteur et d'un même jour) : Cassandra applique chaque lot comme
  une seule écriture. Regrouper des lignes de partitions différentes dans un même lot serait au
  contraire un anti-modèle, car le nœud coordinateur devrait redistribuer les lignes.
- **Délais dépassés et reprise.** Lors du premier chargement complet, Cassandra a renvoyé un
  `WriteTimeout` au cinquième mois. Sur un seul nœud et 2 cœurs, les compactions en arrière-plan
  ralentissent parfois les écritures au-delà du délai de 2 secondes. Comme toutes les écritures sont
  idempotentes, le chargeur les **rejoue sans risque** (jusqu'à 6 fois, avec une attente croissante)
  et limite le nombre de requêtes simultanées à 32. C'est l'intérêt concret de l'idempotence : une
  erreur transitoire se corrige en rejouant, sans aucune vérification de doublons.
- **Convention horaire.** Les heures sont stockées en heure locale du Bénin (UTC+1, sans heure
  d'été), sans conversion. `cqlsh` affiche « +0000 », ce qui est un simple artefact d'affichage.
  La même convention est appliquée dans PostgreSQL et Power BI.
- **Données brutes.** Cassandra stocke les mesures telles que reçues, valeurs aberrantes comprises.
  Leur nettoyage relève de l'ETL (partie C) : on garde ainsi la trace de ce que le compteur a
  réellement envoyé.

## A.5 Redis : état courant

| Besoin | Structure | Clé | Justification |
|---|---|---|---|
| Dernière mesure et état d'un compteur | **Hash** | `sg:compteur:{id}` | lecture ou mise à jour d'un champ (état, tension) sans réécrire l'objet entier |
| Alertes actives | **Hash + TTL de 24 h** | `sg:alerte:{id_evenement}` | Redis supprime lui-même l'alerte expirée, sans tâche de purge |
| Top 10 des consommateurs du jour | **Sorted Set** | `sg:top:conso:{jour}` | classement maintenu à chaque `ZINCRBY` ; `ZREVRANGE 0 9` donne le top 10 |
| Coupures en cours par zone | **String + INCR/DECR** | `sg:coupures:zone:{id}` | opérations atomiques, sûres même avec plusieurs consommateurs Kafka simultanés |
| Incidents ouverts | **Set + Hash** | `sg:incidents:actifs`, `sg:incident:{id}` | appartenance en O(1) ; détail de chaque incident |

Toutes les clés portent le préfixe `sg:`. Redis est configuré avec la persistance AOF (écriture
chaque seconde) et la politique `noeviction` : si la mémoire est pleine, Redis refuse les écritures
au lieu d'effacer silencieusement un état utile.

**Reconstruction depuis l'historique.** Le script `reconstruire_redis.py` recalcule l'état complet
à un instant donné en lisant uniquement des partitions Cassandra : la journée de chaque compteur, les
incidents des zones et les événements des dernières 24 heures. Exemple à l'instant le plus chargé du
second semestre 2025 (6 août 2025, 12 h 30) : 176 incidents actifs dans 3 zones et 28 alertes
actives. **[CAPTURE]**

Cette reconstruction met en évidence une limite intéressante. Avec une mesure toutes les 30 minutes,
une coupure qui commence en cours de demi-heure n'apparaît pas encore dans la tension mesurée. C'est
l'événement `COUPURE`, reçu immédiatement, qui fait foi pour l'état du compteur. De même, un
incident dont le retour de tension n'a jamais été reçu, alors que le compteur mesure de nouveau une
tension normale, est signalé comme **à clôturer** au lieu d'être compté comme actif.

## A.6 Limites

- Un seul nœud Cassandra : pas de tolérance aux pannes en développement.
- Q4 est pré-agrégée : une nouvelle question (par exemple la consommation par semaine) demande une
  nouvelle table ou un nouveau calcul. C'est le prix de la modélisation par requêtes.
- Redis est limité par la mémoire. 384 Mo suffisent largement pour 2 000 compteurs (environ
  2 000 clés), mais il faudrait le dimensionner pour des millions de compteurs.
- Les seuils (silence de 2 h, regroupement à 10 minutes, gravité) sont des hypothèses du projet, à
  valider avec les équipes métier.
