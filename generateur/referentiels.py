"""
Référentiels : régions, zones (quartiers), types de clients, clients, compteurs,
historique des statuts, tarifs et jours fériés.

Tous les noms de personnes, d'entreprises et numéros sont FICTIFS.
"""
from datetime import date, timedelta

import numpy as np
import pandas as pd

from .config import Config

# ---------------------------------------------------------------------------
# Géographie : région -> commune -> quartier (zone)
# type : R = résidentiel, C = commercial, I = industriel, A = administratif, M = mixte
# ---------------------------------------------------------------------------
REGIONS = [
    # id, code, nom (département), commune, latitude, longitude, zone climatique
    (1, "LIT", "Littoral", "Cotonou", 6.370, 2.430, "SUD"),
    (2, "ATL", "Atlantique", "Abomey-Calavi", 6.450, 2.355, "SUD"),
    (3, "OUE", "Ouémé", "Porto-Novo", 6.497, 2.605, "SUD"),
    (4, "BOR", "Borgou", "Parakou", 9.337, 2.630, "NORD"),
]

QUARTIERS = {
    "Cotonou": [("Akpakpa", "I"), ("Cadjèhoun", "M"), ("Fidjrossè", "R"), ("Gbégamey", "R"),
                ("Haie Vive", "R+"), ("Ganhi", "A"), ("Dantokpa", "C"), ("Agla", "R"),
                ("Vèdoko", "R"), ("Sainte-Rita", "M"), ("Zogbo", "R"), ("Jéricho", "M")],
    "Abomey-Calavi": [("Godomey", "M"), ("Akassato", "R"), ("Togba", "R"), ("Zinvié", "R"),
                      ("Ouèdo", "R"), ("Tankpè", "R"), ("Kpota", "C"), ("Arconville", "R")],
    "Porto-Novo": [("Ouando", "C"), ("Djègan-Kpèvi", "R"), ("Tokpota", "R"), ("Houinmè", "R"),
                   ("Avassa", "A"), ("Attakè", "R"), ("Djassin", "M")],
    "Parakou": [("Banikanni", "R"), ("Zongo", "C"), ("Titirou", "R"), ("Albarika", "M"),
                ("Ladjifarani", "R"), ("Madina", "R"), ("Guéma", "I")],
}

# Poids d'attraction de chaque segment selon le type de quartier
POIDS_SEGMENT_PAR_TYPE = {
    "R":  {"MENAGE": 1.2, "COMMERCE": 0.6, "ADMINISTRATION": 0.5, "INDUSTRIE": 0.1},
    "R+": {"MENAGE": 1.2, "COMMERCE": 0.5, "ADMINISTRATION": 0.6, "INDUSTRIE": 0.0},
    "M":  {"MENAGE": 1.0, "COMMERCE": 1.2, "ADMINISTRATION": 1.0, "INDUSTRIE": 0.5},
    "C":  {"MENAGE": 0.6, "COMMERCE": 3.0, "ADMINISTRATION": 0.8, "INDUSTRIE": 0.5},
    "A":  {"MENAGE": 0.5, "COMMERCE": 1.5, "ADMINISTRATION": 4.0, "INDUSTRIE": 0.2},
    "I":  {"MENAGE": 0.7, "COMMERCE": 1.0, "ADMINISTRATION": 0.5, "INDUSTRIE": 6.0},
}
LIBELLE_TYPE_ZONE = {"R": "Résidentiel", "R+": "Résidentiel aisé", "M": "Mixte",
                     "C": "Commercial", "A": "Administratif", "I": "Industriel"}

TYPES_CLIENT = [
    # id, code, libellé, niveau de tension, code tarif
    (1, "MENAGE", "Ménage", "BT", "BT_DOM"),
    (2, "COMMERCE", "Commerce / professionnel", "BT", "BT_PRO"),
    (3, "ADMINISTRATION", "Administration / service public", "BT", "BT_ADM"),
    (4, "INDUSTRIE", "Industrie", "MT", "MT_IND"),
]

