"""Appointment slot assignment with a greedy baseline and OR-Tools CP-SAT."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd
from ortools.sat.python import cp_model

from healthcare_lab.config import LabConfig

# Planning epoch for synthetic datetimes (minute resolution in the solver).
_PLANNING_EPOCH = datetime(2026, 1, 6, 8, 0, 0)

UNASSIGNED_PENALTY = 1000
DELAY_COST_PER_MINUTE = 1
PREFERENCE_COST_PER_HOUR = 1


@dataclass
class AssignmentInstance:
    name: str
    n_demands: int
    n_slots: int
    slot_start_min: np.ndarray  # minutes from planning epoch
    slot_duration_min: np.ndarray
    resource_id: np.ndarray
    request_min: np.ndarray
    preferred_min: np.ndarray
    demand_duration_min: np.ndarray
    compatible_resources: list[frozenset[int]]
    compatible: np.ndarray  # bool (demands x slots)
    overlap_pairs: list[tuple[int, int]] = field(default_factory=list)


def run_optimization(cfg: LabConfig) -> dict[str, Any]:
    opt = cfg.section("optimization")
    rng = np.random.default_rng(cfg.seed)
    sizes = [
        ("small", int(opt["n_demands_small"]), int(opt["n_slots_small"])),
        ("medium", int(opt["n_demands_medium"]), int(opt["n_slots_medium"])),
        ("large", int(opt["n_demands_large"]), int(opt["n_slots_large"])),
    ]
    instances: list[AssignmentInstance] = [
        make_instance(name, nd, ns, rng) for name, nd, ns in sizes
    ]
    instances.append(make_saturated_instance(rng))
    instances.append(make_incompatible_demands_instance(rng))

    rows = []
    assignments = []
    time_limit = float(opt["solver_time_limit_seconds"])

    for inst in instances:
        greedy = solve_greedy(inst)
        cpsat = solve_cpsat(inst, time_limit=time_limit)
        for method, sol in [("greedy", greedy), ("cpsat", cpsat)]:
            rows.append(_metrics_row(inst, method, sol))
            for a in sol["assignments"]:
                assignments.append({"instance": inst.name, "method": method, **a})

        if (
            inst.name == "small"
            and inst.n_demands <= 4
            and inst.n_slots <= 4
        ):
            exhaustive = exhaustive_best(inst)
            exh_assignments = exhaustive["assignments"]
            n_unassigned = exhaustive["n_unassigned"]
            rows.append(
                {
                    "instance": inst.name,
                    "n_demands": inst.n_demands,
                    "n_slots": inst.n_slots,
                    "method": "exhaustive",
                    "n_assigned": exhaustive["n_assigned"],
                    "n_unassigned": n_unassigned,
                    "total_cost": exhaustive["total_cost"],
                    "mean_delay": _mean_delay(inst, exh_assignments),
                    "feasible": validate_solution(inst, exh_assignments, n_unassigned),
                    "status": "EXHAUSTIVE",
                    "solve_seconds": exhaustive["solve_seconds"],
                    "objective_bound": exhaustive["total_cost"],
                    "optimality_gap": 0.0,
                    "is_proven_optimal": True,
                }
            )

    metrics_df = pd.DataFrame(rows)
    assign_df = pd.DataFrame(assignments)
    tables = cfg.path("results_dir") / "tables"
    metrics = cfg.path("results_dir") / "metrics"
    metrics_df.to_csv(tables / "optimization_metrics.csv", index=False)
    assign_df.to_csv(tables / "optimization_assignments.csv", index=False)
    summary = {
        "instances": [(i.name, i.n_demands, i.n_slots) for i in instances],
        "note": "A solution is proven optimal only when status is OPTIMAL or method is exhaustive.",
        "metrics": rows,
    }
    (metrics / "optimization.json").write_text(
        json.dumps(summary, indent=2, default=str), encoding="utf-8"
    )
    return summary


def _metrics_row(inst: AssignmentInstance, method: str, sol: dict[str, Any]) -> dict[str, Any]:
    return {
        "instance": inst.name,
        "n_demands": inst.n_demands,
        "n_slots": inst.n_slots,
        "method": method,
        "n_assigned": sol["n_assigned"],
        "n_unassigned": sol["n_unassigned"],
        "total_cost": sol["total_cost"],
        "mean_delay": sol.get("mean_delay"),
        "feasible": sol["feasible"],
        "status": sol.get("status", "n/a"),
        "solve_seconds": sol["solve_seconds"],
        "objective_bound": sol.get("objective_bound"),
        "optimality_gap": sol.get("optimality_gap"),
        "is_proven_optimal": sol.get("is_proven_optimal", False),
    }


def _minute_of_day(dt: datetime) -> int:
    return dt.hour * 60 + dt.minute


def _build_compatible_matrix(
    n_demands: int,
    n_slots: int,
    compatible_resources: list[frozenset[int]],
    demand_duration_min: np.ndarray,
    slot_duration_min: np.ndarray,
    resource_id: np.ndarray,
    request_min: np.ndarray,
    slot_start_min: np.ndarray,
) -> np.ndarray:
    """Compatibility requires resource, duration, and temporal causality.

    Hard constraint: ``slot_start_min[s] >= request_min[d]``.
    Demands with no feasible slot remain fully incompatible (may stay unassigned).
    """
    compatible = np.zeros((n_demands, n_slots), dtype=bool)
    for d in range(n_demands):
        for s in range(n_slots):
            if resource_id[s] not in compatible_resources[d]:
                continue
            if slot_duration_min[s] < demand_duration_min[d]:
                continue
            if int(slot_start_min[s]) < int(request_min[d]):
                continue
            compatible[d, s] = True
    return compatible


def _overlap_pairs_for(
    n_slots: int,
    slot_start_min: np.ndarray,
    slot_duration_min: np.ndarray,
    resource_id: np.ndarray,
) -> list[tuple[int, int]]:
    pairs: list[tuple[int, int]] = []
    for s1 in range(n_slots):
        end1 = int(slot_start_min[s1]) + int(slot_duration_min[s1])
        for s2 in range(s1 + 1, n_slots):
            if resource_id[s1] != resource_id[s2]:
                continue
            start2 = int(slot_start_min[s2])
            end2 = start2 + int(slot_duration_min[s2])
            if int(slot_start_min[s1]) < end2 and start2 < end1:
                pairs.append((s1, s2))
    return pairs


def hour_distance_minutes(t_a: int, t_b: int) -> int:
    return abs(t_a // 60 - t_b // 60)


def delay_minutes(request_min: int, slot_start_min: int) -> int:
    """Signed delay in minutes. Negative means the slot starts before the request."""
    return int(slot_start_min) - int(request_min)


def assignment_cost(inst: AssignmentInstance, demand: int, slot: int) -> int:
    dly = delay_minutes(inst.request_min[demand], inst.slot_start_min[slot])
    if dly < 0:
        raise ValueError(
            f"Illegal assignment: demand {demand} request={inst.request_min[demand]} "
            f"slot={slot} start={inst.slot_start_min[slot]} (slot before request)"
        )
    pref = hour_distance_minutes(inst.preferred_min[demand], inst.slot_start_min[slot])
    return dly * DELAY_COST_PER_MINUTE + pref * PREFERENCE_COST_PER_HOUR


def assignment_record(inst: AssignmentInstance, demand: int, slot: int) -> dict[str, Any]:
    cost = assignment_cost(inst, demand, slot)
    start = int(inst.slot_start_min[slot])
    end = start + int(inst.slot_duration_min[slot])
    return {
        "demand": int(demand),
        "slot": int(slot),
        "request_min": int(inst.request_min[demand]),
        "preferred_min": int(inst.preferred_min[demand]),
        "slot_start_min": start,
        "slot_end_min": end,
        "resource_id": int(inst.resource_id[slot]),
        "delay_minutes": delay_minutes(inst.request_min[demand], start),
        "cost": int(cost),
    }


def slots_temporally_overlap(inst: AssignmentInstance, s1: int, s2: int) -> bool:
    if inst.resource_id[s1] != inst.resource_id[s2]:
        return False
    a0, a1 = int(inst.slot_start_min[s1]), int(inst.slot_start_min[s1]) + int(
        inst.slot_duration_min[s1]
    )
    b0, b1 = int(inst.slot_start_min[s2]), int(inst.slot_start_min[s2]) + int(
        inst.slot_duration_min[s2]
    )
    return a0 < b1 and b0 < a1


def make_instance(
    name: str, n_demands: int, n_slots: int, rng: np.random.Generator
) -> AssignmentInstance:
    n_resources = max(1, n_slots // 4)
    resource_id = np.array([i % n_resources for i in range(n_slots)], dtype=int)
    slot_duration_min = np.full(n_slots, 30, dtype=int)
    base_day = _minute_of_day(_PLANNING_EPOCH)
    slot_start_min = np.array(
        [base_day + 60 * (i // n_resources) + 15 * (i % 3) for i in range(n_slots)],
        dtype=int,
    )

    demand_duration_min = np.full(n_demands, 30, dtype=int)
    request_min = base_day + rng.integers(0, 240, size=n_demands)
    preferred_min = request_min + rng.integers(-60, 121, size=n_demands)

    compatible_resources: list[frozenset[int]] = []
    for _ in range(n_demands):
        mask = rng.random(n_resources) < 0.65
        if not mask.any():
            mask[int(rng.integers(0, n_resources))] = True
        compatible_resources.append(frozenset(np.flatnonzero(mask).tolist()))

    if name == "small" and n_demands == 4 and n_slots == 4:
        resource_id = np.array([0, 0, 1, 1], dtype=int)
        slot_start_min = np.array([480, 540, 480, 540], dtype=int)
        slot_duration_min = np.array([30, 30, 30, 30], dtype=int)
        request_min = np.array([480, 480, 540, 478], dtype=int)
        preferred_min = np.array([480, 540, 540, 480], dtype=int)
        compatible_resources = [
            frozenset({0, 1}),
            frozenset({0, 1}),
            frozenset({0, 1}),
            frozenset({0}),
        ]

    compatible = _build_compatible_matrix(
        n_demands,
        n_slots,
        compatible_resources,
        demand_duration_min,
        slot_duration_min,
        resource_id,
        request_min,
        slot_start_min,
    )
    # No fallback that invents a slot before the request or otherwise forces
    # artificial compatibility: demands without a feasible slot stay unassigned.

    overlap_pairs = _overlap_pairs_for(n_slots, slot_start_min, slot_duration_min, resource_id)

    return AssignmentInstance(
        name=name,
        n_demands=n_demands,
        n_slots=n_slots,
        slot_start_min=slot_start_min,
        slot_duration_min=slot_duration_min,
        resource_id=resource_id,
        request_min=request_min,
        preferred_min=preferred_min,
        demand_duration_min=demand_duration_min,
        compatible_resources=compatible_resources,
        compatible=compatible,
        overlap_pairs=overlap_pairs,
    )


def make_saturated_instance(_rng: np.random.Generator) -> AssignmentInstance:
    """More demands than can be simultaneously served on limited non-overlapping capacity."""
    n_demands, n_slots = 8, 4
    resource_id = np.zeros(n_slots, dtype=int)
    slot_duration_min = np.full(n_slots, 30, dtype=int)
    slot_start_min = np.array([480, 510, 540, 570], dtype=int)
    demand_duration_min = np.full(n_demands, 30, dtype=int)
    base = 480
    request_min = np.full(n_demands, base, dtype=int)
    preferred_min = request_min.copy()
    compatible_resources = [frozenset({0}) for _ in range(n_demands)]
    compatible = _build_compatible_matrix(
        n_demands,
        n_slots,
        compatible_resources,
        demand_duration_min,
        slot_duration_min,
        resource_id,
        request_min,
        slot_start_min,
    )
    overlap_pairs = _overlap_pairs_for(n_slots, slot_start_min, slot_duration_min, resource_id)
    return AssignmentInstance(
        name="saturated",
        n_demands=n_demands,
        n_slots=n_slots,
        slot_start_min=slot_start_min,
        slot_duration_min=slot_duration_min,
        resource_id=resource_id,
        request_min=request_min,
        preferred_min=preferred_min,
        demand_duration_min=demand_duration_min,
        compatible_resources=compatible_resources,
        compatible=compatible,
        overlap_pairs=overlap_pairs,
    )


def make_incompatible_demands_instance(rng: np.random.Generator) -> AssignmentInstance:
    """Some demands have no resource-compatible slot."""
    del rng  # deterministic fixture
    n_demands, n_slots = 5, 4
    resource_id = np.array([0, 0, 1, 1], dtype=int)
    slot_duration_min = np.full(n_slots, 30, dtype=int)
    slot_start_min = np.array([480, 540, 480, 540], dtype=int)
    demand_duration_min = np.full(n_demands, 30, dtype=int)
    request_min = np.array([480, 480, 480, 480, 480], dtype=int)
    preferred_min = request_min.copy()
    compatible_resources = [
        frozenset({0}),
        frozenset({1}),
        frozenset({0, 1}),
        frozenset({99}),
        frozenset({1}),
    ]
    compatible = _build_compatible_matrix(
        n_demands,
        n_slots,
        compatible_resources,
        demand_duration_min,
        slot_duration_min,
        resource_id,
        request_min,
        slot_start_min,
    )
    overlap_pairs = _overlap_pairs_for(n_slots, slot_start_min, slot_duration_min, resource_id)
    return AssignmentInstance(
        name="incompatible",
        n_demands=n_demands,
        n_slots=n_slots,
        slot_start_min=slot_start_min,
        slot_duration_min=slot_duration_min,
        resource_id=resource_id,
        request_min=request_min,
        preferred_min=preferred_min,
        demand_duration_min=demand_duration_min,
        compatible_resources=compatible_resources,
        compatible=compatible,
        overlap_pairs=overlap_pairs,
    )


def _mean_delay(inst: AssignmentInstance, assignments: list[dict[str, Any]]) -> float | None:
    if not assignments:
        return None
    delays = []
    for a in assignments:
        dly = delay_minutes(inst.request_min[a["demand"]], inst.slot_start_min[a["slot"]])
        if dly < 0:
            return float("nan")
        delays.append(dly)
    return float(np.mean(delays))


def _solution_payload(
    inst: AssignmentInstance,
    assignments: list[dict[str, Any]],
    n_unassigned: int,
    total_cost: int,
    solve_seconds: float,
    status: str,
    *,
    objective_bound: float | None = None,
    optimality_gap: float | None = None,
    is_proven_optimal: bool = False,
) -> dict[str, Any]:
    return {
        "assignments": assignments,
        "n_assigned": len(assignments),
        "n_unassigned": n_unassigned,
        "total_cost": total_cost,
        "mean_delay": _mean_delay(inst, assignments),
        "feasible": validate_solution(inst, assignments, n_unassigned),
        "solve_seconds": solve_seconds,
        "status": status,
        "objective_bound": objective_bound,
        "optimality_gap": optimality_gap,
        "is_proven_optimal": is_proven_optimal,
    }


def _greedy_order(inst: AssignmentInstance) -> list[int]:
    def min_feasible_cost(d: int) -> int:
        costs = [
            assignment_cost(inst, d, s)
            for s in range(inst.n_slots)
            if inst.compatible[d, s]
        ]
        return min(costs) if costs else UNASSIGNED_PENALTY

    return sorted(
        range(inst.n_demands),
        key=lambda d: (
            min_feasible_cost(d),
            int(inst.request_min[d]),
        ),
    )


def solve_greedy(inst: AssignmentInstance) -> dict[str, Any]:
    t0 = time.perf_counter()
    used_slots: set[int] = set()
    assignments: list[dict[str, Any]] = []
    total_marginal_cost = 0

    for d in _greedy_order(inst):
        candidates = []
        for s in range(inst.n_slots):
            if not inst.compatible[d, s] or s in used_slots:
                continue
            if any(
                slots_temporally_overlap(inst, s, u) for u in used_slots
            ):
                continue
            candidates.append(s)
        if not candidates:
            continue
        s = min(candidates, key=lambda sl: assignment_cost(inst, d, sl))
        used_slots.add(s)
        rec = assignment_record(inst, d, s)
        total_marginal_cost += int(rec["cost"])
        assignments.append(rec)

    n_unassigned = inst.n_demands - len(assignments)
    total_cost = int(total_marginal_cost + UNASSIGNED_PENALTY * n_unassigned)
    return _solution_payload(
        inst,
        assignments,
        n_unassigned,
        total_cost,
        time.perf_counter() - t0,
        "GREEDY",
    )


def solve_cpsat(inst: AssignmentInstance, time_limit: float = 30.0) -> dict[str, Any]:
    t0 = time.perf_counter()
    model = cp_model.CpModel()
    x: dict[tuple[int, int], cp_model.IntVar] = {}
    for d in range(inst.n_demands):
        for s in range(inst.n_slots):
            if inst.compatible[d, s]:
                x[d, s] = model.NewBoolVar(f"x_{d}_{s}")

    u = [model.NewBoolVar(f"unassigned_{d}") for d in range(inst.n_demands)]

    for d in range(inst.n_demands):
        vars_d = [x[d, s] for s in range(inst.n_slots) if (d, s) in x]
        if vars_d:
            model.Add(sum(vars_d) + u[d] == 1)
        else:
            model.Add(u[d] == 1)

    for s in range(inst.n_slots):
        vars_s = [x[d, s] for d in range(inst.n_demands) if (d, s) in x]
        if vars_s:
            model.Add(sum(vars_s) <= 1)

    for s1, s2 in inst.overlap_pairs:
        vars_pair = [
            x[d, s]
            for d in range(inst.n_demands)
            for s in (s1, s2)
            if (d, s) in x
        ]
        if len(vars_pair) > 1:
            model.Add(sum(vars_pair) <= 1)

    objective_terms: list[Any] = []
    for d in range(inst.n_demands):
        objective_terms.append(UNASSIGNED_PENALTY * u[d])
        for s in range(inst.n_slots):
            if (d, s) not in x:
                continue
            cost = assignment_cost(inst, d, s)
            objective_terms.append(cost * x[d, s])
    model.Minimize(sum(objective_terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    status = solver.Solve(model)
    status_name = solver.StatusName(status)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return _solution_payload(
            inst,
            [],
            inst.n_demands,
            total_cost=UNASSIGNED_PENALTY * inst.n_demands,
            solve_seconds=time.perf_counter() - t0,
            status=status_name,
            is_proven_optimal=False,
        )

    assignments: list[dict[str, Any]] = []
    n_unassigned = 0
    for d in range(inst.n_demands):
        if solver.Value(u[d]) == 1:
            n_unassigned += 1
            continue
        for s in range(inst.n_slots):
            if (d, s) in x and solver.Value(x[d, s]) == 1:
                assignments.append(assignment_record(inst, d, s))
                break

    total_cost = int(solver.ObjectiveValue())
    bound = solver.BestObjectiveBound()
    gap = None
    if total_cost is not None and abs(total_cost) > 0:
        gap = abs(total_cost - bound) / max(1.0, abs(total_cost))

    return _solution_payload(
        inst,
        assignments,
        n_unassigned,
        total_cost,
        time.perf_counter() - t0,
        status_name,
        objective_bound=bound,
        optimality_gap=gap,
        is_proven_optimal=status == cp_model.OPTIMAL,
    )


def exhaustive_best(inst: AssignmentInstance) -> dict[str, Any]:
    """Enumerate assignments for tiny instances (demands <= 4, slots <= 4)."""
    t0 = time.perf_counter()
    best: tuple[int, list[tuple[int, int]], int] | None = None
    n_d, n_s = inst.n_demands, inst.n_slots

    def rec(
        d: int,
        used_slots: set[int],
        assigned: list[tuple[int, int]],
        marginal_cost: int,
    ) -> None:
        nonlocal best
        if d == n_d:
            n_unassigned = n_d - len(assigned)
            total = marginal_cost + UNASSIGNED_PENALTY * n_unassigned
            cand = (total, list(assigned), n_unassigned)
            if best is None or cand[0] < best[0]:
                best = cand
            return
        rec(d + 1, used_slots, assigned, marginal_cost)
        for s in range(n_s):
            if not inst.compatible[d, s] or s in used_slots:
                continue
            if any(slots_temporally_overlap(inst, s, u) for u in used_slots):
                continue
            used_slots.add(s)
            assigned.append((d, s))
            rec(
                d + 1,
                used_slots,
                assigned,
                marginal_cost + assignment_cost(inst, d, s),
            )
            assigned.pop()
            used_slots.remove(s)

    rec(0, set(), [], 0)
    assert best is not None
    assignments = [assignment_record(inst, d, s) for d, s in best[1]]
    return {
        "assignments": assignments,
        "n_assigned": len(assignments),
        "n_unassigned": best[2],
        "total_cost": best[0],
        "solve_seconds": time.perf_counter() - t0,
    }


def validate_no_slot_overlap(assignments: list[dict[str, Any]]) -> bool:
    slots = [a["slot"] for a in assignments]
    return len(slots) == len(set(slots))


def validate_solution(
    inst: AssignmentInstance,
    assignments: list[dict[str, Any]],
    n_unassigned: int,
) -> bool:
    if len(assignments) + n_unassigned != inst.n_demands:
        return False
    demands_seen: set[int] = set()
    slots_seen: dict[int, int] = {}
    for a in assignments:
        d = int(a["demand"])
        s = int(a["slot"])
        if d in demands_seen:
            return False
        demands_seen.add(d)
        if int(inst.slot_start_min[s]) < int(inst.request_min[d]):
            return False
        if not inst.compatible[d, s]:
            return False
        if slots_seen.get(s, 0) >= 1:
            return False
        slots_seen[s] = slots_seen.get(s, 0) + 1
        for other_slot in slots_seen:
            if other_slot == s:
                continue
            if slots_temporally_overlap(inst, s, other_slot):
                return False
        expected = assignment_cost(inst, d, s)
        if int(a.get("cost", expected)) != expected:
            return False
        if delay_minutes(inst.request_min[d], inst.slot_start_min[s]) < 0:
            return False
    return True


def count_slots_before_request(inst: AssignmentInstance, assignments: list[dict[str, Any]]) -> int:
    """Independent audit: number of assignments with slot_start < request."""
    n = 0
    for a in assignments:
        d = int(a["demand"])
        s = int(a["slot"])
        if int(inst.slot_start_min[s]) < int(inst.request_min[d]):
            n += 1
    return n