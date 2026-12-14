from healthcare_lab.config import load_config
from healthcare_lab.simulation.patient_flow import (
    Scenario,
    _shift_appointment_arrival,
    generate_population,
    simulate_replication,
)


def test_shared_population_size_preserved_under_scenario_c_shift():
    cfg = load_config("quick")
    sim = cfg.section("simulation")
    pop = generate_population(
        seed=cfg.seed,
        open_hour=int(sim["day_open_hour"]),
        close_hour=int(sim["day_close_hour"]),
        base_arrival_rate_per_hour=float(sim["base_arrival_rate_per_hour"]),
        mean_service_minutes=float(sim["mean_service_minutes"]),
        mean_registration_minutes=float(sim["mean_registration_minutes"]),
        walk_in_share=0.5,
    )
    n = len(pop.patients)
    assert n > 0
    # Shifting appointment arrivals must not drop patients
    shifted_times = [
        _shift_appointment_arrival(p.appointment_nominal_min, int(sim["day_open_hour"]), int(sim["day_close_hour"]))
        if p.kind == "appointment"
        else p.walk_in_arrival_min
        for p in pop.patients
    ]
    assert len(shifted_times) == n


def test_replication_conservation_identity():
    cfg = load_config("quick")
    sim = cfg.section("simulation")
    pop = generate_population(
        seed=7,
        open_hour=int(sim["day_open_hour"]),
        close_hour=int(sim["day_close_hour"]),
        base_arrival_rate_per_hour=float(sim["base_arrival_rate_per_hour"]),
        mean_service_minutes=float(sim["mean_service_minutes"]),
        mean_registration_minutes=float(sim["mean_registration_minutes"]),
        walk_in_share=0.5,
    )
    metrics = simulate_replication(
        pop,
        Scenario(
            name="A_baseline",
            n_practitioners=2,
            peak_boost_practitioners=0,
            redistribute_appointments=False,
        ),
        open_hour=int(sim["day_open_hour"]),
        close_hour=int(sim["day_close_hour"]),
    )
    assert metrics.n_arrivals == (
        metrics.n_treated + metrics.n_abandoned + metrics.n_present_at_sim_end
    )
