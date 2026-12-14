# Fiches des indicateurs (KPI) : SmartGrid Analytics

Réalisé par DAKO Ulrich et SOMALON Marie-Grégory. Valeurs 2025 : voir le rapport, partie 7.2.


Les seuils mensuels permettent de suivre les indicateurs annuels mois par mois (un objectif de 20 h par an correspond à 100 min par mois). Les tableaux de bord colorent chaque valeur selon ces seuils.

| KPI | Définition et formule | Source | Fréquence | Objectif | Vert / Orange / Rouge |
|---|---|---|---|---|---|
| Consommation totale (MWh) | énergie consommée par le parc : Σ kWh / 1 000 | `dw.fait_consommation`, `mart.kpi_mois` | quotidienne, analysée par mois | suivre la prévision de demande | se lit avec la variation N/N-1 |
| Variation N / N-1 (%) | (Conso N − Conso N-1) / Conso N-1, sur les mois présents les deux années | `mart.kpi_mois` | mensuelle | +3 % à +6 % | +2 à +8 % / 0 à +2 % ou +8 à +12 % / baisse ou plus de +12 % |
| Facteur de pointe | conso moyenne d'une demi-heure de 18 h à 22 h / conso moyenne d'une demi-heure de la journée | `fait_consommation`, `dim_temps` | mensuelle | 1,10 au plus | ≤ 1,10 / ≤ 1,20 / > 1,20 |
| Part des heures creuses (%) | conso de 22 h à 6 h / conso totale | `fait_consommation`, `dim_temps` | mensuelle | 20 % au moins | ≥ 20 % / 15 à 20 % / < 15 % |
| SAIDI (min par client) | Σ (durée de coupure × clients impactés) / nombre de clients | `dw.fait_incidents`, `dw.dim_client` | mensuelle | 1 200 min par an (20 h) | ≤ 100 / ≤ 150 / > 150 min par mois |
| SAIFI (coupures par client) | Σ clients impactés / nombre de clients | `dw.fait_incidents`, `dw.dim_client` | mensuelle | 12 par an | ≤ 1,0 / ≤ 1,5 / > 1,5 par mois |
| Taux de compteurs suspects (%) | compteurs dont la conso hebdomadaire chute de plus de 70 % (semaine complète, compteur actif) / compteurs actifs | `mart.compteurs_suspects` | hebdomadaire | moins de 0,5 % par mois | < 0,5 % / < 1 % / ≥ 1 % |
| Chiffre d'affaires estimé (M FCFA) | Σ kWh × prix HP ou HC de la version du tarif valable à la date (SCD2) | `fait_consommation`, `dim_tarif` | mensuelle | budget = N-1 + 8 % | ≥ 100 % / ≥ 95 % / < 95 % du budget |

**Limites communes.** La consommation inclut 0,3 % de valeurs interpolées (colonne `qualite`). 419 durées de coupure sont estimées. Le chiffre d'affaires exclut abonnements, taxes et impayés : ce n'est pas le montant facturé.
