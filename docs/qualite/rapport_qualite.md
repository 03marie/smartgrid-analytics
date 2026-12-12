# Rapport qualité de l'ETL

*Généré automatiquement le 12/12/2026 à 00:00 (`python -m etl --rapport`).*

## Synthèse

- Lots mensuels chargés : **18 / 18** en succès.
- Faits de consommation : **51 318 321** lignes, soit **21 710,0 MWh**.
- Qualité des lignes : 51 154 849 mesurées, 153 547 interpolées, 9 925 corrigées.
- Incidents : **41 214**, dont 419 avec une durée estimée (retour de tension non reçu).
- Contrôles en erreur : **0** ; en attention : 0.

## Détail par mois

| Mois | Statut | Durée (s) | Lignes source | Lignes chargées | Manquantes (%) | Aberrantes (%) | Doublons | Somme kWh | Contrôles |
|---|---|---|---|---|---|---|---|---|---|
| 2024-07 | SUCCES | 24,3 | 2 826 032 | 2 834 202 | 0,33 | 0,021 | 300 | OK | ✅ |
| 2024-08 | SUCCES | 28,3 | 2 839 952 | 2 848 033 | 0,30 | 0,019 | 300 | OK | ✅ |
| 2024-09 | SUCCES | 27,7 | 2 754 223 | 2 762 238 | 0,32 | 0,018 | 288 | OK | ✅ |
| 2024-10 | SUCCES | 25,3 | 2 854 613 | 2 862 797 | 0,30 | 0,020 | 301 | OK | ✅ |
| 2024-11 | SUCCES | 23,0 | 2 765 953 | 2 774 117 | 0,32 | 0,019 | 290 | OK | ✅ |
| 2024-12 | SUCCES | 25,3 | 2 861 151 | 2 869 531 | 0,31 | 0,020 | 263 | OK | ✅ |
| 2025-01 | SUCCES | 26,7 | 2 869 775 | 2 878 268 | 0,32 | 0,019 | 312 | OK | ✅ |
| 2025-02 | SUCCES | 23,1 | 2 598 885 | 2 606 425 | 0,31 | 0,021 | 283 | OK | ✅ |
| 2025-03 | SUCCES | 29,7 | 2 879 633 | 2 887 972 | 0,32 | 0,020 | 299 | OK | ✅ |
| 2025-04 | SUCCES | 25,6 | 2 797 852 | 2 805 950 | 0,31 | 0,020 | 295 | OK | ✅ |
| 2025-05 | SUCCES | 24,3 | 2 899 095 | 2 907 274 | 0,32 | 0,020 | 323 | OK | ✅ |
| 2025-06 | SUCCES | 22,9 | 2 809 874 | 2 818 063 | 0,33 | 0,020 | 327 | OK | ✅ |
| 2025-07 | SUCCES | 23,7 | 2 911 880 | 2 920 279 | 0,32 | 0,019 | 291 | OK | ✅ |
| 2025-08 | SUCCES | 24,9 | 2 919 440 | 2 927 752 | 0,32 | 0,020 | 276 | OK | ✅ |
| 2025-09 | SUCCES | 24,3 | 2 836 383 | 2 844 688 | 0,31 | 0,018 | 264 | OK | ✅ |
| 2025-10 | SUCCES | 25,2 | 2 938 885 | 2 947 445 | 0,32 | 0,018 | 284 | OK | ✅ |
| 2025-11 | SUCCES | 23,9 | 2 854 174 | 2 862 515 | 0,31 | 0,019 | 275 | OK | ✅ |
| 2025-12 | SUCCES | 24,7 | 2 952 274 | 2 960 772 | 0,31 | 0,020 | 317 | OK | ✅ |

## Contrôles effectués à chaque lot

| Contrôle | Ce qui est vérifié | Seuils |
|---|---|---|
| Volume source → cible | toute ligne préparée est chargée (aucune sans correspondance dans les dimensions) | ERREUR si une ligne manque |
| Mesures valides chargées | chaque mesure valide reçue se retrouve dans l'entrepôt avec qualite = MESURE | ERREUR si écart |
| Somme de contrôle kWh | somme des kWh valides de la source = somme des kWh mesurés de la partition | ERREUR si écart ≥ 0,01 kWh |
| Taux de valeurs manquantes | demi-heures attendues (compteur en service) sans mesure | OK < 1 %, ATTENTION < 5 % |
| Taux de valeurs aberrantes | kWh négatifs ou impossibles, tension hors plage | OK < 0,1 % |
| Doublons | mesures reçues deux fois | information |
| Compteurs inconnus | mesures d'un compteur absent du référentiel | ATTENTION si > 0 |
| Incidents | incidents lus dans Cassandra = incidents chargés | ATTENTION si écart |
| Montant estimé | chiffre d'affaires du mois non nul | ERREUR si nul |

![Qualité par mois](qualite_par_mois.png)
