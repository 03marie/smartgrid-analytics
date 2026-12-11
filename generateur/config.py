"""
Paramètres du générateur de données SmartGrid Analytics (option B).

Toutes les valeurs ci-dessous sont des HYPOTHÈSES DE SIMULATION, choisies pour
être plausibles dans le contexte béninois. Elles ne sont ni des statistiques
officielles ni des seuils réglementaires. Les documenter dans le rapport.
"""
from dataclasses import dataclass, field
from datetime import date


@dataclass
class Config:
    # --- Périmètre --------------------------------------------------------
    nb_compteurs: int = 2000
    date_debut: date = date(2024, 7, 1)
    date_fin: date = date(2025, 12, 31)          # incluse
    graine: int = 42                              # reproductibilité

    # --- Répartition géographique des compteurs (par commune) -------------
    part_commune: dict = field(default_factory=lambda: {
        "Cotonou": 0.40, "Abomey-Calavi": 0.25, "Porto-Novo": 0.20, "Parakou": 0.15,
    })

    # --- Segments de clientèle --------------------------------------------
    part_segment: dict = field(default_factory=lambda: {
        "MENAGE": 0.80, "COMMERCE": 0.13, "ADMINISTRATION": 0.04, "INDUSTRIE": 0.03,
    })
    # Consommation journalière moyenne (kWh/jour) et dispersion (lognormale)
    conso_jour_kwh: dict = field(default_factory=lambda: {
        "MENAGE": (4.0, 0.55), "COMMERCE": (25.0, 0.60),
        "ADMINISTRATION": (90.0, 0.50), "INDUSTRIE": (350.0, 0.70),
    })
    # Sensibilité à la chaleur : +beta par degré au-dessus de 26 °C (climatisation, ventilation)
    beta_chaleur: dict = field(default_factory=lambda: {
        "MENAGE": 0.08, "COMMERCE": 0.06, "ADMINISTRATION": 0.09, "INDUSTRIE": 0.01,
    })
    seuil_chaleur_c: float = 26.0
    croissance_annuelle: float = 0.03             # tendance de la demande (+3 %/an)

    # --- Cycle de vie des compteurs -----------------------------------------
    part_poses_en_cours: float = 0.05             # compteurs posés pendant la période
    part_resilies: float = 0.005                  # contrats résiliés pendant la période
    part_suspendus: float = 0.03                  # suspensions (impayés) temporaires

    # --- Coupures -----------------------------------------------------------
    nb_zones_fragiles: int = 6
    taux_coupure_zone_jour: float = 0.025         # coupures collectives / zone / jour (zone normale)
    mult_zone_fragile: float = 4.0                # zones fragiles : x4
    mult_orage: float = 3.0                       # jour d'orage dans la ville : x3
    coupures_indiv_par_an: float = 2.0            # coupures individuelles / compteur / an
    duree_coupure_mediane_min: float = 75.0       # lognormale, plafonnée
    duree_coupure_max_min: float = 12 * 60
    taux_retour_perdu: float = 0.01               # RETOUR_TENSION jamais reçu (incident non clos)

    # --- Anomalies (vérité terrain cachée) -----------------------------------
    part_fraude: float = 0.02                     # chute durable de 75 à 95 %
    part_panne: float = 0.01                      # compteur bloqué à 0 kWh pendant 5 à 30 jours
    surconso_par_an: float = 3.0                  # pics de surconsommation / compteur / an

    # --- Défauts de qualité (pour l'ETL) ---------------------------------------
    part_compteurs_silencieux: float = 0.015      # périodes sans communication (6 h à 5 j)
    taux_manquant_isole: float = 0.003            # demi-heures manquantes isolées
    taux_aberrant: float = 0.0002                 # valeurs aberrantes
    taux_doublon: float = 0.0001                  # lignes de mesure en double
    taux_doublon_evenement: float = 0.002         # événements renvoyés (test d'idempotence)
    taux_evenement_tardif: float = 0.02           # événements reçus avec 1 à 6 h de retard

    # --- Électrique ----------------------------------------------------------
    tension_nominale_v: float = 230.0
    heure_debut_hc: str = "22:00"                 # heures creuses 22 h -> 6 h (hypothèse projet)
    heure_fin_hc: str = "06:00"

    version_format: str = "1.0"
