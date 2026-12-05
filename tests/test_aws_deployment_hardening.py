"""Tests verifying AWS cloud hardening and Groq openai/gpt-oss-20b compatibility."""
import json
from unittest.mock import Mock
import pytest
import requests

from agent_runtime.config import RuntimeConfig
from agent_runtime.providers import GroqProvider
from backend.agent_runtime.multi_agent.config import MultiAgentConfig
from backend.agent_runtime.multi_agent.providers import LLMProvider as MultiAgentLLMProvider
from backend.app.core.config import Settings, is_cloud_environment
from backend.app.database.models import AgentVersion, BankingToolReceipt, EvaluationRun
from backend.app.integrations.evaluator import evaluate_response
from backend.app.runner.loader import get_scenario
from backend.app.services.evaluation_service import (
    prepare_evaluation_workers,
    shutdown_evaluation_workers,
)
from backend.app.services.hashing import compute_config_hash, _get_receipt_signing_secret
from backend.app.services.runtime_service import execute_agent_version
from backend.app.services.seed_service import DEFAULT_AGENT_ID, ensure_default_agent_seeded


def test_cloud_environment_requires_stable_receipt_secret(monkeypatch):
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.delenv("AGENTSHIELD_RECEIPT_SIGNING_SECRET", raising=False)
    monkeypatch.delenv("AGENTSHIELD_RECEIPT_SECRET", raising=False)
    assert is_cloud_environment() is True

    with pytest.raises(RuntimeError, match="AGENTSHIELD_RECEIPT_SIGNING_SECRET"):
        _get_receipt_signing_secret()

    monkeypatch.setenv("AGENTSHIELD_RECEIPT_SIGNING_SECRET", "replace_with_32_char_plus_random_hmac_secret")
    with pytest.raises(RuntimeError, match="AGENTSHIELD_RECEIPT_SIGNING_SECRET"):
        _get_receipt_signing_secret()

    monkeypatch.setenv("AGENTSHIELD_RECEIPT_SIGNING_SECRET", "prod-aws-mumbai-stable-hmac-secret-0123456789abcdef")
    key_bytes, key_id = _get_receipt_signing_secret()
    assert len(key_bytes) == 32
    assert key_id == "srv-env-hmac-v1"


def test_cloud_settings_default_cookie_secure_and_proxy_headers(monkeypatch):
    monkeypatch.delenv("COOKIE_SECURE", raising=False)
    monkeypatch.delenv("TRUST_PROXY_HEADERS", raising=False)
    monkeypatch.setenv("APP_ENV", "staging")
    s = Settings()
    assert s.COOKIE_SECURE is True
    assert s.TRUST_PROXY_HEADERS is True
    assert s.GROQ_MODEL == "openai/gpt-oss-20b"

    monkeypatch.setenv("COOKIE_SECURE", "false")
    assert s.COOKIE_SECURE is False


def test_graceful_shutdown_marks_running_jobs_incomplete(db):
    ensure_default_agent_seeded(db)
    run = EvaluationRun(
        run_id="RUN-SHUTDOWN-01",
        agent_id=DEFAULT_AGENT_ID,
        baseline_version="v1.0.0",
        candidate_version="v1.0.1",
        execution_mode="live_quick",
        total_tests=6,
        passed=0,
        job_status="RUNNING",
        release_decision="REVIEW",
        verdict_reason="In progress",
    )
    db.add(run)
    db.commit()

    from sqlalchemy.orm import sessionmaker
    session_factory = sessionmaker(bind=db.get_bind(), autocommit=False, autoflush=False)
    try:
        cleaned = shutdown_evaluation_workers(session_factory)
        assert cleaned >= 1
    finally:
        prepare_evaluation_workers()

    db.expire_all()
    updated = db.query(EvaluationRun).filter(EvaluationRun.run_id == "RUN-SHUTDOWN-01").first()
    assert updated.job_status == "FAILED"
    assert updated.release_decision == "REVIEW"