# Tarifs FICTIFS (FCFA/kWh), inspirés des ordres de grandeur locaux.
# Une révision au 1er juillet 2025 permet de démontrer le SCD type 2.
TARIFS = [
    # code, libellé, segment, prix HP, prix HC, date d'effet
    ("BT_DOM", "Basse tension domestique", "MENAGE", 115.0, 95.0, "2024-01-01"),
    ("BT_PRO", "Basse tension professionnelle", "COMMERCE", 130.0, 105.0, "2024-01-01"),
    ("BT_ADM", "Basse tension administration", "ADMINISTRATION", 125.0, 105.0, "2024-01-01"),
    ("MT_IND", "Moyenne tension industrielle", "INDUSTRIE", 105.0, 80.0, "2024-01-01"),
    ("BT_DOM", "Basse tension domestique", "MENAGE", 121.0, 99.0, "2025-07-01"),
    ("BT_PRO", "Basse tension professionnelle", "COMMERCE", 137.0, 110.0, "2025-07-01"),
    ("BT_ADM", "Basse tension administration", "ADMINISTRATION", 131.0, 110.0, "2025-07-01"),
    ("MT_IND", "Moyenne tension industrielle", "INDUSTRIE", 110.0, 84.0, "2025-07-01"),
]

# Jours fériés du Bénin. Les fêtes musulmanes dépendent de l'observation de la
# lune : dates APPROXIMATIVES, à vérifier avant usage hors simulation.
JOURS_FERIES = {
    2024: [("2024-01-01", "Nouvel An"), ("2024-01-10", "Fête des religions endogènes (Vodoun)"),
           ("2024-04-01", "Lundi de Pâques"), ("2024-04-10", "Ramadan (Aïd el-Fitr)"),
           ("2024-05-01", "Fête du Travail"), ("2024-05-09", "Ascension"),
           ("2024-05-20", "Lundi de Pentecôte"), ("2024-06-16", "Tabaski (Aïd el-Kébir)"),
           ("2024-08-01", "Fête de l'Indépendance"), ("2024-08-15", "Assomption"),
           ("2024-09-15", "Maouloud"), ("2024-11-01", "Toussaint"), ("2024-12-25", "Noël")],
    2025: [("2025-01-01", "Nouvel An"), ("2025-01-10", "Fête des religions endogènes (Vodoun)"),
           ("2025-03-30", "Ramadan (Aïd el-Fitr)"), ("2025-04-21", "Lundi de Pâques"),
           ("2025-05-01", "Fête du Travail"), ("2025-05-29", "Ascension"),
           ("2025-06-06", "Tabaski (Aïd el-Kébir)"), ("2025-06-09", "Lundi de Pentecôte"),
           ("2025-08-01", "Fête de l'Indépendance"), ("2025-08-15", "Assomption"),
           ("2025-09-04", "Maouloud"), ("2025-11-01", "Toussaint"), ("2025-12-25", "Noël")],
    2026: [("2026-01-01", "Nouvel An"), ("2026-01-10", "Fête des religions endogènes (Vodoun)"),
           ("2026-03-20", "Ramadan (Aïd el-Fitr)"), ("2026-04-06", "Lundi de Pâques"),
           ("2026-05-01", "Fête du Travail"), ("2026-05-14", "Ascension"),
           ("2026-05-25", "Lundi de Pentecôte"), ("2026-05-27", "Tabaski (Aïd el-Kébir)"),
           ("2026-08-01", "Fête de l'Indépendance"), ("2026-08-15", "Assomption"),
           ("2026-08-25", "Maouloud"), ("2026-11-01", "Toussaint"), ("2026-12-25", "Noël")],
}

