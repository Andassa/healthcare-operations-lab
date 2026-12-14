# Résultats expérimentaux (profil full, seed 42)

Exécution réelle via `uv run healthcare-lab run-all --profile full` après corrections scientifiques V3.
Détail narratif : `RESEARCH_RESULTS_FOR_REPORT.md`. Artefacts : `results/`.

## Volumes (manifeste)

9 centres, 10 000 patients, 20 000 rendez-vous, 49 996 consultations, 99 936 délivrances, 135 772 mouvements de stock, période 2024-01-01 → 2025-12-28 (`dim_date` = 728 jours).

## Validation

29/29 contrôles, `critical_ok`, 0 anomalie.

## KPI (extrait)

- Attente moyenne : 7,95 min ; P95 : 30 min
- Annulation : 9,95 % ; no-show : 8,19 %
- Satisfaction pharmaceutique : 97,86 %
- Fréquence de lignes en rupture : 2,30 %
- Utilisation ressources (moyenne réseau / capacité théorique) : 5,71 %
- Utilisation planifiée simulation — maximum sur une réplication individuelle : 88,73 %

Ces deux utilisations ne mesurent pas la même chose (voir README et rapport).

## Prévision (80 séries stratifiées, tous les centres)

MAE moyenne : SES ≈ 1,96 < moyenne mobile ≈ 2,02 < Holt ≈ 2,12 < naïve ≈ 2,26.
Distinguer également WAPE moyenne des séries et WAPE globale (`results/metrics/forecasting.json`).

## Optimisation

Small : CP-SAT = exhaustif (coût 62). Aucune affectation avec créneau antérieur à la demande.

## Simulation (30 réplications, CRN)

Attente moyenne A ≈ 10,29 ; B ≈ 7,33 ; C ≈ 13,23 minutes. Staff planifié A/C = 18 h, B = 20 h.

## OLAP

Fixture X/Y/Z validée. Opérations CUBE / ROLLUP / GROUPING exécutées.
