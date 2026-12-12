"""
Éléments partagés du circuit temps réel : paramètres des règles, format des messages,
validation, accès à Kafka.

Format d'un message compteur (version 1.0), clé Kafka = id_compteur :
{
  "id_message": "uuid",                      # identifiant unique (idempotence)
  "version_format": "1.0",
  "type": "MESURE" | "COUPURE" | "RETOUR_TENSION" | "ALERTE_SURCONSO",
  "id_compteur": "CPT-000001",
  "horodatage_production": "2025-08-06T12:30:00",   # heure locale, côté compteur
  "horodatage_reception": "2025-08-06T13:00:04",    # heure locale, côté passerelle
  "valeurs": {"kwh": 0.31, "tension": 230.1}        # MESURE
             {"valeur": 0.0, "unite": "V"}          # événements
}
La clé = id_compteur garantit que tous les messages d'un compteur vont dans la même
partition, donc qu'ils sont lus dans l'ordre où la passerelle les a reçus.
"""
import json
import uuid
from datetime import datetime, timezone

from nosql.connexions import lire_env

# --------------------------------------------------------------------------- topics
TOPIC_MESURES = "smartgrid.mesures"
TOPIC_EVENEMENTS = "smartgrid.evenements"
TOPIC_ALERTES = "smartgrid.alertes"
TOPIC_REJETS = "smartgrid.rejets"

# --------------------------------------------------------------------------- règles (hypothèses du projet)
DELAI_SILENCE_MIN = 120            # compteur silencieux : aucune mesure depuis 2 h
FENETRE_GROUPE_MIN = 10            # coupures d'une zone à moins de 10 min -> même incident collectif
SEUIL_INCIDENT_COLLECTIF = 20      # alerte « coupure collective » à partir de 20 compteurs
ANTI_REPETITION_MIN = 60           # pas deux alertes du même type pour le même objet en moins d'1 h
FENETRE_CHUTE = 48                 # chute anormale : 24 h glissantes (48 demi-heures)...
SEUIL_CHUTE = 0.30                 # ... consommation < 30 % de la référence, tension normale
TTL_ALERTE_S = 24 * 3600
TTL_DEDOUBLONNAGE_S = 48 * 3600    # durée de mémoire des id_message déjà traités
TYPES_VALIDES = {"MESURE", "COUPURE", "RETOUR_TENSION", "ALERTE_SURCONSO"}
VERSIONS_ACCEPTEES = {"1.0"}

ESPACE_UUID = uuid.UUID("0b4b7f8e-3c1a-4f8e-9a51-2d2f3e8b9c11")


def bootstrap():
    return lire_env().get("KAFKA_BOOTSTRAP", "localhost:9092")


def creer_producteur(client_id="smartgrid"):
    from confluent_kafka import Producer
    return Producer({"bootstrap.servers": bootstrap(), "client.id": client_id,
                     "enable.idempotence": True,          # pas de doublon créé par une réémission réseau
                     "linger.ms": 20, "compression.type": "lz4"})


def creer_consommateur(groupe, topics):
    from confluent_kafka import Consumer
    c = Consumer({"bootstrap.servers": bootstrap(), "group.id": groupe,
                  "enable.auto.commit": False,            # on valide APRÈS traitement (au moins une fois)
                  "auto.offset.reset": "latest", "max.poll.interval.ms": 600000})
    c.subscribe(topics)
    return c


# --------------------------------------------------------------------------- temps
def lire_date(s: str) -> datetime:
    return datetime.fromisoformat(s)


def epoch(d: datetime) -> float:
    """Secondes depuis 1970, l'heure locale étant traitée telle quelle (convention du projet)."""
    return d.replace(tzinfo=timezone.utc).timestamp()


def depuis_epoch(e: float) -> datetime:
    return datetime.fromtimestamp(e, tz=timezone.utc).replace(tzinfo=None)


def encoder(msg: dict) -> bytes:
    return json.dumps(msg, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


# --------------------------------------------------------------------------- validation
def valider(brut: bytes, compteurs_connus: set):
    """Retourne (message, None) si valide, sinon (None, motif du rejet)."""
    try:
        m = json.loads(brut)
    except (ValueError, UnicodeDecodeError):
        return None, "JSON_INVALIDE"
    if not isinstance(m, dict):
        return None, "JSON_INVALIDE"
    for champ in ("id_message", "type", "id_compteur", "horodatage_production", "valeurs"):
        if champ not in m or m[champ] in (None, ""):
            return None, f"CHAMP_MANQUANT:{champ}"
    if m.get("version_format") not in VERSIONS_ACCEPTEES:
        return None, "VERSION_INCONNUE"
    if m["type"] not in TYPES_VALIDES:
        return None, "TYPE_INCONNU"
    if m["id_compteur"] not in compteurs_connus:
        return None, "COMPTEUR_INCONNU"
    try:
        m["_prod"] = lire_date(m["horodatage_production"])
    except (TypeError, ValueError):
        return None, "HORODATAGE_INVALIDE"
    v = m["valeurs"]
    if not isinstance(v, dict):
        return None, "VALEURS_INVALIDES"
    if m["type"] == "MESURE" and not all(isinstance(v.get(k), (int, float)) for k in ("kwh", "tension")):
        return None, "VALEURS_INVALIDES"
    return m, None


def id_alerte(type_alerte, objet, instant: datetime):
    """Identifiant déterministe : retraiter les mêmes messages redonne la même alerte."""
    return str(uuid.uuid5(ESPACE_UUID, f"{type_alerte}|{objet}|{instant.isoformat()}"))
