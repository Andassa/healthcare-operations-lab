from healthcare_lab.simulation.patient_flow import simulate_simple_deterministic


def test_simple_deterministic_waits():
    out = simulate_simple_deterministic()
    assert out["wait_0"] == 0.0
    assert out["wait_1"] == 5.0
    assert out["mean"] == 2.5
