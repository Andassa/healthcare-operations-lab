
from healthcare_lab.config import load_config
from healthcare_lab.data_generation.generator import generate_dataset
from healthcare_lab.validation.checks import validate_dataset


def test_generated_quick_dataset_passes_core_checks():
    cfg = load_config("quick")
    bundle = generate_dataset(cfg, write=False)
    report = validate_dataset(bundle.tables, cfg=None, write=False)
    failed = [c for c in report["checks"] if not c["passed"]]
    # Core integrity must hold on generated data
    critical = {
        "dispensed_le_requested",
        "consultation_chronology",
        "waiting_chronology",
        "no_consult_for_cancelled_or_noshow",
        "stock_conservation",
    }
    critical_failures = [c for c in failed if c["name"] in critical]
    assert not critical_failures, critical_failures


def test_dispensed_never_exceeds_requested():
    cfg = load_config("quick")
    bundle = generate_dataset(cfg, write=False)
    d = bundle.tables["dispensing"]
    assert (d["qty_dispensed"] <= d["qty_requested"]).all()