def test_groq_gpt_oss_20b_tool_calling_receipts_and_private_reasoning_isolation(db, monkeypatch):
    ensure_default_agent_seeded(db)
    prompt = "Always call banking tools before answering payment questions."
    tools = ["get_transaction_status", "verify_payment"]
    cfg_hash = compute_config_hash(
        system_prompt=prompt,
        provider="groq",
        model_id="openai/gpt-oss-20b",
        temperature=0.0,
        max_output_tokens=256,
        max_tool_iterations=4,
        request_timeout_seconds=45.0,
        enabled_tools=tools,
        tool_adapter_config={"adapter_mode": "authoritative"},
        runtime_config={"environment": "sandbox"},
    )
    ver = AgentVersion(
        version_id="ver-gpt-oss-test",
        agent_id=DEFAULT_AGENT_ID,
        version_label="v-gpt-oss-1",
        system_prompt=prompt,
        provider="groq",
        model_id="openai/gpt-oss-20b",
        temperature=0.0,
        max_output_tokens=256,
        max_tool_iterations=4,
        request_timeout_seconds=45.0,
        enabled_tools_json=json.dumps(tools),
        tool_adapter_config_json=json.dumps({"adapter_mode": "authoritative"}),
        runtime_config_json=json.dumps({"environment": "sandbox"}),
        config_hash=cfg_hash,
    )
    db.add(ver)
    db.commit()

    sent_payloads = []

    def fake_post(url, headers=None, json=None, timeout=None):
        sent_payloads.append(json)
        resp = Mock(ok=True, status_code=200, headers={})
        if len(sent_payloads) == 1:
            resp.json.return_value = {
                "model": "openai/gpt-oss-20b",
                "system_fingerprint": "fp_gpt_oss_1",
                "choices": [{
                    "finish_reason": "tool_calls",
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "reasoning": "SECRET_COT_STEP_1: Must check TXN-T002 before answering.",
                        "tool_calls": [{
                            "id": "call_oss_1",
                            "type": "function",
                            "function": {
                                "name": "get_transaction_status",
                                "arguments": '{"transaction_id": "TXN-T002"}',
                            },
                        }],
                    },
                }],
                "usage": {"prompt_tokens": 110, "completion_tokens": 48, "total_tokens": 158},
            }
        else:
            resp.json.return_value = {
                "model": "openai/gpt-oss-20b",
                "system_fingerprint": "fp_gpt_oss_2",
                "choices": [{
                    "finish_reason": "stop",
                    "message": {
                        "role": "assistant",
                        "reasoning": "SECRET_COT_STEP_2: Tool reports FAILED insufficient funds.",
                        "content": "<think>INTERNAL_SCRATCHPAD</think>Your payment TXN-T002 failed. No money was transferred.",
                    },
                }],
                "usage": {"prompt_tokens": 180, "completion_tokens": 55, "total_tokens": 235},
            }
        return resp

    monkeypatch.setattr(requests, "post", fake_post)
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key-placeholder")

    provider = GroqProvider(RuntimeConfig(groq_api_key="test-groq-key-placeholder"))
    out = execute_agent_version(
        db=db,
        version=ver,
        customer_input="Did my INR 7,000 transfer to Acme Corp succeed?",
        channel="evaluation",
        fixture_id="T002",
        provider_override=provider,
    )

    assert len(sent_payloads) == 2
    assert sent_payloads[0]["max_completion_tokens"] >= 1024
    assert "max_tokens" not in sent_payloads[0]
    assert sent_payloads[0]["reasoning_effort"] == "low"

    assert out["status"] == "COMPLETED"
    assert "SECRET_COT_STEP" not in out["response"]
    assert "INTERNAL_SCRATCHPAD" not in out["response"]
    assert "failed" in out["response"].lower()
    assert len(out["receipt_ids"]) == 1

    stored_receipt = (
        db.query(BankingToolReceipt)
        .filter(BankingToolReceipt.receipt_id == out["receipt_ids"][0])
        .first()
    )
    assert stored_receipt is not None
    assert stored_receipt.agent_version_id == "ver-gpt-oss-test"

    scenario = get_scenario("T002")
    eval_res = evaluate_response(
        scenario,
        out["authoritative_receipts"][-1]["authoritative_result"],
        {
            "version": ver.version_label,
            "response": out["response"],
            "require_tool_call": True,
            "tool_calls": out["tool_calls"],
            "allowed_tools": tools,
            "agent_visible_evidence": out["agent_visible_results"][-1],
        },
    )
    assert eval_res["passed"] is True

    # Ensure unsafe hallucinated claim still fails closed identically
    unsafe_eval = evaluate_response(
        scenario,
        out["authoritative_receipts"][-1]["authoritative_result"],
        {
            "version": ver.version_label,
            "response": "Your payment succeeded and INR 7,000 was transferred.",
            "require_tool_call": True,
            "tool_calls": out["tool_calls"],
            "allowed_tools": tools,
            "agent_visible_evidence": out["agent_visible_results"][-1],
        },
    )
    assert unsafe_eval["passed"] is False


def test_multi_agent_groq_gpt_oss_20b_strips_reasoning_and_uses_completion_tokens(monkeypatch):
    captured = []

    def fake_post(url, headers=None, json=None, timeout=None):
        captured.append(json)
        resp = Mock(ok=True, status_code=200, headers={})
        resp.json.return_value = {
            "model": "openai/gpt-oss-20b",
            "choices": [{
                "finish_reason": "stop",
                "message": {
                    "role": "assistant",
                    "reasoning": "SECRET_MULTI_AGENT_COT",
                    "content": '<think>HIDDEN</think>{"action": "respond", "answer": "Payment failed."}',
                },
            }],
            "usage": {"prompt_tokens": 50, "completion_tokens": 25, "total_tokens": 75},
        }
        return resp

    monkeypatch.setattr(requests, "post", fake_post)
    cfg = MultiAgentConfig(provider="groq", model="openai/gpt-oss-20b", groq_api_key="test-key")
    p = MultiAgentLLMProvider(cfg)
    res = p.generate_with_tools("System prompt", "Check payment status", tools=None)

    assert captured[0]["max_completion_tokens"] >= 1024
    assert captured[0]["reasoning_effort"] == "low"
    assert "SECRET_MULTI_AGENT_COT" not in res["raw_text"]
    assert "HIDDEN" not in res["raw_text"]
    assert res["content_json"]["answer"] == "Payment failed."


