import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
import textwrap

C = {"carte": "#E8F0FC", "ligne": "#FDF0E3", "barre": "#E6F4EA", "matrice": "#F1E9F8", "table": "#F1E9F8",
     "segment": "#EEF1F4", "carto": "#E3F4F4"}
ICONE = {"carte": "CARTE", "ligne": "COURBE", "barre": "BARRES", "matrice": "MATRICE", "table": "TABLEAU",
         "segment": "SEGMENTS", "carto": "CARTE GÉO"}

def page(nom, titre, sous_titre, visuels, fichier):
    fig = plt.figure(figsize=(16, 9), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, 160); ax.set_ylim(0, 90); ax.axis("off")
    ax.add_patch(FancyBboxPatch((0, 0), 160, 90, boxstyle="square,pad=0", fc="#F4F6F9", ec="none"))
    ax.add_patch(FancyBboxPatch((0, 82), 160, 8, boxstyle="square,pad=0", fc="#1F2A37", ec="none"))
    ax.text(2, 86, titre, color="white", fontsize=17, fontweight="bold", va="center")
    ax.text(158, 86, nom, color="#B8C4D0", fontsize=11, va="center", ha="right")
    ax.text(2, 79.5, sous_titre, color="#3E4C59", fontsize=10, va="center", style="italic")
    for i, (typ, x, y, w, h, titre_v, detail) in enumerate(visuels, 1):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.8",
                                    fc=C[typ], ec="#AAB4BF", lw=1))
        ax.text(x + 1, y + h - 1.6, f"{i}  {ICONE[typ]}", fontsize=8, color="#5C6B7A", fontweight="bold", va="top")
        ax.text(x + 1, y + h - 4.2, textwrap.fill(titre_v, int(w * 1.15)), fontsize=9.5, color="#1F2A37",
                fontweight="bold", va="top")
        nl = titre_v.count("\n") + len(textwrap.wrap(titre_v, int(w * 1.15)))
        ax.text(x + 1, y + h - 4.6 - 2.6 * nl, textwrap.fill(detail, int(w * 1.35)), fontsize=8, color="#3E4C59",
                va="top", linespacing=1.35)
    fig.savefig(fichier, dpi=100)
    plt.close(fig)

import os
D = os.path.dirname(os.path.abspath(__file__)) + "/"
page("Page 1 / 3 - Stratégique", "Direction générale : la demande, les recettes, la qualité de service",
     "Public : DG. Question : où en sommes-nous par rapport à l'an dernier et à nos objectifs ? Segments : Année, Région.",
     [("segment", 2, 70, 156, 6.5, "Segments : Dim_Date[annee]  |  Dim_Zone[Région]   (style « vignette »)", ""),
      ("carte", 2, 53, 37, 15, "Consommation (MWh)", "Valeur : [Consommation (MWh)]. Sous-titre : [Variation N-1 % (comparable)], couleur [Couleur Variation N-1]."),
      ("carte", 41, 53, 37, 15, "CA estimé (M FCFA)", "Valeur : [CA estimé (M FCFA)]. Sous-titre : [Variation CA N-1 % (comparable)]."),
      ("carte", 80, 53, 37, 15, "SAIDI annualisé (h / client)", "Valeur : [SAIDI annualisé (h)]. Couleur de la valeur : [Couleur SAIDI]. Objectif : 20 h."),
      ("carte", 119, 53, 39, 15, "SAIFI annualisé (coupures / client)", "Valeur : [SAIFI annualisé]. Couleur : [Couleur SAIFI]. Objectif : 12."),
      ("ligne", 2, 2, 78, 49, "Titre : [Titre Consommation]", "Graphique en courbes. Axe X : Dim_Date[annee_mois] (trié par tri_annee_mois). Valeurs : [Consommation (MWh)] et [Consommation N-1 (MWh)] (N-1 en pointillé gris). Ce que l'on doit voir : +3 à +6 % chaque mois."),
      ("barre", 82, 27, 76, 24, "Titre : « Le Littoral : 39 % de la consommation et le SAIDI le plus élevé (24,8 h) »", "Graphique combiné colonnes + ligne. Axe : Dim_Zone[Région]. Colonnes : [Consommation (MWh)]. Ligne : [SAIDI annualisé (h)] (axe secondaire)."),
      ("barre", 82, 2, 76, 23, "Titre : [Titre CA]", "Barres horizontales. Axe : Dim_TypeClient[libelle_segment]. Valeur : [CA estimé (M FCFA)]. Étiquettes de données activées.")],
     D + "1_strategique.png")
page("Page 2 / 3 - Tactique (commercial)", "Direction commerciale : qui consomme, et quand ?",
     "Public : directeur commercial. Question : quel segment cibler pour déplacer la consommation hors pointe ? Segments : Période, Région, Segment.",
     [("segment", 2, 70, 156, 6.5, "Segments : Dim_Date (entre deux dates)  |  Dim_Zone[Région]  |  Dim_TypeClient[code_segment]", ""),
      ("carte", 2, 53, 30, 15, "Part HC %", "Valeur : [Part HC %], couleur [Couleur Part HC]. Objectif : 20 %."),
      ("carte", 2, 36, 30, 15, "Facteur de pointe", "Valeur : [Facteur de pointe], couleur [Couleur Facteur de pointe]."),
      ("ligne", 34, 36, 124, 32, "Titre : [Titre Pointe ménages]", "Courbes. Axe X : Dim_Temps[libelle] (trié par id_temps). Légende : Dim_TypeClient[code_segment]. Valeur : [kWh moyen par compteur]. Ajouter Dim_Date[type_jour] en segment : comparer jours ouvrés et dimanche."),
      ("matrice", 2, 2, 78, 32, "Titre : « La journée et l'après-midi concentrent 52 % de l'énergie »", "Matrice (analyse CUBE). Lignes : Dim_TypeClient[code_segment]. Colonnes : Dim_Temps[tranche] (triée par ordre_tranche). Valeur : [Consommation (MWh)], « Afficher en tant que : % du total général ». Mise en forme : échelle de couleurs."),
      ("barre", 82, 2, 76, 32, "Titre : [Titre Heures creuses]", "Barres groupées. Axe : Dim_TypeClient[libelle_segment]. Valeur : [Part HC %]. Ligne de référence constante à 20 % (volet Analyse).")],
     D + "2_tactique_commercial.png")
