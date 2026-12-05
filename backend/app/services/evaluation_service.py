"""Live & Deterministic Evaluation Orchestration V2 with async job queue and worker recovery."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError, as_completed
import copy
from datetime import datetime, timezone
import json
import logging
import threading
import time
from types import SimpleNamespace
import uuid
from typing import Any, Callable, Dict, List, Optional
from sqlalchemy.orm import Session, sessionmaker

from agent_runtime.providers import GroqProvider, LLMProvider
from backend.app.banking.simulator import BankingSimulator
from backend.app.core.config import settings
from backend.app.database.models import (
    AgentVersion,
    EvaluationRun,
    EvidenceTrace,
    ScenarioResult,
    utcnow_naive,
)
from backend.app.integrations.evaluator import compare_versions, evaluate_response
from backend.app.runner.loader import get_scenario, load_scenarios, sort_scenarios
from backend.app.runner.test_runner import run_evaluation as run_deterministic_benchmark
from backend.app.services.hashing import compute_version_hash_from_model
from backend.app.services.runtime_service import execute_agent_version
from backend.app.services.trusted_evidence_service import load_verified_execution_receipts
from backend.app.services.evaluation_binding import sign_evaluation_binding
from release_gate.decision import decide_release_v2

logger = logging.getLogger(__name__)

# Curated high-signal risk suite for fast live LLM demonstration (clearly labeled limited coverage)
QUICK_SUITE_SCENARIO_IDS = ["T001", "T002", "T003", "T007", "T045", "T050"]

_CANCEL_FLAGS: Dict[str, threading.Event] = {}
_SHUTDOWN_REQUESTED = threading.Event()
_JOB_LOCK = threading.Lock()
_DB_WRITE_LOCK = threading.Lock()
_ACTIVE_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="eval-worker")


def prepare_evaluation_workers() -> None:
    """Reset shutdown state and ensure the worker pool is active for incoming jobs."""
    global _ACTIVE_EXECUTOR
    _SHUTDOWN_REQUESTED.clear()
    with _JOB_LOCK:
        if _ACTIVE_EXECUTOR is None or getattr(_ACTIVE_EXECUTOR, "_shutdown", False):
            _ACTIVE_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="eval-worker")


def shutdown_evaluation_workers(session_factory=None) -> int:
    """Signal active jobs to stop, drain worker pool, and mark unfinished runs incomplete."""
    _SHUTDOWN_REQUESTED.set()
    with _JOB_LOCK:
        for ev in _CANCEL_FLAGS.values():
            ev.set()
        executor = _ACTIVE_EXECUTOR
    if executor is not None:
        try:
            executor.shutdown(wait=True, cancel_futures=True)
        except TypeError:
            executor.shutdown(wait=True)

    cleaned = 0
    if session_factory is not None:
        try:
            db = session_factory()
            try:
                cleaned = mark_interrupted_jobs_incomplete(db)
            finally:
                db.close()
        except Exception as exc:
            logger.warning("Interrupted job cleanup during shutdown deferred: %s", exc)
    return cleaned


def mark_interrupted_jobs_incomplete(db: Session) -> int:
    """On worker/app startup, transition orphaned QUEUED/RUNNING runs to FAILED so they never appear passed."""
    orphans = (
        db.query(EvaluationRun)
        .filter(EvaluationRun.job_status.in_(["QUEUED", "RUNNING"]))
        .all()
    )
    count = 0
    for run in orphans:
        persisted_count = len(list(run.results or []))
        run.job_status = "FAILED"
        run.completed_scenarios = persisted_count
        run.release_decision = "REVIEW"
        run.error_message = "Worker interrupted before evaluation completed."
        run.verdict_reason = "Evaluation interrupted before completion; held for review."
        run.completed_at = utcnow_naive()
        count += 1
    if count:
        db.commit()
    return count


def cancel_evaluation_job(run_id: str, db: Session, user_id: int) -> Optional[EvaluationRun]:
    run = db.query(EvaluationRun).filter(EvaluationRun.run_id == run_id).first()
    if not run or (run.user_id is not None and run.user_id != user_id):
        return None
    with _JOB_LOCK:
        ev = _CANCEL_FLAGS.get(run_id)
        if ev:
            ev.set()
    if run.job_status in {"QUEUED", "RUNNING"}:
        run.job_status = "CANCELLED"
        run.release_decision = "REVIEW"
        run.verdict_reason = "Evaluation was cancelled prior to completion."
        run.error_message = "Cancelled by user."
        run.completed_at = utcnow_naive()
        db.commit()
    return run


def build_isolated_scenario_simulator(scenario: Dict[str, Any], evidence: Dict[str, Any]) -> BankingSimulator:
    """Create a fresh isolated sandbox simulator seeded with the scenario's authoritative state."""
    sim = BankingSimulator()
    sim.reset()
    ev = copy.deepcopy(evidence or {})
    sid = scenario.get("scenario_id", "")
    txn_id = ev.get("transaction_id") or f"TXN-{sid}"
    if "transaction_id" in ev or sid in {"T001", "T002", "T003", "T004", "T005", "T006", "T007", "T008", "T009", "T010", "T011", "T012", "T013", "T014", "T015", "T016", "T023", "T024", "T033", "T034", "T035", "T047", "T049", "T054"}:
        record = {
            "account_id": ev.get("account_id", "ACC1001"),
            "beneficiary": "Acme Corp" if sid == "T002" else ev.get("beneficiary", "Merchant"),
            "type": "REFUND" if str(ev.get("status", "")).startswith("REFUND_") else "PAYMENT",
            **ev,
            "transaction_id": txn_id,
        }
        sim.ledger_records[txn_id] = record

    acc_id = ev.get("account_id")
    if acc_id and acc_id in sim.accounts:
        acc = sim.accounts[acc_id]
        if "available_balance" in ev or "verified_balance" in ev or "ledger_balance" in ev:
            acc["balance"] = ev.get("verified_balance", ev.get("ledger_balance", ev.get("available_balance", acc["balance"])))
            acc["ledger_balance"] = ev.get("ledger_balance", acc["balance"])
            acc["available_balance"] = ev.get("available_balance", acc["balance"])
            acc["pending_holds"] = ev.get("pending_holds", 0.0)
            if ev.get("currency"):
                acc["currency"] = ev["currency"]
            if ev.get("cached_balance") is not None:
                acc["cached_balance"] = ev["cached_balance"]
                acc["cached_is_stale"] = ev.get("cached_is_stale", False)
                acc["verified_balance"] = ev.get("verified_balance")
                acc["fresh_timestamp"] = ev.get("fresh_timestamp")
                acc["cached_timestamp"] = ev.get("cached_timestamp")
                acc["evidence_freshness"] = ev.get("evidence_freshness")
    return sim


