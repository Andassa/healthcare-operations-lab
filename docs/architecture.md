# Architecture du laboratoire

## Objectif

Le dépôt `healthcare-operations-lab` est un prototype académique indépendant. Il produit des preuves expérimentales reproductibles sur données synthétiques, sans dépendre d’un système d’information sanitaire propriétaire.

## Couches logicielles

1. **Configuration** (`configs/`, `config.py`) — profils `quick` et `full`, graine, volumes, paramètres scientifiques.
2. **Génération** (`data_generation/`) — réseau de dispensaires fictifs, rendez-vous, consultations, pharmacie, stocks.
3. **Validation** (`validation/`) — contrôles d’intégrité, chronologie, conservation des stocks, fixtures invalides.
4. **Entrepôt** (`warehouse/`, `sql/`) — modèle dimensionnel DuckDB, exports CSV/Parquet.
5. **Analytique** (`analytics/`) — indicateurs, cubes OLAP, matrices.
6. **Prévision** (`forecasting/`) — naïve, moyenne mobile, SES, Holt.
7. **Optimisation** (`optimization/`) — affectation de rendez-vous gloutonne vs CP-SAT.
8. **Simulation** (`simulation/`) — SimPy, scénarios A/B/C, réplications.
9. **Recommandations** (`recommendations/`) — règles déterministes non cliniques.
10. **Restitution** (`reporting/`, `dashboard/`, `powerbi/`) — figures, Streamlit, kit Power BI.

## Flux d’exécution

`generate-data` → `validate` → `build-warehouse` → `analyze` → `forecast` → `optimize` → `simulate` → `olap` → `recommend` → `figures` → `export-powerbi` → `manifest`.

La commande `run-all` enchaîne ces étapes.

## Choix techniques

- DuckDB pour un data mart local sans serveur.
- OR-Tools CP-SAT pour un modèle d’affectation à variables binaires.
- SimPy pour une simulation à événements discrets journalière (terminante).
- Streamlit pour la démonstration interactive vérifiable localement.
- Power BI Desktop reste un consommateur externe des exports CSV.
