import numpy as np

from healthcare_lab.optimization.appointments import (
    exhaustive_best,
    make_instance,
    solve_cpsat,
    solve_greedy,
    validate_no_slot_overlap,
)


def test_small_instance_cpsat_matches_exhaustive():
    rng = np.random.default_rng(42)
    inst = make_instance("small", 4, 4, rng)
    exh = exhaustive_best(inst)
    cpsat = solve_cpsat(inst, time_limit=10)
    assert cpsat["feasible"]
    assert cpsat["is_proven_optimal"]
    assert cpsat["total_cost"] == exh["total_cost"]
    assert validate_no_slot_overlap(cpsat["assignments"])


def test_greedy_no_overlap():
    rng = np.random.default_rng(0)
    inst = make_instance("medium", 20, 24, rng)
    sol = solve_greedy(inst)
    assert validate_no_slot_overlap(sol["assignments"])
    assert sol["n_assigned"] + sol["n_unassigned"] == inst.n_demands
