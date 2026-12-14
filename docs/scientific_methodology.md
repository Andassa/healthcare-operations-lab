# Méthodologie scientifique

## Principes

1. Reproductibilité (graine, configuration, versions verrouillées).
2. Séparation chronologique pour la prévision (pas de split aléatoire).
3. Comparaison à une méthode de référence (naïve / gloutonne / scénario A).
4. Distinction validité interne (calculs) / validité externe (terrain réel).
5. Transparence des échecs et des limites.

## Indicateurs

Chaque indicateur dispose d’une définition, d’une unité et, le cas échéant, d’un numérateur/dénominateur. Les moyennes d’attente par groupes d’effectifs différents utilisent une moyenne pondérée.

## Prévision

Séries hebdomadaires médicament × centre sur quantités délivrées. Modèles : naïve, moyenne mobile, lissage exponentiel simple, Holt. Validation temporelle train / validation / test. Métriques : MAE, RMSE, biais, WAPE.

## Optimisation

Affectation binaire demandes × créneaux avec compatibilités, capacités et pénalité d’non-affectation. Objectif pondéré. Comparaison glouton / CP-SAT / énumération exhaustive (petite instance).

## Simulation

Journée terminante SimPy. Arrivées de Poisson non homogène. Trois scénarios. Réplications indépendantes avec nombres aléatoires communs lorsque configuré. Intervalles de confiance empiriques sur les moyennes de réplication.

## OLAP

Cubes pharmaceutique et activités. Opérations slice, dice, roll-up, drill-down, pivot, `CUBE`, `ROLLUP`, `GROUPING SETS`. Vérification croisée SQL / Pandas et fixture de référence.