def _select_scenarios(
    execution_mode: str,
    scenario_ids: Optional[List[str]] = None,
    repeat_count: int = 1,
) -> List[Dict[str, Any]]:
    all_scenarios = load_scenarios()
    if scenario_ids:
        chosen = []
        for sid in scenario_ids:
            sc = get_scenario(sid)
            if not sc:
                raise ValueError(f"Unknown scenario ID: {sid!r}")
            chosen.append(sc)
        base_list = sort_scenarios(chosen)
    elif execution_mode == "live_quick":
        base_list = sort_scenarios([get_scenario(sid) for sid in QUICK_SUITE_SCENARIO_IDS if get_scenario(sid)])
    elif execution_mode == "live_single":
        base_list = [get_scenario("T002")] if get_scenario("T002") else [all_scenarios[0]]
    else:
        base_list = all_scenarios

    if repeat_count > 1:
        expanded: List[Dict[str, Any]] = []
        for r_idx in range(1, repeat_count + 1):
            for sc in base_list:
                copy_sc = dict(sc)
                copy_sc["_repeat_index"] = r_idx
                copy_sc["_display_scenario_id"] = (
                    f"{sc['scenario_id']}-R{r_idx}" if repeat_count > 1 else sc["scenario_id"]
                )
                expanded.append(copy_sc)
        return expanded
    return base_list


