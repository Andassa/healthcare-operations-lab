# Dictionnaire de données

Toutes les entités sont synthétiques.

## Dimensions

| Table | Clé | Description |
|---|---|---|
| dim_date | date_key | Calendrier expérimental (année, trimestre, mois, jour, semaine) |
| dim_time | time_key | Heure 0–23 et partie de journée |
| dim_center | center_id | Centre / dispensaire générique |
| dim_service | service_id | Service organisationnel |
| dim_medication | medication_id | Médicament synthétique et profil de demande |
| dim_resource | resource_id | Ressource / professionnel fictif |

## Faits et grains

| Table | Grain |
|---|---|
| fact_consultation | Une consultation individuelle clôturée |
| fact_appointment | Un rendez-vous (honoré, annulé, no-show ou planifié) |
| fact_waiting_time | Un épisode d’attente lié à une consultation |
| fact_prescription | Une ligne de prescription |
| fact_dispensing | Une tentative de délivrance pour une ligne |
| fact_inventory_movement | Un mouvement de stock (réception, délivrance, perte) |
| fact_resource_capacity | Capacité journalière d’une ressource (créneaux) |

## Définitions pharmaceutiques

- Quantité prescrite : quantité écrite sur la ligne de prescription.
- Quantité demandée : quantité présentée à la pharmacie (égale à la prescription dans ce modèle).
- Quantité délivrée : quantité effectivement sortie du stock (≤ demandée).
- Consommation pharmaceutique analysée en prévision : quantité délivrée agrégée par semaine.
- Demande théorique : variable latente du générateur, utilisée uniquement pour analyser le biais de rupture, jamais comme feature opérationnelle observable.
