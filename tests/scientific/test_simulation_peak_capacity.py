from healthcare_lab.simulation.patient_flow import (
    Scenario,
    build_practitioner_specs,
    generate_population,
    planned_staff_minutes_for,
    simulate_peak_extra_deterministic,
    simulate_replication,
)


def test_planned_staff_hours_scenario_b_is_twenty_for_nine_hour_day():
    sc = Scenario("B_peak_capacity", n_practitioners=2, peak_boost_practitioners=1, redistribute_appointments=False)
    specs = build_practitioner_specs(sc, open_hour=8, close_hour=17)
    planned_min = planned_staff_minutes_for(specs)
    assert planned_min == 2 * 9 * 60 + 2 * 60  # 18h + 2h = 20h
    assert planned_min / 60.0 == 20.0


def test_peak_extra_never_starts_after_eleven():
    out = simulate_peak_extra_deterministic()
    assert out["n_extra_starts_after_peak"] == 0
    assert out["metric_flag"] == 0
    assert all(t < out["peak_end"] for t in out["extra_start_times"])
    assert out["utilisation_scheduled"] <= 1.0 + 1e-9


def test_utilisation_scheduled_never_exceeds_one():
    pop = generate_population(
        seed=11,
        open_hour=8,
        close_hour=17,
        base_arrival_rate_per_hour=8.0,
        mean_service_minutes=12.0,
        mean_registration_minutes=2.0,
        walk_in_share=0.5,
    )
    for boost in (0, 1):
        metrics = simulate_replication(
            pop,
            Scenario("T", n_practitioners=2, peak_boost_practitioners=boost, redistribute_appointments=False),
            open_hour=8,
            close_hour=17,
        )
        assert metrics.utilisation_scheduled <= 1.0 + 1e-9
        assert metrics.n_extra_starts_after_peak == 0
        assert metrics.conservation_residual == 0