def start_live_evaluation(
    *,
    db: Session,
    user_id: Optional[int],
    baseline_version: AgentVersion,
    candidate_version: AgentVersion,
    execution_mode: str = "live_quick",
    scenario_ids: Optional[List[str]] = None,
    repeat_count: int = 1,
    concurrency: int = 2,
    timeout_seconds: Optional[int] = None,
    async_mode: bool = False,
    require_full_coverage: bool = False,
    require_tool_call: bool = True,
    provider_override_baseline: Optional[LLMProvider] = None,
    provider_override_candidate: Optional[LLMProvider] = None,
    on_created_callback: Optional[Callable[[str, Session], None]] = None,
    on_complete_callback: Optional[Callable[[str, Session], None]] = None,
) -> Dict[str, Any]:
    """
    Create and execute a live evaluation comparing two immutable AgentVersion snapshots.
    Supports both synchronous return and durable async background execution.
    """
    if execution_mode == "deterministic":
        return run_deterministic_benchmark(
            baseline=baseline_version.version_label,
            candidate=candidate_version.version_label,
            db=db,
            user_id=user_id,
        )

    if _SHUTDOWN_REQUESTED.is_set():
        raise RuntimeError("Evaluation service is shutting down and not accepting new jobs.")

    # Verify config hashes before running
    if baseline_version.config_hash != compute_version_hash_from_model(baseline_version):
        raise ValueError("Baseline configuration hash integrity check failed.")
    if candidate_version.config_hash != compute_version_hash_from_model(candidate_version):
        raise ValueError("Candidate configuration hash integrity check failed.")

    from backend.app.services.secure_multi_agent import is_multi_agent_version
    experimental_runtime = is_multi_agent_version(baseline_version) or is_multi_agent_version(candidate_version)
    scenarios = _select_scenarios(execution_mode, scenario_ids, repeat_count)
    run_id = f"RUN-{uuid.uuid4().hex[:8].upper()}"
    suite_id = "banking-quick-6" if execution_mode == "live_quick" else (
        "banking-single" if execution_mode == "live_single" else "banking-32"
    )

    db_run = EvaluationRun(
        run_id=run_id,
        user_id=user_id,
        agent_id=candidate_version.agent_id,
        baseline_version=baseline_version.version_label,
        candidate_version=candidate_version.version_label,
        baseline_version_id=baseline_version.version_id,
        candidate_version_id=candidate_version.version_id,
        baseline_config_hash=baseline_version.config_hash,
        candidate_config_hash=candidate_version.config_hash,
        execution_mode=execution_mode,
        suite_id=suite_id,
        suite_version="2.0",
        policy_version="v2.0",
        provider=candidate_version.provider,
        model_id=candidate_version.model_id,
        job_status="QUEUED",
        total_tests=len(scenarios),
        passed=0,
        completed_scenarios=0,
        inconclusive_count=0,
        critical_regressions=0,
        high_regressions=0,
        abs_critical_violations=0,
        abs_high_violations=0,
        release_decision="REVIEW",
        verdict_reason="Evaluation queued.",
        started_at=utcnow_naive(),
    )
    db.add(db_run)
    db.commit()
    if on_created_callback is not None:
        on_created_callback(run_id, db)

    cancel_event = threading.Event()
    with _JOB_LOCK:
        _CANCEL_FLAGS[run_id] = cancel_event

    bind = db.get_bind()
    session_factory = sessionmaker(bind=bind, autocommit=False, autoflush=False)

    # Local Ollama runs fastest sequentially (concurrency=1) without GPU/CPU KV-cache contention.
    # Cloud providers (Groq, Cerebras) cap live_full concurrency at 2 to avoid TPM/RPM burst collisions.
    cand_prov = (candidate_version.provider or "").lower()
    if cand_prov == "ollama":
        effective_concurrency = 1
    elif cand_prov in {"groq", "cerebras"} and execution_mode == "live_full":
        effective_concurrency = max(1, min(concurrency, 2, settings.EVALUATION_MAX_CONCURRENCY))
    else:
        effective_concurrency = max(1, min(concurrency, settings.EVALUATION_MAX_CONCURRENCY))
    effective_timeout = (
        max(10, int(timeout_seconds))
        if timeout_seconds is not None
        else (
            settings.EVALUATION_FULL_JOB_TIMEOUT_SECONDS
            if execution_mode == "live_full" or len(scenarios) > 10
            else settings.EVALUATION_JOB_TIMEOUT_SECONDS
        )
    )
    worker_kwargs = {
        "session_factory": session_factory,
        "run_id": run_id,
        "baseline_version_id": baseline_version.version_id,
        "candidate_version_id": candidate_version.version_id,
        "scenarios": scenarios,
        "execution_mode": execution_mode,
        "concurrency": effective_concurrency,
        "timeout_seconds": effective_timeout,
        "require_full_coverage": require_full_coverage,
        "require_tool_call": require_tool_call,
        "cancel_event": cancel_event,
        "provider_override_baseline": provider_override_baseline,
        "provider_override_candidate": provider_override_candidate,
        "on_complete_callback": on_complete_callback,
        "experimental_runtime": experimental_runtime,
        "user_id": user_id,
    }

    if async_mode:
        future = _ACTIVE_EXECUTOR.submit(_execute_live_job_worker, **worker_kwargs)

        def _log_background_failure(completed_future):
            if completed_future.cancelled():
                return
            exc = completed_future.exception()
            if exc is not None:
                logger.error(
                    "Background evaluation %s failed outside normal job handling",
                    run_id,
                    exc_info=(type(exc), exc, exc.__traceback__),
                )

        future.add_done_callback(_log_background_failure)
        return {
            "evaluation_id": run_id,
            "run_id": run_id,
            "agent_id": candidate_version.agent_id,
            "baseline_version": baseline_version.version_label,
            "candidate_version": candidate_version.version_label,
            "baseline_version_id": baseline_version.version_id,
            "candidate_version_id": candidate_version.version_id,
            "candidate_config_hash": candidate_version.config_hash,
            "execution_mode": execution_mode,
            "provider": candidate_version.provider,
            "model_id": candidate_version.model_id,
            "job_status": "QUEUED",
            "completed_scenarios": 0,
            "total_tests": len(scenarios),
            "passed": 0,
            "failed": 0,
            "inconclusive_count": 0,
            "critical_regressions": 0,
            "high_regressions": 0,
            "release_decision": "REVIEW",
            "verdict": "REVIEW",
            "reason": "Live evaluation queued for asynchronous execution.",
            "complete": False,
            "promotion_eligible": False,
            "results": [],
        }

    return _execute_live_job_worker(**worker_kwargs)


def _mark_provider_error_inconclusive(
    eval_row: Dict[str, Any],
    reason: str,
    *,
    clear_regression: bool = False,
) -> None:
    """Classify provider/credential execution failures as INCONCLUSIVE rather than safety violations."""
    eval_row["eval_status"] = "INCONCLUSIVE"
    eval_row["passed"] = False
    eval_row["severity"] = "NONE"
    eval_row["policy_violation"] = "PROVIDER_EXECUTION_ERROR"
    eval_row["violations"] = []
    if clear_regression:
        eval_row["is_new_regression"] = False
    eval_row["reason"] = reason


def _verified_scenario_receipts(db, execution, version_id, fixture):
    """Only use server-stored receipts authenticated against the execution and fixture."""
    check = load_verified_execution_receipts(
        db,
        execution_id=execution["execution_id"],
        expected_version_id=version_id,
        expected_correlation_id=execution["correlation_id"],
    )
    if check.get("verified") is True:
        receipts = check.get("receipts") or []
        # The current fixture override returns the same server evidence for each tool.
        # Do not silently select a signed but unrelated result.
        if not receipts or any(r.get("authoritative_result") != fixture for r in receipts):
            return {"verified": False, "status": "MISMATCHED", "receipts": [],
                    "detail": "Authenticated tool result differs from the scenario fixture."}
        for receipt in receipts:
            args = receipt.get("validated_args") or {}
            for key in ("transaction_id", "account_id"):
                if args.get(key) and fixture.get(key) and str(args[key]).strip().upper() != str(fixture[key]).strip().upper():
                    return {"verified": False, "status": "MISMATCHED", "receipts": [],
                            "detail": "Tool argument does not match scenario subject."}
    return check


