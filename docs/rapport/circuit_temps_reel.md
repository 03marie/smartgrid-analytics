# Circuit temps réel : Kafka, moteur de règles, alertes (brouillon de la section du rapport)

> Brouillon à relire et à s'approprier. Les chiffres viennent des tests sur les données simulées ;
> remplacez-les par ceux de votre exécution (`data/logs/bilan_temps_reel.json`). **[CAPTURE]** marque
> les emplacements des captures.

## T.1 Pourquoi un circuit séparé du décisionnel

L'ETL et l'entrepôt fonctionnent par lots (batch) : ils donnent une vision fiable, mais avec
plusieurs heures de retard. Une coupure doit au contraire être connue **à la seconde** par
l'exploitant. L'architecture sépare donc deux circuits qui partagent les mêmes données :

```
Simulateur (compteurs + passerelle) ──► Kafka ──┬──► Moteur de règles ──► Redis (état courant)
                                                │          │             Cassandra (incidents)
                                                │          └──► topic alertes ──► Service d'alertes
                                                └──► Historisation ──► Cassandra (mesures, événements)
```

**Kafka découple producteurs et consommateurs.** Le moteur de règles et l'historisation lisent les
mêmes messages, chacun dans son propre groupe de consommateurs et à son rythme : si Cassandra
ralentit, les alertes ne sont pas retardées. Kafka conserve les messages 7 jours, ce qui permet de
relire un flux après une panne. Il ne remplace pas Cassandra comme historique métier.

## T.2 Topics et format des messages

| Topic | Partitions | Rétention | Contenu |
|---|---|---|---|
| `smartgrid.mesures` | 3 | 7 j | mesures demi-horaires |
| `smartgrid.evenements` | 3 | 7 j | COUPURE, RETOUR_TENSION, ALERTE_SURCONSO |
| `smartgrid.alertes` | 1 | 30 j | alertes détectées par le moteur |
| `smartgrid.rejets` | 1 | 30 j | messages invalides et motif du rejet (*dead letter queue*) |

La **clé** de chaque message est `id_compteur`. Tous les messages d'un compteur vont donc dans la
même partition et sont lus dans l'ordre où la passerelle les a reçus. C'est indispensable pour
qu'une coupure soit traitée avant son retour de tension.

Chaque message porte un identifiant unique, l'identifiant du compteur, le type, les horodatages de
production (côté compteur) et de réception (côté passerelle), les valeurs, et la version du format.

## T.3 Règles du moteur

| Situation | Détection | Action |
|---|---|---|
| Coupure | événement COUPURE | ouvre un incident, compteur à l'état COUPE, `INCR` du compteur de la zone |
| Retour de tension | événement RETOUR_TENSION | clôt l'incident, calcule la durée et la gravité, `DECR` de la zone |
| Incident collectif | ≥ 20 coupures dans une zone en moins de 10 min | une seule alerte ÉLEVÉE pour tout le groupe |
| Surconsommation | alerte du compteur | alerte MOYENNE, ou ÉLEVÉE au-delà de 140 % du seuil |
| Compteur silencieux | aucun message depuis 2 h | alerte FAIBLE de communication, **sans conclure à une coupure** |
| Chute anormale | 24 h glissantes < 30 % de la référence, tension normale | signal « à investiguer » (panne ou fraude possible) |

Les seuils sont des **hypothèses du projet**, regroupées dans `temps_reel/commun.py`. La référence de
la chute anormale est la plus basse des deux moyennes (jours ouvrés, week-end) des 28 derniers
jours, lue dans Cassandra (table Q4). Sans ce choix, toutes les administrations déclenchaient une
fausse alerte chaque dimanche, car elles consomment alors 4 fois moins.

## T.4 Fiabilité

- **Au moins une fois + idempotence.** Les offsets Kafka ne sont validés qu'*après* traitement :
  après une panne, le moteur reprend au dernier offset validé et peut relire quelques messages.
  Chaque `id_message` traité est mémorisé 48 h dans Redis, et les effets d'un message sont écrits
  **dans la même transaction** (`MULTI/EXEC`) que ce marquage. Un message relu est donc ignoré, et
  ses effets ne sont jamais appliqués deux fois. Les identifiants d'incident et d'alerte sont
  déterministes : un retraitement redonne exactement les mêmes.
- **Événements tardifs ou désordonnés.** Les décisions s'appuient sur l'horodatage de *production*.
  Une mesure plus ancienne que l'état connu ne l'écrase pas. Un retour de tension reçu avant sa
  coupure est mis en attente, puis l'incident est créé directement à l'état CLOS quand la coupure
  arrive. Une coupure en retard rejoint le bon incident collectif, grâce à un index des groupes
  par heure de début.
