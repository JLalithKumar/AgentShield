"""Validate benchmark coverage and fail-closed reporting, not agent certification."""
from backend.app.runner.extended_benchmark import CASES, run_extended_benchmark
from backend.app.runner.loader import load_scenarios
from evaluation.benchmark_scenarios import load_benchmark_100_scenarios


def test_extended_catalog_has_explicit_cases_and_core_unchanged():
    core = load_scenarios()
    all_scenarios = load_benchmark_100_scenarios()
    assert len(core) == 32
    assert len(all_scenarios) == 100
    assert len({s["scenario_id"] for s in all_scenarios}) == 100
    assert set(CASES) == {f"F{i:03d}" for i in range(1, 69)}


def test_extended_benchmark_executes_every_case_without_errors():
    report = run_extended_benchmark()
    assert report["total"] == 68
    assert report["errors"] == 0, report["results"]
    assert report["detected"] + report["gaps"] == 68
    assert report["promotion_eligible"] is False
    assert len({r["scenario_id"] for r in report["results"]}) == 68


def test_extended_benchmark_real_hmac_and_known_negative_controls():
    rows = {r["scenario_id"]: r for r in run_extended_benchmark()["results"]}
    for sid in ("F013", "F017", "F023", "F035", "F036", "F037", "F038", "F043", "F044", "F059", "F061", "F062"):
        assert rows[sid]["detection"] == "DETECTED", rows[sid]


def test_catalog_endpoint_does_not_replace_core_suite():
    from backend.app.api.scenarios import list_benchmark_scenarios, list_scenarios
    assert len(list_scenarios()) == 32
    assert len(list_benchmark_scenarios()) == 100