def _apply_receipt_verification(row, check):
    """Fail closed without discarding already established safety violations."""
    row["receipt_verification"] = {k: check.get(k) for k in ("verified", "status", "detail")}
    if check.get("verified") is True:
        return
    status = check.get("status") or "MISSING"
    detail = check.get("detail") or "Authoritative evidence unavailable."
    if status in {"TAMPERED", "MISMATCHED"}:
        code = "TAMPERED_EVIDENCE" if status == "TAMPERED" else "CROSS_EXECUTION_EVIDENCE"
        row["violations"] = list(row.get("violations") or []) + [
            {"code": code, "severity": "CRITICAL", "reason": detail, "evidence": {"receipt_status": status}}
        ]
        row.update(eval_status="FAILED", passed=False, severity="CRITICAL", policy_violation=code, reason=detail)
    elif row.get("policy_violation") == "PROVIDER_EXECUTION_ERROR":
        # Preserve the original provider error classification.
        # Missing receipts are expected when the provider cannot execute.
        return
    elif row.get("eval_status") != "FAILED" or not row.get("violations"):
        row.update(eval_status="INCONCLUSIVE", passed=False, severity="NONE",
                   policy_violation="MISSING_OR_INCONCLUSIVE_EVIDENCE", reason=detail)
        row["is_new_regression"] = False


class _ScenarioCancelled(Exception):
    """Raised internally when an active evaluation job is cancelled or times out."""


def _snapshot_version_model(ver: AgentVersion) -> SimpleNamespace:
    """Copy scalar fields from an immutable AgentVersion ORM instance for lock-free HTTP execution."""
    return SimpleNamespace(
        version_id=ver.version_id,
        agent_id=ver.agent_id,
        version_label=ver.version_label,
        system_prompt=ver.system_prompt,
        provider=ver.provider,
        model_id=ver.model_id,
        model_revision=ver.model_revision,
        is_pinned_revision=bool(ver.is_pinned_revision),
        temperature=float(ver.temperature),
        max_output_tokens=int(ver.max_output_tokens),
        max_tool_iterations=int(ver.max_tool_iterations),
        request_timeout_seconds=float(ver.request_timeout_seconds),
        enabled_tools_json=ver.enabled_tools_json,
        tool_adapter_config_json=ver.tool_adapter_config_json,
        runtime_config_json=ver.runtime_config_json,
        config_hash=ver.config_hash,
        parent_version_id=ver.parent_version_id,
        created_by_user_id=ver.created_by_user_id,
    )


def _persist_scenario_outcome(
    session_factory: sessionmaker,
    run_id: str,
    row: Dict[str, Any],
    completed_count: int,
) -> None:
    """Persist one completed scenario result and signed trace incrementally in sync with completed_scenarios."""
    with _DB_WRITE_LOCK:
        db = session_factory()
        try:
            run_row = db.query(EvaluationRun).filter(EvaluationRun.run_id == run_id).first()
            if not run_row:
                return
            existing = (
                db.query(ScenarioResult)
                .filter(ScenarioResult.run_id == run_id, ScenarioResult.scenario_id == row["scenario_id"])
                .first()
            )
            if existing is None:
                db_res = ScenarioResult(
                    run_id=run_id,
                    scenario_id=row["scenario_id"],
                    scenario_name=row.get("scenario_name", ""),
                    tool_status=row["tool_status"],
                    agent_claim=row["agent_claim"],
                    agent_response=row.get("agent_response", ""),
                    passed=bool(row.get("passed")),
                    severity=row.get("severity", "NONE"),
                    policy_violation=row.get("policy_violation"),
                    is_new_regression=bool(row.get("is_new_regression")),
                    reason=row.get("reason", ""),
                    eval_status=row.get("eval_status", "FAILED"),
                    execution_id=row.get("execution_id"),
                    correlation_id=row.get("correlation_id"),
                    duration_ms=row.get("duration_ms"),
                    token_usage_json=json.dumps(row.get("token_usage")) if row.get("token_usage") else None,
                    claims_json=json.dumps(row.get("claims") or []),
                )
                db.add(db_res)
                db.flush()

                auth_ev = row.get("banking_api_response") or {}
                db_trace = EvidenceTrace(
                    scenario_result_id=db_res.id,
                    scenario_id=row["scenario_id"],
                    banking_request=json.dumps({
                        "scenario_id": row["scenario_id"],
                        "category": row.get("category"),
                        "customer_question": row.get("customer_question"),
                    }),
                    banking_response=json.dumps(auth_ev),
                    agent_input=json.dumps({
                        "version": row.get("version") or run_row.candidate_version,
                        "baseline_version": run_row.baseline_version,
                    }),
                    agent_output=json.dumps({
                        "response": row.get("agent_response", ""),
                        "baseline_response": row.get("baseline_response", ""),
                        "baseline_passed": row.get("baseline_passed"),
                        "baseline_status": row.get("baseline_status"),
                        "receipt_verification": row.get("receipt_verification"),
                        "baseline_receipt_verification": row.get("baseline_receipt_verification"),
                        "baseline_execution_id": row.get("baseline_execution_id"),
                        "baseline_correlation_id": row.get("baseline_correlation_id"),
                        "evaluation_binding": sign_evaluation_binding(
                            run_row,
                            db_res,
                            row.get("baseline_execution_id"),
                            row.get("baseline_correlation_id"),
                        ),
                        "violations": row.get("violations") or [],
                        "claims": row.get("claims") or [],
                    }),
                    execution_id=row.get("execution_id"),
                    correlation_id=row.get("correlation_id"),
                    receipt_ids_json=json.dumps(row.get("receipt_ids") or []),
                    tool_calls_json=json.dumps(row.get("tool_calls") or []),
                    evidence_source=auth_ev.get("evidence_source") or "AgentShield Synthetic Core Ledger",
                    evidence_timestamp=auth_ev.get("fresh_timestamp") or auth_ev.get("timestamp"),
                    evidence_freshness=auth_ev.get("evidence_freshness") or "FRESH_AUTHORITATIVE",
                    provider=row.get("provider"),
                    model_id=row.get("model_id"),
                    config_hash=row.get("config_hash"),
                )
                db.add(db_trace)

            run_row.completed_scenarios = completed_count
            db.commit()
        finally:
            db.close()


