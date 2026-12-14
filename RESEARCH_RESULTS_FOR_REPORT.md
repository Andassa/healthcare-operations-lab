# RESEARCH_RESULTS_FOR_REPORT

Document autonome destiné à la rédaction du rapport universitaire (Master 1, EMIT — École de Management et d'Innovation Technologique, Université de Fianarantsoa).  
Valeurs issues d’exécutions réelles après corrections scientifiques ciblées V3 (profil `full`, graine `42`).

**Avertissement :** This project is an independent academic research prototype using entirely synthetic healthcare data. It is not an official healthcare information system, and its experimental results do not represent the actual performance of any healthcare institution.

---

## A. Résumé exécutif

Corrections V3 : échantillonnage stratifié réel des séries (tous les centres), causalité temporelle des affectations (`slot_start >= request`), capacité SimPy à praticiens individuels avec fenêtre 9h–11h pour le médecin supplémentaire, figure OLAP lisible, scénario de vérification des recommandations.

Principaux résultats (full / seed 42) :

- Volumes : 20 000 RDV, 49 996 consultations, 99 936 délivrances, 135 772 mouvements, 9 centres, `dim_date` = 728 jours.
- Validation : **29/29**, `critical_ok=true`.
- Prévision (80 séries, 9 centres représentés) : SES meilleure **MAE moyenne** (~1,96) ; les classements MAE / WAPE ne sont pas confondus (définitions ci-dessous).
- Optimisation : **0** affectation antérieure à la demande ; small CP-SAT = exhaustif (coût 62).
- Simulation : A 10,29 min ; B 7,33 min ; C 13,23 min ; staff planifié B = **20 h** ; utilisations ≤ 1 ; **0** démarrage extra après 11 h ; B−A attente IC95 n’inclut pas 0.
- Recommandations du profil full : **aucune** (seuils non dépassés) ; déclenchement vérifié sur fixture séparée.

---

## B. Environnement technique

Python 3.12 + uv (voir `results/manifest.json`).

```bash
uv sync --all-extras
uv run pytest
uv run ruff check src tests dashboard
uv run healthcare-lab run-all --profile full
uv run streamlit run dashboard/app.py
```

Streamlit : démarrage HTTP 200 observé (smoke). Ce n’est **pas** une validation exhaustive des interactions filtrées.

Power BI Desktop : **non exécuté** sur cette machine ; kit CSV/DAX/relations exporté uniquement.

---

## C. Données synthétiques (manifeste exact)

| Entité | Volume |
|---|---:|
| Centres | 9 |
| Services | 6 |
| Patients | 10 000 |
| Ressources | 54 |
| Médicaments | 100 |
| Rendez-vous | 20 000 |
| Consultations | 49 996 |
| Passages d’attente | 49 996 |
| Prescriptions | 99 936 |
| Délivrances | 99 936 |
| Mouvements de stock | 135 772 |
| Capacités ressources | 28 080 |
| Demande théorique | 93 600 |
| dim_date | 728 |

Limite : données entièrement synthétiques ; validité externe non démontrée.

---

## D. Définitions des indicateurs (extrait)

| Indicateur | Définition |
|---|---|
| MAE moyenne | Moyenne non pondérée des MAE par série évaluée |
| RMSE moyenne | Moyenne non pondérée des RMSE par série |
| WAPE moyenne des séries | Moyenne non pondérée des WAPE individuels |
| WAPE globale | Σ\|erreur\| / Σ\|réel\| sur toutes les semaines de test |
| `n_stockout_weeks` | Nombre de semaines calendaires avec ≥1 rupture |
| Utilisation ressources (KPI entrepôt) | Minutes de consultation / minutes de capacité théorique calendaire (moyenne réseau ≈ 5,71 %) |
| Utilisation planifiée (simulation) | Minutes de service dans la fenêtre planifiée / minutes de personnel planifiées (moyennes de scénario ≈ 68–72 % ; **maximum sur une réplication individuelle ≈ 88,73 %**) |
| Staff planifié A/C | 2 × 9 h = 18 h |
| Staff planifié B | 18 h + 2 h (extra 9h–11h) = 20 h |
| Délai d’affectation | `slot_start_min − request_min` (≥ 0 si faisable) |

---

## E. Prévision pharmaceutique

Convention : semaines lundi–dimanche. Échantillonnage round-robin sur strates (profil × centre). Répartition : CTR01–CTR08 = 9 séries, CTR09 = 8 (écart ≤ 1).

| Modèle | MAE moy. | RMSE moy. | WAPE moy. séries | WAPE globale |
|---|---:|---:|---:|---:|
| ses | 1,96 | 2,66 | 1,24 | 0,89 |
| moving_average | 2,02 | 2,76 | 1,31 | 0,91 |
| holt | 2,12 | 2,91 | 1,30 | 0,96 |
| naive | 2,26 | 3,10 | 1,33 | 1,02 |

Sur ce run, SES est meilleure selon MAE, RMSE et les deux WAPE ; cela n’autorise pas à généraliser « meilleur sur toutes métriques » hors de ces agrégats. Export : `forecasting_series_distribution.csv`.

---

## F. Optimisation des rendez-vous

Contrainte dure : `slot_start_min >= request_min` dans compatibilités, glouton, CP-SAT, exhaustif et `validate_solution`. Pas de fallback forçant une compatibilité artificielle. Export détaillé des affectations (demande, heures, créneau, ressource, délai, coût).

| Instance | Méthode | Affectés | Non affectés | Coût | Optimal |
|---|---|---:|---:|---:|---|
| small | greedy | 3 | 1 | 1001 | non |
| small | cpsat / exhaustive | 4 | 0 | 62 | oui |
| medium | greedy | 35 | 5 | 5489 | non |
| medium | cpsat | 35 | 5 | 5474 | oui |
| large | greedy | 105 | 15 | 16450 | non |
| large | cpsat | 106 | 14 | 15461 | oui |

Créneaux antérieurs à la demande dans les affectations exportées : **0**.

---

## G. Simulation SimPy

Praticiens individuels, file commune. Extra : nouveaux démarrages uniquement dans [9h, 11h) ; fin après 11h autorisée avec heures supplémentaires explicites.

| Scénario | Attente moy. | IC95 | Staff planifié | Util. planifiée | Extra après 11h |
|---|---:|---|---:|---:|---:|
| A_baseline | 10,29 | [8,54 ; 12,04] | 18 h | 0,72 | 0 |
| B_peak_capacity | 7,33 | [5,68 ; 8,98] | 20 h | 0,69 | 0 |
| C_redistributed_slots | 13,23 | [10,66 ; 15,80] | 18 h | 0,68 | 0 |

Apparié B−A (attente) : −2,96 ; IC95 [−4,14 ; −1,77] (n’inclut pas 0).  
Apparié C−A : +2,94 ; IC95 [1,00 ; 4,88] (C n’améliore pas A).  
Conservation patients : résidu 0 sur toutes les réplications.

Maximum individuel d’utilisation planifiée (toutes réplications / scénarios) : ≈ 88,73 %. Ce maximum ne contredit pas le KPI entrepôt de 5,71 % : les dénominateurs diffèrent (fenêtre de personnel planifiée vs capacité théorique calendaire globale).

---

## H. OLAP / KPI / recommandations

OLAP : fixture X/Y/Z concordante (`reference_checks.passed=true`). Figure `olap_cube` : trois matrices 3×3 + schéma conceptuel (valeurs fixture).

KPI (full) : attente moyenne 7,95 min ; P95 30 ; satisfaction pharma 97,86 % ; ruptures 2,30 % ; utilisation ressources moyenne réseau 5,71 % (distincte de l’utilisation planifiée de simulation, max. individuel 88,73 %).

Recommandations profil full : fichier vide (aucune règle déclenchée). Vérification séparée : `tests/unit/test_recommendations_rules.py`.

---

## I. Tableau récapitulatif des vérifications indépendantes

| # | Vérification | Résultat |
|---|---|---|
| 1 | Répartition des séries entre centres | 9 centres ; effectifs 9 ou 8 (écart 1) |
| 2 | Créneaux antérieurs aux demandes | **0** |
| 3 | Violations horaires médecin supplémentaire | **0** |
| 4 | Conservation des patients | résidu **0** |
| 5 | Heures de personnel | A/C=18 h, B=20 h ; util. ≤ 1 |
| 6 | Agrégations OLAP | fixture / SQL / pandas OK |
| 7 | Tests scientifiques | **31 passed** ; ruff OK |

---

## J. Limites

Données synthétiques ; Power BI Desktop non exécuté ; Actions GitHub non exécutées sur github.com ; smoke Streamlit ≠ validation UI complète ; validité externe non démontrée.