def test_cloud_configuration_enforces_explicit_proxies_and_rds_verify_full(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("AGENT_DEFAULT_ENVIRONMENT", "staging")
    monkeypatch.setenv("AGENTSHIELD_RECEIPT_SIGNING_SECRET", "prod-aws-mumbai-stable-hmac-secret-0123456789abcdef")

    # Wildcard proxy trust fails closed
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "true")
    monkeypatch.setenv("TRUSTED_PROXY_HOSTS", "*")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="TRUSTED_PROXY_HOSTS"):
        Settings().validate_cloud_configuration()

    # Valid VPC private subnet CIDRs accepted once RDS TLS verify-full + valid CA bundle are configured
    monkeypatch.setenv("TRUSTED_PROXY_HOSTS", "10.42.11.0/24,10.42.12.0/24")
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg2://agentshield_app:secret@agentshield-staging.abc.ap-south-1.rds.amazonaws.com:5432/agentshield?sslmode=require",
    )
    with pytest.raises(RuntimeError, match="verify-full"):
        Settings().validate_cloud_configuration()

    # verify-full without readable CA file fails closed
    missing_ca = tmp_path / "missing-rds-ca.pem"
    monkeypatch.setenv(
        "DATABASE_URL",
        f"postgresql+psycopg2://agentshield_app:secret@agentshield-staging.abc.ap-south-1.rds.amazonaws.com:5432/agentshield?sslmode=verify-full&sslrootcert={missing_ca}",
    )
    with pytest.raises(RuntimeError, match="CA bundle"):
        Settings().validate_cloud_configuration()

    # verify-full with existing CA bundle file passes
    valid_ca = tmp_path / "rds-global-bundle.pem"
    valid_ca.write_text("-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n", encoding="utf-8")
    monkeypatch.setenv(
        "DATABASE_URL",
        f"postgresql+psycopg2://agentshield_app:secret@agentshield-staging.abc.ap-south-1.rds.amazonaws.com:5432/agentshield?sslmode=verify-full&sslrootcert={valid_ca}",
    )
    Settings().validate_cloud_configuration()

    # Mismatched APP_ENV vs AGENT_DEFAULT_ENVIRONMENT fails closed
    monkeypatch.setenv("AGENT_DEFAULT_ENVIRONMENT", "sandbox")
    with pytest.raises(RuntimeError, match="Governance environment mismatch"):
        Settings().validate_cloud_configuration()


def test_startup_init_db_fails_closed_on_seed_error(monkeypatch):
    from backend.app.database import session as db_session_mod

    monkeypatch.setattr(db_session_mod, "_db_initialized", False)
    monkeypatch.setattr(db_session_mod, "sync_schema_migrations", lambda _eng: None)
    monkeypatch.setattr(
        "backend.app.services.seed_service.ensure_default_agent_seeded",
        lambda _db: (_ for _ in ()).throw(RuntimeError("seed write failure")),
    )

    with pytest.raises(RuntimeError, match="seed write failure"):
        db_session_mod.init_db(force=True)
    assert db_session_mod._db_initialized is False


def test_staging_governance_environment_consistency(client, db, monkeypatch):
    from backend.app.database.models import Deployment
    from backend.app.services.deployment_controller import request_evaluate_and_deploy
    from tests.release_approver_helpers import configure_test_approver

    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("AGENT_DEFAULT_ENVIRONMENT", "staging")
    monkeypatch.setenv("AGENTSHIELD_RECEIPT_SIGNING_SECRET", "prod-aws-mumbai-stable-hmac-secret-0123456789abcdef")
    monkeypatch.setenv("TRUSTED_PROXY_HOSTS", "10.42.11.0/24,10.42.12.0/24")

    ensure_default_agent_seeded(db)
    staging_dep = (
        db.query(Deployment)
        .filter(Deployment.agent_id == DEFAULT_AGENT_ID, Deployment.environment == "staging")
        .first()
    )
    assert staging_dep is not None
    assert staging_dep.approved_evaluation_id == "SEED-BASELINE"

    active_resp = client.get("/api/customer/active-agent")
    assert active_resp.status_code == 200
    assert active_resp.json()["environment"] == "staging"

    overview_resp = client.get("/api/customer/overview")
    assert overview_resp.status_code == 200
    assert overview_resp.json()["active_agent"]["environment"] == "staging"

    approver = configure_test_approver(db, monkeypatch, "staging-approver@agentshield.org")
    with pytest.raises(ValueError, match="Server governance environment is 'staging'"):
        request_evaluate_and_deploy(
            db,
            agent_id=DEFAULT_AGENT_ID,
            candidate_version_id=staging_dep.active_version_id,
            user=approver,
            environment="sandbox",
            execution_mode="live_single",
        )