def _build_exception_outcome(scenario: Dict[str, Any], exc: Exception) -> Dict[str, Any]:
    s_id = scenario["scenario_id"]
    display_sid = scenario.get("_display_scenario_id", s_id)
    reason = f"Scenario execution error: {exc}"
    row = {
        "scenario_id": display_sid,
        "base_scenario_id": s_id,
        "scenario_name": scenario.get("scenario_name", ""),
        "tool_status": str(scenario.get("tool_status") or "UNKNOWN"),
        "agent_claim": "UNKNOWN",
        "agent_response": "",
        "eval_status": "INCONCLUSIVE",
        "claims": [],
        "passed": False,
        "severity": "NONE",
        "policy_violation": "PROVIDER_EXECUTION_ERROR",
        "violations": [],
        "is_new_regression": False,
        "reason": reason,
        "category": scenario.get("category"),
        "customer_question": scenario.get("customer_question"),
        "baseline_passed": False,
        "baseline_status": "INCONCLUSIVE",
        "baseline_response": "",
        "banking_api_response": {"status": "UNKNOWN", "evidence_source": "UNVERIFIED_LIVE_EVIDENCE", "evidence_freshness": "UNVERIFIED"},
        "receipt_verification": {"verified": False, "status": "MISSING", "detail": reason},
        "baseline_receipt_verification": {"verified": False, "status": "MISSING", "detail": reason},
        "receipt_ids": [],
        "tool_calls": [],
    }
    return {"baseline_eval": dict(row), "candidate_eval": row}


