# Limites

## Validité

- Validité interne : les calculs sont vérifiés par tests et contrôles croisés SQL/Python.
- Validité externe : non démontrée. Aucun résultat ne doit être interprété comme la performance réelle de l’OSTIE ou d’un autre établissement.

## Données

- Données **entièrement synthétiques** ; aucune donnée opérationnelle OSTIE / Constellation Group.
- Volumes du manifeste exact dans `data/sample_for_review/dataset_summary.json` (régénérables).
- Absence de dossiers cliniques détaillés, volontaire.
- Biais de rupture sur les séries de délivrance.

## Méthodes

- Holt sans saisonnalité forcée lorsque l’historique est court.
- MAPE évité sans traitement adapté des zéros.
- CP-SAT : optimalité uniquement si statut `OPTIMAL`.
- Simulation : loi de Little non appliquée globalement (journée terminante).
- Utilisation ressources KPI entrepôt (moyenne réseau ≈ 5,71 %) ≠ utilisation planifiée de simulation (max. réplication individuelle ≈ 88,73 %).
- Power BI : mesures DAX préparées, non exécutées dans Power BI Desktop dans ce dépôt sauf machine équipée.
- Streamlit : un démarrage HTTP 200 est un smoke test, pas une validation exhaustive des interactions.

## Périmètre non couvert

- Plateforme hospitalière complète
- RAG / multi-agents LLM
- Accès à des systèmes de production