page("Page 2 bis / 3 - Tactique (technique)", "Responsable technique : où le réseau est-il fragile ?",
     "Public : responsable technique. Question : quelles zones et quels moments prioriser pour la maintenance ? Segments : Période, Région.",
     [("segment", 2, 70, 156, 6.5, "Segments : Dim_Date (entre deux dates)  |  Dim_Zone[Région]", ""),
      ("carte", 2, 53, 37, 15, "SAIDI annualisé (h)", "[SAIDI annualisé (h)], couleur [Couleur SAIDI]."),
      ("carte", 41, 53, 37, 15, "SAIFI annualisé", "[SAIFI annualisé], couleur [Couleur SAIFI]."),
      ("carte", 80, 53, 37, 15, "Durée moyenne d'une coupure (min)", "[Durée moyenne coupure (min)]."),
      ("carte", 119, 53, 39, 15, "Coupures sous la pluie", "[Part coupures sous la pluie %]."),
      ("barre", 2, 2, 62, 49, "Titre : [Titre Zones fragiles]", "Barres horizontales. Axe : Dim_Zone[quartier]. Valeur : [SAIDI annualisé (h)]. Filtre du visuel : N premiers = 10 par [SAIDI annualisé (h)]. Couleur des barres : valeur du champ [Couleur SAIDI]."),
      ("barre", 66, 27, 92, 24, "Titre : « Les coupures doublent en saison des pluies »", "Histogramme empilé. Axe X : Dim_Date[annee_mois]. Valeur : [Nb coupures client]. Légende : Dim_Meteo[categorie]."),
      ("matrice", 66, 2, 92, 23, "Titre : « Détail par région et quartier »", "Matrice. Lignes : hiérarchie Région > quartier. Valeurs : [Nb incidents], [Nb coupures client], [SAIDI (h)], [Durée moyenne coupure (min)]. Icônes de mise en forme conditionnelle sur le SAIDI.")],
     D + "2bis_tactique_technique.png")
page("Page 3 / 3 - Opérationnel", "Contrôle des pertes : quels compteurs vérifier cette semaine ?",
     "Public : responsable des pertes. Clic droit sur un compteur > Extraire > « Courbe de charge » pour voir sa courbe. Segments : Région, Segment.",
     [("segment", 2, 70, 156, 6.5, "Segments : Dim_Zone[Région]  |  Dim_TypeClient[code_segment]", ""),
      ("carte", 2, 53, 48, 15, "Titre : [Titre Pertes]", "Carte : [Nb compteurs à contrôler]."),
      ("carte", 2, 36, 48, 15, "Taux de compteurs suspects", "[Taux compteurs suspects %], couleur [Couleur Taux suspects]. Seuils : < 0,5 % vert ; < 1 % orange."),
      ("barre", 2, 2, 48, 32, "Titre : « Où envoyer les équipes ? »", "Barres. Axe : Compteurs_A_Controler[quartier]. Valeur : nombre de code_compteur."),
      ("table", 52, 2, 106, 66, "Titre : « Liste de contrôle, triée par baisse de consommation »", "Tableau. Colonnes de Compteurs_A_Controler : code_compteur, nom_client, code_segment, quartier, premiere_semaine, moy_4_semaines, kwh_semaine, baisse_pct, nb_semaines_signalees. Tri : baisse_pct décroissant. Barres de données sur baisse_pct. Clic droit sur une ligne > Extraire > Courbe de charge.")],
     D + "3_operationnel.png")
page("Page de descente (masquée)", "Courbe de charge d'un compteur signalé",
     "Page d'extraction (drill-through). Champ d'extraction : Compteurs_A_Controler[code_compteur]. Bouton « Retour » en haut à gauche (ajouté automatiquement).",
     [("carte", 2, 53, 48, 23, "Titre : [Titre Courbe]", "Cartes : Compteurs_A_Controler[baisse_pct], [premiere_semaine], [code_segment], puissance souscrite (Compteurs_Courbe)."),
      ("segment", 52, 70, 106, 6.5, "Segment : Dim_Date[date] (entre deux dates), réglé sur les 8 semaines autour de la détection", ""),
      ("ligne", 52, 27, 106, 41, "Titre : « La consommation s'effondre à partir de la semaine signalée »", "Courbe. Axe X : Courbe_Charge[horodatage] (ou Dim_Date[date] pour une vue par jour). Valeur : [kWh courbe]. Ligne constante = moyenne des 4 semaines précédentes (volet Analyse)."),
      ("ligne", 52, 2, 106, 23, "Titre : « La tension reste normale : ce n'est pas une coupure »", "Courbe. Axe X : Courbe_Charge[horodatage]. Valeur : [Tension moyenne (V)]. Une tension normale avec une consommation nulle oriente vers une panne de compteur ou une fraude."),
      ("table", 2, 2, 48, 49, "Comparaison : compteurs témoins", "Segment sur Compteurs_Courbe[categorie] (À contrôler / Témoin) pour comparer avec une courbe normale du même segment.")],
     D + "4_page_descente_courbe.png")
print("ok")