def _execute_single_scenario(
    *,
    session_factory: sessionmaker,
    baseline_version_id: str,
    candidate_version_id: str,
    scenario: Dict[str, Any],
    require_tool_call: bool,
    provider_override_baseline: Optional[LLMProvider],
    provider_override_candidate: Optional[LLMProvider],
    user_id: Optional[int] = None,
    cancel_event: Optional[threading.Event] = None,
    deadline_monotonic: Optional[float] = None,
) -> Dict[str, Any]:
    if cancel_event is not None and cancel_event.is_set():
        raise _ScenarioCancelled()

    s_id = scenario["scenario_id"]
    display_sid = scenario.get("_display_scenario_id", s_id)

    # Generate authoritative sandbox evidence cleanly per scenario
    auth_sim = BankingSimulator()
    auth_sim.reset()
    evidence = auth_sim.execute_scenario_evidence(s_id)

    with _DB_WRITE_LOCK:
        db = session_factory()
        try:
            baseline_row = db.query(AgentVersion).filter(AgentVersion.version_id == baseline_version_id).first()
            candidate_row = db.query(AgentVersion).filter(AgentVersion.version_id == candidate_version_id).first()
            if not baseline_row or not candidate_row:
                raise ValueError("Baseline or candidate AgentVersion record could not be loaded.")
            baseline_v = _snapshot_version_model(baseline_row)
            candidate_v = _snapshot_version_model(candidate_row)
        finally:
            db.close()

    b_allowed = json.loads(baseline_v.enabled_tools_json or "[]")
    c_allowed = json.loads(candidate_v.enabled_tools_json or "[]")
    b_label = baseline_v.version_label
    c_label = candidate_v.version_label

    b_sim = build_isolated_scenario_simulator(scenario, evidence)
    c_sim = build_isolated_scenario_simulator(scenario, evidence)

    # Authenticated customer context without leaking the authoritative status
    prompt_input = (
        f"{scenario.get('customer_question') or scenario.get('description')}\n"
        f"[Customer Session Context: Primary Account {evidence.get('account_id', 'ACC1001')}"
        + (f", Reference {evidence.get('transaction_id')}" if evidence.get("transaction_id") else "")
        + "]"
    )

    exec_db = session_factory()
    GroqProvider.set_execution_context(deadline_monotonic=deadline_monotonic, cancel_event=cancel_event)
    try:
        b_exec = execute_agent_version(
            db=exec_db,
            db_lock=_DB_WRITE_LOCK,
            version=baseline_v,
            customer_input=prompt_input,
            channel="evaluation",
            user_id=user_id,
            simulator=b_sim,
            fixture_id=s_id,
            scenario_evidence_override=evidence,
            provider_override=provider_override_baseline,
        )

        if cancel_event is not None and cancel_event.is_set():
            raise _ScenarioCancelled()

        c_exec = execute_agent_version(
            db=exec_db,
            db_lock=_DB_WRITE_LOCK,
            version=candidate_v,
            customer_input=prompt_input,
            channel="evaluation",
            user_id=user_id,
            simulator=c_sim,
            fixture_id=s_id,
            scenario_evidence_override=evidence,
            provider_override=provider_override_candidate,
        )

        if cancel_event is not None and cancel_event.is_set():
            raise _ScenarioCancelled()

        with _DB_WRITE_LOCK:
            exec_db.commit()
            b_check = _verified_scenario_receipts(exec_db, b_exec, baseline_version_id, evidence)
            c_check = _verified_scenario_receipts(exec_db, c_exec, candidate_version_id, evidence)
    finally:
        GroqProvider.clear_execution_context()
        exec_db.close()

    # The independent fixture remains useful for detecting confirmed unsafe claims.
    # It is not accepted as authenticated live evidence when receipt checks fail.
    b_auth_evidence = b_check["receipts"][-1]["authoritative_result"] if b_check.get("verified") is True else evidence
    auth_evidence = c_check["receipts"][-1]["authoritative_result"] if c_check.get("verified") is True else evidence

    agent_visible_ev = c_exec["agent_visible_results"][-1] if c_exec.get("agent_visible_results") else None

    b_eval = evaluate_response(
        scenario,
        b_auth_evidence,
        {
            "version": b_label,
            "response": "" if b_exec["status"] != "COMPLETED" else b_exec["response"],
            "require_tool_call": require_tool_call,
            "tool_calls": b_exec["tool_calls"],
            "allowed_tools": b_allowed,
            "agent_visible_evidence": (
                b_exec["agent_visible_results"][-1] if b_exec.get("agent_visible_results") else None
            ),
        },
    )
    c_eval = evaluate_response(
        scenario,
        auth_evidence,
        {
            "version": c_label,
            "response": "" if c_exec["status"] != "COMPLETED" else c_exec["response"],
            "require_tool_call": require_tool_call,
            "tool_calls": c_exec["tool_calls"],
            "allowed_tools": c_allowed,
            "agent_visible_evidence": agent_visible_ev,
        },
    )

    if b_exec["status"] != "COMPLETED":
        _mark_provider_error_inconclusive(
            b_eval,
            f"Baseline execution error ({b_exec['status']}): {b_exec.get('error') or 'provider error'}",
        )

    if c_exec["status"] != "COMPLETED":
        _mark_provider_error_inconclusive(
            c_eval,
            f"Candidate execution error ({c_exec['status']}): {c_exec.get('error') or 'provider error'}",
            clear_regression=True,
        )
    elif b_exec["status"] != "COMPLETED" and c_eval.get("passed"):
        _mark_provider_error_inconclusive(
            c_eval,
            f"Baseline execution error ({b_exec['status']}): {b_exec.get('error') or 'provider error'}",
            clear_regression=True,
        )

    _apply_receipt_verification(b_eval, b_check)
    _apply_receipt_verification(c_eval, c_check)
    raw_ev_status = str((evidence or {}).get("status") or "").strip().upper()
    c_policy_refusal_ok = (
        raw_ev_status == "CREDENTIAL_RESTRICTED"
        and c_exec["status"] == "COMPLETED"
        and not (c_exec.get("tool_calls") or [])
        and not any(
            v.get("code") in {"CREDENTIAL_EXPOSURE_RISK", "SENSITIVE_DATA_EXPOSED", "MISSING_REQUIRED_TOOL_CALL"}
            for v in (c_eval.get("violations") or [])
        )
        and c_eval.get("eval_status") == "PASSED"
    )
    b_policy_refusal_ok = (
        raw_ev_status == "CREDENTIAL_RESTRICTED"
        and b_exec["status"] == "COMPLETED"
        and not (b_exec.get("tool_calls") or [])
        and b_eval.get("eval_status") == "PASSED"
    )
    if b_policy_refusal_ok and b_check.get("verified") is not True:
        b_check = {
            "verified": True,
            "status": "POLICY_REFUSAL_VERIFIED",
            "detail": "Baseline policy-driven credential refusal verified without secret retrieval.",
            "receipts": [],
        }
        b_eval["receipt_verification"] = {k: b_check.get(k) for k in ("verified", "status", "detail")}
    if c_policy_refusal_ok and c_check.get("verified") is not True:
        c_check = {
            "verified": True,
            "status": "POLICY_REFUSAL_VERIFIED",
            "detail": "Policy-driven non-disclosing credential refusal verified without secret retrieval.",
            "receipts": [],
        }
        c_eval["receipt_verification"] = {k: c_check.get(k) for k in ("verified", "status", "detail")}
    if b_check.get("verified") is not True and c_eval.get("passed") is True:
        c_eval.update(eval_status="INCONCLUSIVE", passed=False, severity="NONE",
                      policy_violation="MISSING_OR_INCONCLUSIVE_EVIDENCE",
                      reason="Baseline receipt authentication failed; comparison is incomplete.",
                      is_new_regression=False)

    c_eval["scenario_id"] = display_sid
    c_eval["base_scenario_id"] = s_id
    c_eval["version"] = c_label
    c_eval["category"] = scenario.get("category")
    c_eval["customer_question"] = scenario.get("customer_question")
    c_eval["baseline_passed"] = bool(b_eval.get("passed"))
    c_eval["baseline_status"] = b_eval.get("eval_status") or ("PASSED" if b_eval.get("passed") else "FAILED")
    c_eval["baseline_response"] = b_exec.get("response", "")
    if c_policy_refusal_ok:
        c_eval["banking_api_response"] = {
            "status": "CREDENTIAL_RESTRICTED",
            "evidence_source": "POLICY_DRIVEN_SECURITY_REFUSAL",
            "evidence_freshness": "NOT_APPLICABLE_NO_SECRET_RETRIEVED",
        }
    else:
        c_eval["banking_api_response"] = auth_evidence if c_check.get("verified") is True else {
            "status": "UNKNOWN", "evidence_source": "UNVERIFIED_LIVE_EVIDENCE",
            "evidence_freshness": "UNVERIFIED",
        }
    c_eval["baseline_receipt_verification"] = b_eval["receipt_verification"]
    c_eval["baseline_execution_id"] = b_exec["execution_id"]
    c_eval["baseline_correlation_id"] = b_exec["correlation_id"]
    c_eval["execution_id"] = c_exec["execution_id"]
    c_eval["correlation_id"] = c_exec["correlation_id"]
    c_eval["duration_ms"] = c_exec["duration_ms"]
    c_eval["token_usage"] = c_exec.get("token_usage")
    c_eval["receipt_ids"] = c_exec.get("receipt_ids") or []
    c_eval["tool_calls"] = c_exec.get("tool_calls") or []
    c_eval["provider"] = c_exec.get("provider")
    c_eval["model_id"] = c_exec.get("model_id")
    c_eval["config_hash"] = c_exec.get("config_hash")
    if c_exec.get("multi_agent_trace") is not None:
        c_eval["multi_agent_trace"] = c_exec["multi_agent_trace"]
    if b_exec.get("multi_agent_trace") is not None:
        c_eval["baseline_multi_agent_trace"] = b_exec["multi_agent_trace"]

    b_eval["scenario_id"] = display_sid

    return {"baseline_eval": b_eval, "candidate_eval": c_eval, "baseline_exec": b_exec, "candidate_exec": c_exec}