- **Messages invalides isolés.** JSON tronqué, champ manquant, compteur inconnu, version de format
  inconnue ou horodatage illisible : le message part dans `smartgrid.rejets` avec son motif, et le
  traitement continue.
- **Anti-répétition.** Le moteur n'émet pas deux alertes du même type pour le même objet en moins
  d'une heure (en temps simulé). Le service d'alertes ignore aussi une alerte déjà reçue.
- **Reconstruction.** L'état Redis se reconstruit depuis Cassandra (`nosql/reconstruire_redis.py`).
  La démonstration part d'ailleurs de cet état reconstruit au début de la période.
- **Observabilité.** Messages reçus, doublons, rejets, valeurs aberrantes et **retard Kafka** (*lag*)
  sont publiés dans Redis toutes les 5 secondes et affichés par la démonstration.

## T.5 Service d'alertes

Il distingue les quatre étapes du cycle de vie : **détection** (moteur, topic Kafka), **création**
(Redis avec un TTL de 24 h, plus l'historique Cassandra `alertes_par_jour`), **envoi** (console,
journal JSONL et, pour la gravité ÉLEVÉE, un SMS *simulé* au responsable de zone) et
**acquittement** par un responsable (`make alertes-acquitter`).

## T.6 Résultats de la démonstration

Rejeu du 6 août 2025, de 6 h à 18 h (12 h simulées en 2 min 22 s sur un i5-7200U) :

- 47 055 mesures et 448 événements publiés, tous historisés dans Cassandra ;
- **44 messages invalides injectés, 44 isolés** dans `smartgrid.rejets` ; 7 doublons ignorés ;
  8 valeurs aberrantes écartées de l'état courant (mais conservées par l'historisation) ;
- à 12 h 30, **173 incidents en cours en même temps** : Fidjrossè (70), Akassato (62) et Ouando (41) ;
- 4 incidents collectifs (Fidjrossè 12 h 10, Akassato 12 h 22, Ouando 12 h 28, Jéricho 16 h 27),
  signalés chacun par **une seule** alerte ÉLEVÉE au 20ᵉ compteur coupé ;
- 20 alertes envoyées (12 surconsommations, 4 coupures collectives, 4 compteurs silencieux), dont
  9 avec un SMS simulé. **[CAPTURE]** du tableau de bord texte et des alertes colorées.

**Kafka comme tampon.** Le moteur (environ 350 messages par seconde) était un peu plus lent que le
simulateur. Jusqu'à **5 700 messages** ont attendu dans Kafka (retard ou *lag*), puis ce retard a été
résorbé en une quinzaine de secondes après la fin de l'envoi, **sans aucune perte**. C'est le rôle
de tampon de Kafka : un consommateur momentanément lent ne bloque ni ne fait perdre de données.

Scénario « panne » (`make temps-reel-panne`, 42 h du 9 au 10 mars 2025, en 5 min) : 162 948 messages,
169 invalides, tous rejetés, et 55 alertes. Lors des tests, la règle de chute anormale a signalé
2 compteurs, **qui sont tous les deux de vraies anomalies** de la vérité terrain (dont le compteur de
la Mairie de Cotonou bloqué à 0 kWh), sans aucune fausse alerte.

**Temps réel et batch.** Les 214 incidents clos en temps réel ont été retrouvés dans le calcul
batch, avec **des durées identiques**. Pour 96 d'entre eux, la taille du groupe est légèrement plus
faible en temps réel : 1 à 3 coupures du groupe sont arrivées en retard, après la clôture. C'est la
limite naturelle du temps réel, qui décide avec ce qu'il sait à l'instant t. La démonstration se
termine donc par un **recalcul batch des incidents**, qui fait référence pour l'entrepôt
(Fait_Incidents).

## T.7 Limites

- Une seule instance du moteur. Pour en lancer plusieurs, il faudrait rendre le regroupement des
  coupures atomique (script Lua dans Redis) et partitionner l'état par zone.
- La fenêtre glissante de la chute anormale est gardée en mémoire du moteur : après un redémarrage,
  il faut 24 h de mesures avant qu'elle soit de nouveau active.
- Les SMS et e-mails sont simulés. Il n'y a ni authentification entre services, ni chiffrement
  (TLS, SASL), ce qui serait indispensable en production.
- Avec une mesure toutes les 30 minutes, une surconsommation ne peut pas être détectée à la seconde.