NOMS = ["Adjovi", "Agbo", "Ahouansou", "Akplogan", "Dossou", "Houngbédji", "Kpadonou", "Zinsou",
        "Hounkpatin", "Gbaguidi", "Sossou", "Tchibozo", "Adéchian", "Bio", "Orou", "Sanni",
        "Yarou", "Chabi", "Gounou", "Worou", "Lawani", "Alabi", "Adéyèmi", "Ogoubiyi", "Assogba",
        "Aho", "Quenum", "Amoussou", "Dah", "Fagla", "Hounsou", "Akpovi", "Kiki", "Tossou",
        "Codjia", "Gnonlonfoun", "Adoukonou", "Batcho", "Sèhouéto", "Djossou", "Kora", "Sabi"]
PRENOMS = ["Koffi", "Kossi", "Comlan", "Sèna", "Afi", "Akouavi", "Rodrigue", "Fatou", "Aïcha",
           "Romaric", "Gildas", "Prudence", "Fifamè", "Mahougnon", "Inès", "Arnaud", "Hermann",
           "Gloria", "Nadège", "Bio", "Chabi", "Yacoubou", "Mariam", "Raïssa", "Cyrille", "Josué",
           "Edwige", "Bernadette", "Abdou", "Rachidatou", "Sylvain", "Eunice", "Fiacre", "Ulrich"]
COMMERCES = ["Boutique", "Pharmacie", "Boulangerie", "Maquis", "Atelier de couture",
             "Salon de coiffure", "Quincaillerie", "Supermarché", "Hôtel", "Cyber café",
             "Atelier de soudure", "Moulin", "Restaurant", "Station de lavage", "Imprimerie"]
INDUSTRIES = ["Huilerie", "Usine de jus", "Cimenterie", "Brasserie", "Égreneuse de coton",
              "Usine de transformation de manioc", "Fabrique de glace", "Usine de plastique",
              "Menuiserie industrielle", "Usine textile"]
ADMINISTRATIONS = ["Mairie", "École primaire publique", "CEG", "Centre de santé", "Commissariat",
                   "Recette des impôts", "Bureau de poste", "Lycée technique", "Tribunal",
                   "Direction départementale"]
MODELES = {"MONO": ["SG-M100", "SG-M200"], "TRI": ["SG-T300", "SG-T400"], "MT": ["SG-MT900"]}
# Puissances souscrites normalisées (kVA) : on retient la plus petite qui couvre la pointe
PUISSANCE_KVA = {"MENAGE": [3, 6, 9, 12], "COMMERCE": [6, 9, 12, 18, 24, 36],
                 "ADMINISTRATION": [18, 24, 36, 48, 60, 100],
                 "INDUSTRIE": [100, 160, 250, 400, 630, 1000, 1600]}


def _puissance(seg, conso_jour):
    besoin = 2.0 * conso_jour / 24 * 2.5          # pointe x chaleur x marge
    for p in PUISSANCE_KVA[seg]:
        if p >= besoin:
            return p
    return PUISSANCE_KVA[seg][-1]


def construire_regions_zones(rng: np.random.Generator):
    regions = pd.DataFrame(
        [(r[0], r[1], r[2], r[3], r[6]) for r in REGIONS],
        columns=["id_region", "code_region", "nom_region", "chef_lieu", "zone_climatique"])
    lignes = []
    id_zone = 1
    for (id_region, _, _, commune, lat, lon, _) in REGIONS:
        for quartier, type_zone in QUARTIERS[commune]:
            lignes.append({
                "id_zone": id_zone, "code_zone": f"Z{id_zone:03d}", "quartier": quartier,
                "commune": commune, "id_region": id_region,
                "type_zone": LIBELLE_TYPE_ZONE[type_zone], "_type": type_zone,
                "latitude": round(lat + rng.normal(0, 0.02), 5),
                "longitude": round(lon + rng.normal(0, 0.02), 5),
            })
            id_zone += 1
    return regions, pd.DataFrame(lignes)


def _date_aleatoire(rng, debut: date, fin: date) -> date:
    if fin <= debut:
        return debut
    return debut + timedelta(days=int(rng.integers(0, (fin - debut).days + 1)))


