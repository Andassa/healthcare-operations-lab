# SCIENTIFIC_REVIEW_RESPONSE

Réponse aux corrections scientifiques ciblées (revue V2 → V3).  
Profil de vérification : `full`, seed `42`. Tests : **31 passed**. Ruff : OK.

---

## 1. Échantillonnage des séries temporelles

**Problème :** `_stratified_series_keys` concaténait toutes les séries d’un centre avant le suivant ; les 80 séries venaient de CTR01. `n_stockout_weeks` était un booléen de série.

**Correction :**
- Round-robin sur les strates `(demand_profile, center)`.
- Export `forecasting_series_distribution.csv`.
- `n_stockout_weeks` = nombre de semaines `had_stockout`.
- Agrégats explicites : `mae_mean`, `rmse_mean`, `wape_mean_of_series`, `wape_global`.

**Fichiers :** `src/healthcare_lab/forecasting/models.py`

**Tests :** `tests/scientific/test_forecast_stratification.py`

**Résultat :** CTR01–08 = 9 séries, CTR09 = 8 ; SES MAE ≈ 1,96 (meilleure MAE sur ce run).

**Limite :** un modèle meilleur en MAE n’est pas déclaré meilleur « sur toutes les métriques » sans vérifier chaque indicateur.

---

## 2. Causalité temporelle des rendez-vous

**Problème :** créneaux antérieurs à la demande acceptés ; `delay_minutes` masquait les délais négatifs ; fallback forçait une compatibilité.

**Correction :**
- Contrainte `slot_start_min >= request_min` dans la matrice de compatibilité.
- Suppression du fallback artificiel.
- Glouton / CP-SAT / exhaustif / `validate_solution` alignés.
- Export complet des affectations (heures, délai, coût, ressource).
- `delay_minutes` signé ; coût refusé si délai < 0.

**Fichiers :** `src/healthcare_lab/optimization/appointments.py`

**Tests :** `tests/unit/test_optimization_causality.py`

**Résultat :** **0** créneau antérieur à la demande ; small coût optimal 62 (= exhaustif). Medium : 5 non affectés (pénalité explicite).

---

## 3. Capacité temporelle de la simulation

**Problème :** tokens du médecin supplémentaire jamais retirés après 11 h ; utilisation > 1 ; `resource_cost_index` = 2,5 arbitraire.

**Correction :**
- Praticiens individuels + file commune.
- Extra : démarrages uniquement dans [9h, 11h) ; fin après 11h = overtime.
- Staff planifié : A/C = 18 h, B = 20 h.
- `utilisation_scheduled = busy_scheduled / planned` (≤ 1).

**Fichiers :** `src/healthcare_lab/simulation/patient_flow.py`

**Tests :** `tests/scientific/test_simulation_peak_capacity.py`

**Résultat :** 0 démarrage extra après 11 h ; util. max ≈ 0,72 ; B−A attente ≈ −2,96 (IC95 hors 0). Populations CRN et 30 réplications conservées.

---

## 4. Figure cube OLAP

**Problème :** voxels isométriques superposés, valeurs masquées.

**Correction :** trois matrices 3×3 (Jan/Fév/Mars) + schéma conceptuel ; valeurs = fixture ; largeur ≈ 16 cm. Requêtes OLAP inchangées.

**Fichiers :** `src/healthcare_lab/reporting/figures.py`

**Résultat :** PNG inspecté (1300×1364) ; cellules lisibles.

---

## 5. Recommandations

**Problème :** `recommendations.csv` vide en V2.

**Correction :** seuils du profil principal **non** modifiés ; résultat vide conservé. Fixture de vérification séparée.

**Fichiers / tests :** `tests/unit/test_recommendations_rules.py`

**Résultat full :** 0 recommandation. Test : déclenchement / non-déclenchement / données manquantes OK.

---

## 6. Corrections documentaires

- EMI → **EMIT** (École de Management et d'Innovation Technologique).
- Volumes du manifeste exact.
- Définitions d’indicateurs.
- Power BI non présenté comme exécuté.
- Streamlit HTTP 200 ≠ validation UI complète.
- Limites synthétiques conservées.

**Fichiers :** `RESEARCH_RESULTS_FOR_REPORT.md`, le présent document.

---

## 7. Vérifications indépendantes (récapitulatif)

| # | Contrôle | Résultat |
|---|---|---|
| 1 | Répartition séries / centres | 9 centres, écart ≤ 1 |
| 2 | Créneaux avant demande | 0 |
| 3 | Extra après 11 h | 0 |
| 4 | Conservation patients | 0 |
| 5 | Heures personnel | 18 / 20 / 18 h ; util. ≤ 1 |
| 6 | OLAP | fixture + SQL + pandas OK |
| 7 | Tests | 31 passed ; ruff OK |

---

## Livraison

Archive : `healthcare-operations-lab-review-v3.zip`  
Pas de publication GitHub.
