"""SimPy discrete-event simulation of a synthetic dispensary day (CRN design)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np
import pandas as pd
import simpy
from scipy import stats

from healthcare_lab.config import LabConfig

PatientKind = Literal["walk_in", "appointment"]

PEAK_START_HOUR = 9
PEAK_END_HOUR = 11
POST_CLOSE_HORIZON_MINUTES = 180.0
DEFAULT_MEAN_PATIENCE_MINUTES = 55.0


@dataclass(frozen=True)
class Scenario:
    name: str
    n_practitioners: int
    peak_boost_practitioners: int
    redistribute_appointments: bool


@dataclass
class PatientRecord:
    patient_id: int
    kind: PatientKind
    walk_in_arrival_min: float
    appointment_nominal_min: float
    registration_min: float
    service_min: float
    patience_min: float

    def arrival_min(self, scenario: Scenario, open_hour: int, close_hour: int) -> float:
        if self.kind == "walk_in":
            return self.walk_in_arrival_min
        nominal = self.appointment_nominal_min
        if scenario.redistribute_appointments:
            return _shift_appointment_arrival(nominal, open_hour, close_hour)
        return nominal


@dataclass
class ReplicationPopulation:
    patients: list[PatientRecord]
    seed: int


@dataclass(frozen=True)
class PractitionerSpec:
    practitioner_id: int
    available_from_min: float
    """Earliest minute (from open) at which a new consultation may start."""
    available_until_min: float
    """Latest minute at which a new consultation may start (exclusive of overtime finish)."""
    is_peak_extra: bool


@dataclass
class ServiceEvent:
    practitioner_id: int
    is_peak_extra: bool
    service_start: float
    service_end: float
    scheduled_end: float


@dataclass
class ReplicationMetrics:
    waiting_minutes: list[float]
    n_arrivals: int
    n_treated: int
    n_abandoned: int
    n_present_at_close: int
    n_present_at_sim_end: int
    overtime_minutes: float
    overtime_staff_minutes: float
    planned_staff_minutes: float
    busy_scheduled_minutes: float
    utilisation_scheduled: float
    conservation_residual: int
    n_extra_starts_after_peak: int = 0
    service_events: list[ServiceEvent] = field(default_factory=list)

    @property
    def utilisation_open(self) -> float:
        """Alias kept for paired-comparison keys / CSV continuity."""
        return self.utilisation_scheduled


def run_simulation(cfg: LabConfig) -> dict[str, Any]:
    sim = cfg.section("simulation")
    gen = cfg.section("generation")
    n_rep = int(sim["replications_quick"] if cfg.profile == "quick" else sim["replications_full"])
    base_rate = float(sim["base_arrival_rate_per_hour"])
    mean_service = float(sim["mean_service_minutes"])
    mean_reg = float(sim["mean_registration_minutes"])
    open_h = int(sim["day_open_hour"])
    close_h = int(sim["day_close_hour"])
    use_crn = bool(sim["common_random_numbers"])
    walk_in_share = float(gen["walk_in_share"])
    day_hours = float(close_h - open_h)

    scenarios = [
        Scenario("A_baseline", n_practitioners=2, peak_boost_practitioners=0, redistribute_appointments=False),
        Scenario("B_peak_capacity", n_practitioners=2, peak_boost_practitioners=1, redistribute_appointments=False),
        Scenario("C_redistributed_slots", n_practitioners=2, peak_boost_practitioners=0, redistribute_appointments=True),
    ]

    per_rep: dict[str, list[ReplicationMetrics]] = {s.name: [] for s in scenarios}
    detail_rows: list[dict[str, Any]] = []

    for r in range(n_rep):
        seed = cfg.seed + r
        population = generate_population(
            seed=seed,
            open_hour=open_h,
            close_hour=close_h,
            base_arrival_rate_per_hour=base_rate,
            mean_service_minutes=mean_service,
            mean_registration_minutes=mean_reg,
            walk_in_share=walk_in_share,
        )
        for sc in scenarios:
            if not use_crn:
                population = generate_population(
                    seed=seed + (abs(hash(sc.name)) % 10_000),
                    open_hour=open_h,
                    close_hour=close_h,
                    base_arrival_rate_per_hour=base_rate,
                    mean_service_minutes=mean_service,
                    mean_registration_minutes=mean_reg,
                    walk_in_share=walk_in_share,
                )
            metrics = simulate_replication(
                population=population,
                scenario=sc,
                open_hour=open_h,
                close_hour=close_h,
            )
            per_rep[sc.name].append(metrics)
            planned_hours = metrics.planned_staff_minutes / 60.0
            rep_mean_wait = (
                float(np.mean(metrics.waiting_minutes)) if metrics.waiting_minutes else float("nan")
            )
            detail_rows.append(
                {
                    "scenario": sc.name,
                    "replication": r,
                    "replication_mean_wait": rep_mean_wait,
                    "n_arrivals": metrics.n_arrivals,
                    "n_treated": metrics.n_treated,
                    "n_abandoned": metrics.n_abandoned,
                    "n_present_at_close": metrics.n_present_at_close,
                    "n_present_at_sim_end": metrics.n_present_at_sim_end,
                    "overtime_minutes": metrics.overtime_minutes,
                    "overtime_staff_minutes": metrics.overtime_staff_minutes,
                    "planned_staff_hours": planned_hours,
                    "utilisation_scheduled": metrics.utilisation_scheduled,
                    "n_extra_starts_after_peak": metrics.n_extra_starts_after_peak,
                    "conservation_residual": metrics.conservation_residual,
                }
            )
            for w in metrics.waiting_minutes:
                detail_rows.append(
                    {"scenario": sc.name, "replication": r, "waiting_minutes": w}
                )

    rows = []
    rep_summaries: dict[str, list[dict[str, float]]] = {s.name: [] for s in scenarios}
    for sc in scenarios:
        reps = per_rep[sc.name]
        rep_mean_waits = [
            float(np.mean(m.waiting_minutes)) if m.waiting_minutes else float("nan") for m in reps
        ]
        all_waits = np.asarray(
            [w for m in reps for w in m.waiting_minutes],
            dtype=float,
        )
        ci_low, ci_high = _student_t_ci(rep_mean_waits)
        peak_hours = float(PEAK_END_HOUR - PEAK_START_HOUR)
        planned_hours_expected = sc.n_practitioners * day_hours + sc.peak_boost_practitioners * peak_hours
        rep_summaries[sc.name] = [
            {
                "replication": i,
                "waiting_mean": rep_mean_waits[i],
                "n_treated": float(reps[i].n_treated),
                "n_arrivals": float(reps[i].n_arrivals),
                "overtime_minutes": float(reps[i].overtime_minutes),
                "n_abandoned": float(reps[i].n_abandoned),
                "utilisation_open": float(reps[i].utilisation_scheduled),
                "overtime_staff_minutes": float(reps[i].overtime_staff_minutes),
                "planned_staff_hours": float(reps[i].planned_staff_minutes / 60.0),
            }
            for i in range(len(reps))
        ]
        rows.append(
            {
                "scenario": sc.name,
                "n_replications": n_rep,
                "n_practitioners_base": sc.n_practitioners,
                "peak_extra_practitioners": sc.peak_boost_practitioners,
                "planned_staff_hours": planned_hours_expected,
                "waiting_mean": float(np.nanmean(rep_mean_waits)),
                "waiting_median": float(np.median(all_waits)) if len(all_waits) else np.nan,
                "waiting_p95": float(np.percentile(all_waits, 95)) if len(all_waits) else np.nan,
                "waiting_mean_ci95_low": ci_low,
                "waiting_mean_ci95_high": ci_high,
                "n_treated_mean": float(np.mean([m.n_treated for m in reps])),
                "n_treated_std": float(np.std([m.n_treated for m in reps], ddof=1)) if n_rep > 1 else 0.0,
                "n_arrivals_mean": float(np.mean([m.n_arrivals for m in reps])),
                "overtime_mean": float(np.mean([m.overtime_minutes for m in reps])),
                "overtime_staff_hours_mean": float(
                    np.mean([m.overtime_staff_minutes for m in reps]) / 60.0
                ),
                "n_abandoned_mean": float(np.mean([m.n_abandoned for m in reps])),
                "n_present_at_close_mean": float(np.mean([m.n_present_at_close for m in reps])),
                "n_present_at_sim_end_mean": float(np.mean([m.n_present_at_sim_end for m in reps])),
                "utilisation_scheduled_mean": float(np.mean([m.utilisation_scheduled for m in reps])),
                "n_extra_starts_after_peak_total": int(sum(m.n_extra_starts_after_peak for m in reps)),
            }
        )

    paired_comparisons = {
        "B_minus_A": _paired_comparison(rep_summaries["A_baseline"], rep_summaries["B_peak_capacity"]),
        "C_minus_A": _paired_comparison(
            rep_summaries["A_baseline"], rep_summaries["C_redistributed_slots"]
        ),
    }

    metrics_df = pd.DataFrame(rows)
    detail_df = pd.DataFrame(detail_rows)
    tables = cfg.path("results_dir") / "tables"
    metrics_dir = cfg.path("results_dir") / "metrics"
    tables.mkdir(parents=True, exist_ok=True)
    metrics_dir.mkdir(parents=True, exist_ok=True)
    metrics_df.to_csv(tables / "simulation_metrics.csv", index=False)
    detail_df.to_csv(tables / "simulation_waiting_details.csv", index=False)

    summary = {
        "replications": n_rep,
        "common_random_numbers": use_crn,
        "scenarios": [s.name for s in scenarios],
        "assumptions": {
            "arrivals": (
                "pre-generated walk-in NHPP thinning and appointment roster; "
                "scenario C shifts appointment arrival times only"
            ),
            "service": "exponential service and registration times (pre-generated per replication)",
            "patience": "pre-generated patience; abandonment if queue wait exceeds patience",
            "horizon": (
                "terminating daily simulation with post-close drain; "
                "conservation checked per replication"
            ),
            "crn": "A/B/C share identical pre-generated populations per replication when enabled",
            "capacity": (
                "individual practitioners share one consultation queue; "
                "peak extra may start new consultations only within [9h, 11h); "
                "consultations started before 11h may finish after 11h with explicit overtime"
            ),
            "staffing": (
                f"planned staff hours = base_practitioners × {day_hours:g}h "
                f"+ peak_extra × {float(PEAK_END_HOUR - PEAK_START_HOUR):g}h; "
                "utilisation_scheduled = busy_within_schedule / planned_staff_minutes"
            ),
            "little_law": "not applied globally because the day is terminating and not steady-state",
        },
        "metrics": rows,
        "paired_comparisons": paired_comparisons,
    }
    (metrics_dir / "simulation.json").write_text(
        json.dumps(summary, indent=2, default=str),
        encoding="utf-8",
    )
    return summary


def build_practitioner_specs(
    scenario: Scenario,
    open_hour: int,
    close_hour: int,
) -> list[PractitionerSpec]:
    close_min = float((close_hour - open_hour) * 60)
    peak_start = float((PEAK_START_HOUR - open_hour) * 60)
    peak_end = float((PEAK_END_HOUR - open_hour) * 60)
    specs: list[PractitionerSpec] = []
    pid = 0
    for _ in range(scenario.n_practitioners):
        specs.append(
            PractitionerSpec(
                practitioner_id=pid,
                available_from_min=0.0,
                # Permanent staff may start until close; drain after close is overtime finish only
                # for consultations already started, plus starts up to close for late patients.
                available_until_min=close_min,
                is_peak_extra=False,
            )
        )
        pid += 1
    for _ in range(scenario.peak_boost_practitioners):
        specs.append(
            PractitionerSpec(
                practitioner_id=pid,
                available_from_min=peak_start,
                available_until_min=peak_end,
                is_peak_extra=True,
            )
        )
        pid += 1
    return specs


def planned_staff_minutes_for(specs: list[PractitionerSpec]) -> float:
    return float(sum(max(0.0, s.available_until_min - s.available_from_min) for s in specs))


def generate_population(
    seed: int,
    open_hour: int,
    close_hour: int,
    base_arrival_rate_per_hour: float,
    mean_service_minutes: float,
    mean_registration_minutes: float,
    walk_in_share: float,
) -> ReplicationPopulation:
    rng = np.random.default_rng(seed)

    walk_times = _thin_walk_in_arrivals(
        rng, open_hour, close_hour, base_arrival_rate_per_hour, walk_in_share
    )
    n_appt = int(rng.poisson(max(1.0, _expected_appointments(base_arrival_rate_per_hour, walk_in_share))))
    appt_times = _sample_appointment_nominal_times(rng, n_appt, open_hour, close_hour)

    patients: list[PatientRecord] = []
    pid = 0
    for t in walk_times:
        patients.append(
            PatientRecord(
                patient_id=pid,
                kind="walk_in",
                walk_in_arrival_min=float(t),
                appointment_nominal_min=float("nan"),
                registration_min=max(0.5, float(rng.exponential(mean_registration_minutes))),
                service_min=max(1.0, float(rng.exponential(mean_service_minutes))),
                patience_min=max(5.0, float(rng.exponential(DEFAULT_MEAN_PATIENCE_MINUTES))),
            )
        )
        pid += 1
    for t in appt_times:
        patients.append(
            PatientRecord(
                patient_id=pid,
                kind="appointment",
                walk_in_arrival_min=float("nan"),
                appointment_nominal_min=float(t),
                registration_min=max(0.5, float(rng.exponential(mean_registration_minutes))),
                service_min=max(1.0, float(rng.exponential(mean_service_minutes))),
                patience_min=max(5.0, float(rng.exponential(DEFAULT_MEAN_PATIENCE_MINUTES))),
            )
        )
        pid += 1

    patients.sort(
        key=lambda p: (
            p.walk_in_arrival_min if p.kind == "walk_in" else p.appointment_nominal_min,
            p.patient_id,
        )
    )
    return ReplicationPopulation(patients=patients, seed=seed)


def simulate_replication(
    population: ReplicationPopulation,
    scenario: Scenario,
    open_hour: int,
    close_hour: int,
) -> ReplicationMetrics:
    close_min = float((close_hour - open_hour) * 60)
    sim_end = close_min + POST_CLOSE_HORIZON_MINUTES
    peak_end = float((PEAK_END_HOUR - open_hour) * 60)
    specs = build_practitioner_specs(scenario, open_hour, close_hour)
    planned = planned_staff_minutes_for(specs)

    env = simpy.Environment()
    reception = simpy.Resource(env, capacity=1)
    # Common FIFO consultation queue: (enqueue_time, patient_id, patient, event)
    consult_queue: simpy.Store = simpy.Store(env)

    waiting_minutes: list[float] = []
    service_events: list[ServiceEvent] = []
    n_treated = 0
    n_abandoned = 0
    n_present_at_close = 0
    n_present_at_sim_end = 0
    overtime_minutes = 0.0
    overtime_staff_minutes = 0.0
    busy_scheduled_minutes = 0.0
    n_extra_starts_after_peak = 0
    in_system = 0
    waiting_ids: set[int] = set()

    scheduled = [
        (p.arrival_min(scenario, open_hour, close_hour), p)
        for p in population.patients
    ]
    scheduled = [(t, p) for t, p in scheduled if t <= close_min]
    scheduled.sort(key=lambda x: (x[0], x[1].patient_id))
    n_arrivals = len(scheduled)

    def mark_present_at_close() -> Any:
        nonlocal n_present_at_close
        yield env.timeout(close_min)
        n_present_at_close = in_system

    def patient_flow_v2(arrival_min: float, patient: PatientRecord) -> Any:
        nonlocal n_abandoned, in_system
        yield env.timeout(max(0.0, arrival_min - env.now))
        in_system += 1
        try:
            with reception.request() as req:
                yield req
                yield env.timeout(patient.registration_min)
            enqueue_time = env.now
            accepted = env.event()
            done = env.event()
            waiting_ids.add(patient.patient_id)
            yield consult_queue.put((enqueue_time, patient.patient_id, patient, accepted, done))
            outcome = yield accepted | env.timeout(max(0.0, patient.patience_min))
            if accepted not in outcome:
                waiting_ids.discard(patient.patient_id)
                n_abandoned += 1
                return
            waiting_minutes.append(float(accepted.value))
            yield done
        finally:
            in_system -= 1

    def _serve(
        spec: PractitionerSpec,
        enqueue_time: float,
        patient: PatientRecord,
        accepted: Any,
        done: Any,
        *,
        count_scheduled_busy: bool,
    ) -> Any:
        nonlocal n_treated, overtime_minutes, overtime_staff_minutes
        nonlocal busy_scheduled_minutes, n_extra_starts_after_peak
        service_start = env.now
        if spec.is_peak_extra and service_start >= peak_end - 1e-9:
            n_extra_starts_after_peak += 1
        wait = service_start - enqueue_time
        if not accepted.triggered:
            accepted.succeed(wait)
        yield env.timeout(patient.service_min)
        service_end = env.now
        if not done.triggered:
            done.succeed()
        scheduled_end = spec.available_until_min
        if count_scheduled_busy:
            sched_busy_start = max(service_start, spec.available_from_min)
            sched_busy_end = min(service_end, scheduled_end)
            if sched_busy_end > sched_busy_start:
                busy_scheduled_minutes += sched_busy_end - sched_busy_start
            overtime_staff_minutes += max(0.0, service_end - scheduled_end)
        else:
            overtime_staff_minutes += (
                max(0.0, service_end - close_min)
                if service_start >= close_min
                else max(0.0, service_end - max(service_start, close_min))
            )
        overtime_minutes += max(0.0, service_end - close_min)
        service_events.append(
            ServiceEvent(
                practitioner_id=spec.practitioner_id,
                is_peak_extra=spec.is_peak_extra,
                service_start=service_start,
                service_end=service_end,
                scheduled_end=scheduled_end if count_scheduled_busy else close_min,
            )
        )
        n_treated += 1

    def practitioner_loop(spec: PractitionerSpec) -> Any:
        if spec.available_from_min > 0:
            yield env.timeout(spec.available_from_min)
        while env.now < sim_end:
            if env.now >= spec.available_until_min:
                break
            remaining_window = spec.available_until_min - env.now
            if remaining_window <= 0:
                break
            get_req = consult_queue.get()
            result = yield get_req | env.timeout(remaining_window)
            if get_req not in result:
                get_req.cancel()
                break
            enqueue_time, pid, patient, accepted, done = get_req.value
            if pid not in waiting_ids:
                continue
            if env.now >= spec.available_until_min:
                yield consult_queue.put((enqueue_time, pid, patient, accepted, done))
                break
            waiting_ids.discard(pid)
            yield from _serve(
                spec, enqueue_time, patient, accepted, done, count_scheduled_busy=True
            )

        # Permanent staff continue draining after close (overtime starts only).
        if not spec.is_peak_extra:
            while env.now < sim_end:
                get_req = consult_queue.get()
                result = yield get_req | env.timeout(sim_end - env.now)
                if get_req not in result:
                    get_req.cancel()
                    break
                enqueue_time, pid, patient, accepted, done = get_req.value
                if pid not in waiting_ids:
                    continue
                waiting_ids.discard(pid)
                yield from _serve(
                    spec, enqueue_time, patient, accepted, done, count_scheduled_busy=False
                )

    env.process(mark_present_at_close())
    for arr, p in scheduled:
        env.process(patient_flow_v2(arr, p))
    for spec in specs:
        env.process(practitioner_loop(spec))

    env.run(until=sim_end)
    n_present_at_sim_end = in_system

    utilisation = busy_scheduled_minutes / planned if planned > 0 else float("nan")
    conservation_residual = n_arrivals - (n_treated + n_abandoned + n_present_at_sim_end)

    return ReplicationMetrics(
        waiting_minutes=waiting_minutes,
        n_arrivals=n_arrivals,
        n_treated=n_treated,
        n_abandoned=n_abandoned,
        n_present_at_close=n_present_at_close,
        n_present_at_sim_end=n_present_at_sim_end,
        overtime_minutes=overtime_minutes,
        overtime_staff_minutes=overtime_staff_minutes,
        planned_staff_minutes=planned,
        busy_scheduled_minutes=busy_scheduled_minutes,
        utilisation_scheduled=utilisation,
        conservation_residual=conservation_residual,
        n_extra_starts_after_peak=n_extra_starts_after_peak,
        service_events=service_events,
    )


def simulate_peak_extra_deterministic() -> dict[str, Any]:
    """Deterministic check: peak extra never starts a new service after 11:00.

    Timeline (open 08:00): peak [60, 120). Permanent #0 busy with long service.
    Patients enqueue at t=50 (before peak), t=70 (during), t=130 (after peak).
    Extra doctor available only in [60, 120).
    """
    open_h, close_h = 8, 17
    close_min = float((close_h - open_h) * 60)
    patients = [
        PatientRecord(0, "walk_in", 50.0, float("nan"), 0.1, 100.0, 500.0),  # holds permanent
        PatientRecord(1, "walk_in", 70.0, float("nan"), 0.1, 10.0, 500.0),  # during peak
        PatientRecord(2, "walk_in", 130.0, float("nan"), 0.1, 10.0, 500.0),  # after peak
    ]
    pop = ReplicationPopulation(patients=patients, seed=0)
    sc = Scenario("B_peak_capacity", n_practitioners=1, peak_boost_practitioners=1, redistribute_appointments=False)
    metrics = simulate_replication(pop, sc, open_h, close_h)
    peak_end = float((PEAK_END_HOUR - open_h) * 60)
    extra_starts = [e for e in metrics.service_events if e.is_peak_extra]
    permanent_starts = [e for e in metrics.service_events if not e.is_peak_extra]
    return {
        "n_treated": metrics.n_treated,
        "n_extra_starts": len(extra_starts),
        "extra_start_times": [e.service_start for e in extra_starts],
        "n_extra_starts_after_peak": sum(1 for e in extra_starts if e.service_start >= peak_end - 1e-9),
        "planned_staff_minutes": metrics.planned_staff_minutes,
        "utilisation_scheduled": metrics.utilisation_scheduled,
        "n_permanent_starts": len(permanent_starts),
        "close_min": close_min,
        "peak_end": peak_end,
        "metric_flag": metrics.n_extra_starts_after_peak,
    }


def simulate_simple_deterministic() -> dict[str, float]:
    """Tiny hand-checkable scenario for tests: 1 server, 2 patients."""
    env = simpy.Environment()
    server = simpy.Resource(env, capacity=1)
    waits: list[float] = []

    def p(arrival: float, service: float) -> Any:
        yield env.timeout(arrival)
        with server.request() as req:
            t0 = env.now
            yield req
            waits.append(env.now - t0)
            yield env.timeout(service)

    env.process(p(0, 10))
    env.process(p(5, 10))
    env.run()
    return {"wait_0": waits[0], "wait_1": waits[1], "mean": float(np.mean(waits))}


def _baseline_rate_per_min(t_min: float, open_hour: int, base_arrival_rate_per_hour: float) -> float:
    hour = open_hour + t_min / 60.0
    if PEAK_START_HOUR <= hour <= PEAK_END_HOUR:
        shape = 1.4
    elif 14 <= hour <= 16:
        shape = 1.2
    else:
        shape = 0.8
    return max(0.2, base_arrival_rate_per_hour * shape) / 60.0


def _expected_appointments(base_arrival_rate_per_hour: float, walk_in_share: float) -> float:
    day_hours = 9.0
    approx_total = base_arrival_rate_per_hour * day_hours * 1.05
    return max(1.0, approx_total * (1.0 - walk_in_share))


def _thin_walk_in_arrivals(
    rng: np.random.Generator,
    open_hour: int,
    close_hour: int,
    base_arrival_rate_per_hour: float,
    walk_in_share: float,
) -> list[float]:
    close_min = float((close_hour - open_hour) * 60)
    lam_max = max(
        _baseline_rate_per_min(t, open_hour, base_arrival_rate_per_hour) for t in np.linspace(0, close_min, 24)
    )
    lam_max = max(lam_max, 1e-6) * max(walk_in_share, 1e-6)
    times: list[float] = []
    t = 0.0
    while t < close_min:
        t += float(rng.exponential(1.0 / lam_max))
        if t >= close_min:
            break
        lam_t = _baseline_rate_per_min(t, open_hour, base_arrival_rate_per_hour) * walk_in_share
        if rng.uniform() < lam_t / lam_max:
            times.append(t)
    return times


def _sample_appointment_nominal_times(
    rng: np.random.Generator,
    n_appt: int,
    open_hour: int,
    close_hour: int,
) -> list[float]:
    if n_appt <= 0:
        return []
    close_min = float((close_hour - open_hour) * 60)
    weights: list[tuple[float, float]] = []
    for hour in range(open_hour, close_hour):
        if PEAK_START_HOUR <= hour < PEAK_END_HOUR:
            w = 3.0
        elif 14 <= hour < 16:
            w = 2.0
        else:
            w = 1.0
        weights.append((float((hour - open_hour) * 60), w))
    probs = np.asarray([w for _, w in weights], dtype=float)
    probs /= probs.sum()
    choices = rng.choice(len(weights), size=n_appt, p=probs)
    minutes = []
    for idx in choices:
        start, _ = weights[idx]
        offset = float(rng.uniform(0.0, 59.0))
        minutes.append(min(close_min - 1e-6, start + offset))
    minutes.sort()
    return minutes


def _shift_appointment_arrival(nominal_min: float, open_hour: int, close_hour: int) -> float:
    """Deterministic within-day reshape of appointment arrivals (same patient count)."""
    close_min = float((close_hour - open_hour) * 60)
    hour = open_hour + nominal_min / 60.0
    if PEAK_START_HOUR <= hour <= PEAK_END_HOUR:
        rel = (hour - PEAK_START_HOUR) / max(1e-9, PEAK_END_HOUR - PEAK_START_HOUR)
        new_hour = 11.0 + rel * 3.0
    elif 14.0 <= hour <= 16.0:
        rel = (hour - 14.0) / 2.0
        new_hour = 12.5 + rel * 2.0
    else:
        new_hour = hour
    t = (new_hour - open_hour) * 60.0
    return float(np.clip(t, 0.0, close_min - 1e-6))


def _student_t_ci(samples: list[float] | np.ndarray, alpha: float = 0.05) -> tuple[float, float]:
    arr = np.asarray([x for x in samples if np.isfinite(x)], dtype=float)
    if len(arr) == 0:
        return float("nan"), float("nan")
    m = float(arr.mean())
    if len(arr) < 2:
        return m, m
    sem = float(stats.sem(arr))
    tcrit = float(stats.t.ppf(1.0 - alpha / 2.0, len(arr) - 1))
    return m - tcrit * sem, m + tcrit * sem


def _paired_comparison(
    baseline: list[dict[str, float]],
    alternative: list[dict[str, float]],
    metrics: tuple[str, ...] = (
        "waiting_mean",
        "n_treated",
        "n_arrivals",
        "overtime_minutes",
        "n_abandoned",
        "utilisation_open",
        "overtime_staff_minutes",
        "planned_staff_hours",
    ),
) -> dict[str, Any]:
    n = min(len(baseline), len(alternative))
    out: dict[str, Any] = {"n_pairs": n}
    for key in metrics:
        diffs = [
            float(alternative[i][key]) - float(baseline[i][key])
            for i in range(n)
            if key in alternative[i]
            and key in baseline[i]
            and np.isfinite(alternative[i][key])
            and np.isfinite(baseline[i][key])
        ]
        mean_diff = float(np.mean(diffs)) if diffs else float("nan")
        lo, hi = _student_t_ci(diffs)
        out[key] = {
            "mean_diff": mean_diff,
            "ci95_low": lo,
            "ci95_high": hi,
        }
    return out