def construire_clients_compteurs(cfg: Config, rng: np.random.Generator, zones: pd.DataFrame):
    """Un compteur par client pour les ménages ; 1 à 3 compteurs pour les autres segments."""
    segments = list(cfg.part_segment)
    types = pd.DataFrame(TYPES_CLIENT, columns=["id_type_client", "code_segment", "libelle",
                                                 "niveau_tension", "code_tarif"])
    id_type = dict(zip(types.code_segment, types.id_type_client))
    code_tarif = dict(zip(types.code_segment, types.code_tarif))

    # 1) Commune puis segment de chaque compteur
    communes = list(cfg.part_commune)
    commune_cpt = rng.choice(communes, size=cfg.nb_compteurs, p=list(cfg.part_commune.values()))
    segment_cpt = rng.choice(segments, size=cfg.nb_compteurs, p=list(cfg.part_segment.values()))

    # 2) Quartier : tiré selon l'attractivité du type de quartier pour le segment
    zone_cpt = np.empty(cfg.nb_compteurs, dtype=int)
    for commune in communes:
        zc = zones[zones.commune == commune]
        for seg in segments:
            idx = np.where((commune_cpt == commune) & (segment_cpt == seg))[0]
            if len(idx) == 0:
                continue
            poids = np.array([POIDS_SEGMENT_PAR_TYPE[t][seg] for t in zc._type]) + 1e-3
            zone_cpt[idx] = rng.choice(zc.id_zone.values, size=len(idx), p=poids / poids.sum())

    # 3) Regroupement en clients (les non-ménages peuvent avoir plusieurs compteurs)
    ordre = np.lexsort((zone_cpt, segment_cpt))
    clients, compteurs = [], []
    i, id_client = 0, 1
    commune_zone = dict(zip(zones.id_zone, zones.commune))
    while i < len(ordre):
        k = ordre[i]
        seg, zone = segment_cpt[k], zone_cpt[k]
        n = 1 if seg == "MENAGE" else int(rng.choice([1, 1, 1, 2, 3]))
        groupe = [j for j in ordre[i:i + n] if segment_cpt[j] == seg and zone_cpt[j] == zone] or [k]
        if seg == "MENAGE":
            nom = f"{rng.choice(PRENOMS)} {rng.choice(NOMS).upper()}"
        elif seg == "COMMERCE":
            nom = f"{rng.choice(COMMERCES)} {rng.choice(NOMS)}"
        elif seg == "INDUSTRIE":
            nom = f"{rng.choice(INDUSTRIES)} {rng.choice(NOMS)} SA"
        else:
            nom = f"{rng.choice(ADMINISTRATIONS)} de {commune_zone[zone]}"
        date_souscription = _date_aleatoire(rng, date(2012, 1, 1), cfg.date_debut - timedelta(days=60))
        clients.append({
            "id_client": f"CLI-{id_client:05d}", "nom_client": nom,
            "id_type_client": id_type[seg], "id_zone": int(zone),
            "telephone": f"+229 01 {rng.integers(40, 99)} {rng.integers(10, 99)} "
                         f"{rng.integers(10, 99)} {rng.integers(10, 99)}",
            "date_souscription": date_souscription,
        })
        for j in groupe:
            if seg == "INDUSTRIE":
                raccord = "MT"
            elif seg == "MENAGE":
                raccord = "MONO" if rng.random() < 0.85 else "TRI"
            else:
                raccord = "TRI" if rng.random() < 0.6 else "MONO"
            moy, sigma = cfg.conso_jour_kwh[seg]
            conso_jour = moy * rng.lognormal(-sigma ** 2 / 2, sigma)
            if seg == "MENAGE" and zones.loc[zones.id_zone == zone, "_type"].iat[0] == "R+":
                conso_jour *= 1.8                          # quartier aisé : plus de climatisation
            compteurs.append({
                "_k": j, "_conso_jour": round(conso_jour, 3), "id_client": f"CLI-{id_client:05d}", "id_zone": int(zone),
                "segment": seg, "modele": str(rng.choice(MODELES[raccord])),
                "type_raccordement": raccord,
                "puissance_souscrite_kva": _puissance(seg, conso_jour),
                "code_tarif": code_tarif[seg],
                "date_pose": max(date_souscription, _date_aleatoire(rng, date(2019, 1, 1),
                                                                    cfg.date_debut - timedelta(days=1))),
            })
        i += len(groupe)
        id_client += 1

    compteurs = pd.DataFrame(compteurs).sort_values("_k").drop(columns="_k").reset_index(drop=True)
    compteurs.insert(0, "id_compteur", [f"CPT-{i + 1:06d}" for i in range(len(compteurs))])

    # 4) Compteurs posés pendant la période (pas de mesures avant la pose)
    n_new = int(cfg.part_poses_en_cours * len(compteurs))
    idx_new = rng.choice(len(compteurs), size=n_new, replace=False)
    fin_pose = cfg.date_fin - timedelta(days=_marge(cfg, 30))
    compteurs.loc[idx_new, "date_pose"] = [_date_aleatoire(rng, cfg.date_debut, fin_pose) for _ in idx_new]
    return types, pd.DataFrame(clients), compteurs