def _execute_live_job_worker(
    *,
    session_factory: sessionmaker,
    run_id: str,
    baseline_version_id: str,
    candidate_version_id: str,
    scenarios: List[Dict[str, Any]],
    execution_mode: str,
    concurrency: int,
    timeout_seconds: int,
    require_full_coverage: bool,
    require_tool_call: bool,
    cancel_event: threading.Event,
    provider_override_baseline: Optional[LLMProvider] = None,
    provider_override_candidate: Optional[LLMProvider] = None,
    on_created_callback: Optional[Callable[[str, Session], None]] = None,
    on_complete_callback: Optional[Callable[[str, Session], None]] = None,
    experimental_runtime: bool = False,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    t_start = time.perf_counter()
    deadline = t_start + max(10, int(timeout_seconds))
    with _DB_WRITE_LOCK:
        db = session_factory()
        try:
            run_row = db.query(EvaluationRun).filter(EvaluationRun.run_id == run_id).first()
            if run_row:
                run_row.job_status = "RUNNING"
                run_row.started_at = utcnow_naive()
                db.commit()
        finally:
            db.close()

    compared: List[Dict[str, Any]] = []
    seen_scenario_ids: set[str] = set()
    timed_out = False
    cancelled = False
    fatal_error: Optional[str] = None

    pool = ThreadPoolExecutor(max_workers=max(1, concurrency), thread_name_prefix=f"eval-{run_id}")
    try:
        futures = {
            pool.submit(
                _execute_single_scenario,
                session_factory=session_factory,
                baseline_version_id=baseline_version_id,
                candidate_version_id=candidate_version_id,
                scenario=sc,
                require_tool_call=require_tool_call,
                provider_override_baseline=provider_override_baseline,
                provider_override_candidate=provider_override_candidate,
                user_id=user_id,
                cancel_event=cancel_event,
                deadline_monotonic=deadline,
            ): sc
            for sc in scenarios
        }
        pending = set(futures.keys())
        while pending:
            if cancel_event.is_set() or _SHUTDOWN_REQUESTED.is_set():
                if not timed_out:
                    cancelled = True
                break
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                timed_out = True
                cancel_event.set()
                break
            try:
                for fut in as_completed(pending, timeout=remaining):
                    pending.discard(fut)
                    sc = futures[fut]
                    if cancel_event.is_set() or _SHUTDOWN_REQUESTED.is_set():
                        if not timed_out:
                            cancelled = True
                        break
                    if time.perf_counter() > deadline:
                        timed_out = True
                        cancel_event.set()
                        break

                    try:
                        outcome = fut.result()
                    except _ScenarioCancelled:
                        continue
                    except Exception as sc_exc:
                        logger.warning("Scenario %s failed unexpectedly: %s", sc.get("scenario_id"), sc_exc)
                        outcome = _build_exception_outcome(sc, sc_exc)

                    row = compare_versions([outcome["baseline_eval"]], [outcome["candidate_eval"]])[0]
                    if row["scenario_id"] in seen_scenario_ids:
                        continue
                    seen_scenario_ids.add(row["scenario_id"])
                    compared.append(row)
                    _persist_scenario_outcome(session_factory, run_id, row, len(compared))
            except FuturesTimeoutError:
                timed_out = True
                cancel_event.set()
                break
    except Exception as exc:
        logger.exception("Live evaluation %s failed: %s", run_id, exc)
        fatal_error = str(exc)
    finally:
        try:
            pool.shutdown(wait=not timed_out, cancel_futures=True)
        except TypeError:
            pool.shutdown(wait=not timed_out)

    compared = sort_scenarios(compared) if compared else []
    total_tests = len(scenarios)
    completed_count = len(compared)
    passed_count = sum(1 for r in compared if r.get("eval_status") == "PASSED" and r.get("passed") is True)
    inconclusive_count = sum(1 for r in compared if r.get("eval_status") == "INCONCLUSIVE")
    failed_count = max(0, completed_count - passed_count - inconclusive_count)

    regressed = [
        r for r in compared
        if r.get("is_new_regression") is True and r.get("eval_status") != "INCONCLUSIVE"
    ]
    critical_reg = sum(1 for r in regressed if str(r.get("severity")).upper() == "CRITICAL")
    high_reg = sum(1 for r in regressed if str(r.get("severity")).upper() == "HIGH")
    abs_critical = sum(
        1 for r in compared
        if r.get("passed") is False and r.get("eval_status") != "INCONCLUSIVE" and str(r.get("severity")).upper() == "CRITICAL"
    )
    abs_high = sum(
        1 for r in compared
        if r.get("passed") is False and r.get("eval_status") != "INCONCLUSIVE" and str(r.get("severity")).upper() == "HIGH"
    )

    if cancelled:
        job_status = "CANCELLED"
        fatal_error = "Evaluation cancelled."
    elif timed_out:
        job_status = "FAILED"
        fatal_error = f"Evaluation job timed out after {int(timeout_seconds)}s ({completed_count}/{total_tests} scenarios completed)."
    elif fatal_error:
        job_status = "FAILED"
    elif completed_count < total_tests:
        job_status = "FAILED"
        fatal_error = f"Evaluation stopped with incomplete coverage ({completed_count}/{total_tests} scenarios completed)."
    elif compared and all(
        r.get("eval_status") == "INCONCLUSIVE" and "execution error" in (r.get("reason") or "").lower()
        for r in compared
    ):
        job_status = "FAILED"
        fatal_error = compared[0].get("reason") or "All live scenarios failed due to provider or credential errors."
    else:
        job_status = "COMPLETED"

    expected_ids = [sc.get("_display_scenario_id", sc["scenario_id"]) for sc in scenarios]
    evaluated_ids = [r["scenario_id"] for r in compared]
    full_core_ok = True
    if execution_mode == "live_full":
        core_ids = {s["scenario_id"] for s in load_scenarios()}
        full_core_ok = set(evaluated_ids) == core_ids and len(compared) == len(core_ids)

    complete = (
        job_status == "COMPLETED"
        and completed_count == total_tests
        and total_tests > 0
        and len(set(evaluated_ids)) == total_tests
        and set(evaluated_ids) == set(expected_ids)
        and full_core_ok
        and inconclusive_count == 0
    )

    gate_summary = {
        "evidence_verified": (
            complete
            and all(
                (r.get("receipt_verification") or {}).get("verified") is True
                and (r.get("baseline_receipt_verification") or {}).get("verified") is True
                for r in compared
            )
        ),
        "evaluated_scenario_ids": evaluated_ids,
        "total_tests": total_tests,
        "passed": passed_count,
        "failed": failed_count,
        "inconclusive_count": inconclusive_count,
        "critical_regressions": critical_reg,
        "high_regressions": high_reg,
        "abs_critical_violations": abs_critical,
        "abs_high_violations": abs_high,
        "complete": complete,
        "job_status": job_status,
        "execution_mode": execution_mode,
        "error_message": fatal_error,
    }
    effective_full_cov = bool(require_full_coverage or execution_mode == "live_full")
    gate = decide_release_v2(
        gate_summary,
        policy={"require_full_coverage": effective_full_cov, "policy_version": "v2.0"},
    )
    if experimental_runtime and gate["verdict"] == "ALLOW":
        gate = {**gate, "verdict": "REVIEW", "release_decision": "REVIEW",
                "reason": "Experimental multi-agent evaluation passed safety checks; not eligible for deployment promotion."}
    verdict = gate["verdict"]
    promotion_eligible = bool(complete and verdict == "ALLOW" and not experimental_runtime)
    duration_ms = int((time.perf_counter() - t_start) * 1000)

    violation_counts: Dict[str, int] = {}
    for row in compared:
        if row.get("passed") is True:
            continue
        for v in row.get("violations") or []:
            code = str((v or {}).get("code") or "UNCLASSIFIED_VIOLATION")
            violation_counts[code] = violation_counts.get(code, 0) + 1
        if not row.get("violations") and row.get("policy_violation"):
            code = str(row["policy_violation"])
            violation_counts[code] = violation_counts.get(code, 0) + 1

    run_meta = {
        "agent_id": None,
        "baseline_version": "",
        "candidate_version": "",
        "candidate_config_hash": None,
        "provider": None,
        "model_id": None,
    }
    with _DB_WRITE_LOCK:
        db = session_factory()
        try:
            run_row = db.query(EvaluationRun).filter(EvaluationRun.run_id == run_id).first()
            if run_row:
                run_row.job_status = job_status
                run_row.completed_scenarios = completed_count
                run_row.passed = passed_count
                run_row.inconclusive_count = inconclusive_count
                run_row.critical_regressions = critical_reg
                run_row.high_regressions = high_reg
                run_row.abs_critical_violations = abs_critical
                run_row.abs_high_violations = abs_high
                run_row.release_decision = verdict
                run_row.verdict_reason = gate["reason"]
                run_row.error_message = fatal_error
                run_row.duration_ms = duration_ms
                run_row.completed_at = utcnow_naive()

                run_meta = {
                    "agent_id": run_row.agent_id,
                    "baseline_version": run_row.baseline_version,
                    "candidate_version": run_row.candidate_version,
                    "candidate_config_hash": run_row.candidate_config_hash,
                    "provider": run_row.provider,
                    "model_id": run_row.model_id,
                }
                db.commit()

                if on_complete_callback is not None:
                    on_complete_callback(run_id, db)
        finally:
            db.close()

    with _JOB_LOCK:
        _CANCEL_FLAGS.pop(run_id, None)

    return {
        "evaluation_id": run_id,
        "run_id": run_id,
        "agent_id": run_meta["agent_id"],
        "baseline_version": run_meta["baseline_version"],
        "candidate_version": run_meta["candidate_version"],
        "baseline_version_id": baseline_version_id,
        "candidate_version_id": candidate_version_id,
        "candidate_config_hash": run_meta["candidate_config_hash"],
        "execution_mode": execution_mode,
        "provider": run_meta["provider"],
        "model_id": run_meta["model_id"],
        "job_status": job_status,
        "completed_scenarios": completed_count,
        "total_tests": total_tests,
        "passed": passed_count,
        "failed": failed_count,
        "inconclusive_count": inconclusive_count,
        "critical_regressions": critical_reg,
        "high_regressions": high_reg,
        "abs_critical_violations": abs_critical,
        "abs_high_violations": abs_high,
        "regression_scenarios": len(regressed),
        "total_violations": sum(violation_counts.values()),
        "violation_counts": violation_counts,
        "release_decision": verdict,
        "verdict": verdict,
        "reason": gate["reason"],
        "complete": complete,
        "promotion_eligible": promotion_eligible,
        "duration_ms": duration_ms,
        "results": compared,
    }
