import numpy as np
import pytest

from healthcare_lab.optimization.appointments import (
    _build_compatible_matrix,
    assignment_cost,
    count_slots_before_request,
    delay_minutes,
    make_instance,
    solve_cpsat,
    solve_greedy,
    validate_solution,
)


def test_slot_before_request_is_incompatible():
    compatible = _build_compatible_matrix(
        n_demands=1,
        n_slots=2,
        compatible_resources=[frozenset({0})],
        demand_duration_min=np.array([30]),
        slot_duration_min=np.array([30, 30]),
        resource_id=np.array([0, 0]),
        request_min=np.array([500]),
        slot_start_min=np.array([480, 540]),
    )
    assert compatible[0, 0] is np.False_ or compatible[0, 0] == False  # noqa: E712
    assert compatible[0, 1]


def test_assignment_cost_rejects_negative_delay():
    rng = np.random.default_rng(0)
    inst = make_instance("small", 4, 4, rng)
    # Find a demand/slot pair with slot before request if any exist in arrays
    found = False
    for d in range(inst.n_demands):
        for s in range(inst.n_slots):
            if int(inst.slot_start_min[s]) < int(inst.request_min[d]):
                found = True
                with pytest.raises(ValueError, match="Illegal assignment"):
                    assignment_cost(inst, d, s)
                assert delay_minutes(inst.request_min[d], inst.slot_start_min[s]) < 0
                break
        if found:
            break
    # Demand with request 540 vs slot 480 must exist on the small fixture
    assert found


def test_solvers_never_assign_slot_before_request():
    rng = np.random.default_rng(42)
    for name, nd, ns in [("medium", 40, 48), ("large", 120, 140)]:
        inst = make_instance(name, nd, ns, rng)
        for sol in (solve_greedy(inst), solve_cpsat(inst, 5.0)):
            assert count_slots_before_request(inst, sol["assignments"]) == 0
            assert validate_solution(inst, sol["assignments"], sol["n_unassigned"])
            for a in sol["assignments"]:
                assert a["slot_start_min"] >= a["request_min"]
                assert a["delay_minutes"] >= 0
            assert sol["n_assigned"] + sol["n_unassigned"] == inst.n_demands


def test_no_compatible_slot_may_remain_unassigned():
    """Demands without a temporally feasible slot stay unassigned (no forced fallback)."""
    compatible = _build_compatible_matrix(
        n_demands=1,
        n_slots=1,
        compatible_resources=[frozenset({0})],
        demand_duration_min=np.array([30]),
        slot_duration_min=np.array([30]),
        resource_id=np.array([0]),
        request_min=np.array([600]),
        slot_start_min=np.array([480]),
    )
    assert not compatible[0].any()