def _marge(cfg: Config, jours: int) -> int:
    """Marge en jours, réduite automatiquement pour les périodes courtes (échantillons)."""
    return min(jours, max(1, ((cfg.date_fin - cfg.date_debut).days + 1) // 6))


def construire_historique_statuts(cfg: Config, rng: np.random.Generator, compteurs: pd.DataFrame):
    """Historique des statuts (source du SCD type 2 sur Dim_Compteur).
    Statuts : ACTIF, SUSPENDU (impayé), RESILIE. Le statut EN_MAINTENANCE est ajouté
    par le scénario lors du remplacement d'un compteur en panne."""
    lignes = [{"id_compteur": c, "statut": "ACTIF", "date_effet": d}
              for c, d in zip(compteurs.id_compteur, compteurs.date_pose)]
    eligibles = np.where(compteurs.date_pose <= cfg.date_debut)[0]
    n_susp = int(cfg.part_suspendus * len(compteurs))
    n_resil = int(cfg.part_resilies * len(compteurs))
    choix = rng.choice(eligibles, size=n_susp + n_resil, replace=False)
    for k in choix[:n_susp]:
        debut = _date_aleatoire(rng, cfg.date_debut + timedelta(days=_marge(cfg, 30)),
                                cfg.date_fin - timedelta(days=_marge(cfg, 40)))
        fin = debut + timedelta(days=int(rng.integers(3, 21)))
        cid = compteurs.id_compteur[k]
        lignes += [{"id_compteur": cid, "statut": "SUSPENDU", "date_effet": debut},
                   {"id_compteur": cid, "statut": "ACTIF", "date_effet": fin}]
    for k in choix[n_susp:]:
        d = _date_aleatoire(rng, cfg.date_debut + timedelta(days=_marge(cfg, 60)),
                            cfg.date_fin - timedelta(days=_marge(cfg, 15)))
        lignes.append({"id_compteur": compteurs.id_compteur[k], "statut": "RESILIE", "date_effet": d})
    return pd.DataFrame(lignes)


def construire_tarifs(cfg: Config):
    t = pd.DataFrame(TARIFS, columns=["code_tarif", "libelle", "segment", "prix_kwh_hp",
                                      "prix_kwh_hc", "date_effet"])
    t["heure_debut_hc"] = cfg.heure_debut_hc
    t["heure_fin_hc"] = cfg.heure_fin_hc
    t["devise"] = "XOF"
    return t


def construire_jours_feries(cfg: Config):
    lignes = []
    for annee in range(cfg.date_debut.year - 1, cfg.date_fin.year + 1):
        for d, lib in JOURS_FERIES.get(annee, []):
            lignes.append({"date": d, "libelle": lib})
    return pd.DataFrame(lignes)
