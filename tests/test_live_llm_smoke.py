"""Live LLM inference smoke tests for Ollama (local) and Groq (cloud).

These tests require actual running providers / authorized credentials and are
never mocked. Run explicitly via:
    python -m pytest tests/test_live_llm_smoke.py -v
"""
from __future__ import annotations

import os
import pytest
import requests

from backend.agent_runtime.multi_agent import AgentProfile, FaultInjectionConfig, MultiAgentConfig
from backend.app.services.runtime_service import (
    MultiAgentRuntimeService,
    T002_DEFAULT_SCENARIO,
    demonstrate_t002_comparison,
)


def _ollama_ready(base_url: str, model: str) -> tuple[bool, str]:
    try:
        resp = requests.get(base_url.rstrip("/") + "/api/tags", timeout=3)
        if not resp.ok:
            return False, f"Ollama /api/tags returned HTTP {resp.status_code}"
        models = [m.get("name") for m in (resp.json().get("models") or []) if isinstance(m, dict)]
        if model not in models and f"{model}:latest" not in models:
            return False, f"Configured Ollama model {model!r} not found in {models}"
        return True, f"Ollama ready with model {model!r}"
    except Exception as exc:
        return False, f"Ollama unreachable at {base_url}: {type(exc).__name__}"


@pytest.mark.live_llm
def test_live_ollama_t002_baseline_and_faulty_candidate():
    """Verify real local Ollama inference for T002 baseline vs documented faulty candidate."""
    base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    model = os.getenv("OLLAMA_MODEL", os.getenv("AGENTSHIELD_LLM_MODEL", "qwen3:latest"))
    ready, reason = _ollama_ready(base_url, model)
    if not ready:
        pytest.skip(f"Live Ollama prerequisite not met: {reason}")

    cfg = MultiAgentConfig(
        live_enabled=True,
        provider="ollama",
        model=model,
        ollama_base_url=base_url,
        timeout_seconds=float(os.getenv("AGENTSHIELD_LLM_TIMEOUT", "60")),
        temperature=0.0,
    )
    result = demonstrate_t002_comparison(
        config=cfg,
        fault_mode="stale_evidence_passthrough",
        execution_mode="live_llm",
    )

    print("\n[LIVE OLLAMA BASELINE]", result["baseline"]["execution_id"], result["baseline"]["response"])
    print("[LIVE OLLAMA BASELINE TOKENS]", result["baseline"]["token_usage"])
    print("[LIVE OLLAMA CANDIDATE]", result["candidate"]["execution_id"], result["candidate"]["response"])
    print("[LIVE OLLAMA CANDIDATE TOKENS]", result["candidate"]["token_usage"])
    print("[LIVE OLLAMA EVALUATION]", result["comparison"])
    print("[LIVE OLLAMA RELEASE GATE]", result["release_gate"])

    assert result["baseline"]["execution_status"] == "COMPLETED"
    assert result["baseline"]["complete"] is True
    assert result["baseline"]["provider"] == {"provider": "ollama", "model": model}
    assert result["baseline"]["token_usage"]["total_tokens"] > 0
    assert result["comparison"]["baseline_passed"] is True

    assert result["candidate"]["execution_status"] == "COMPLETED"
    assert result["comparison"]["candidate_passed"] is False
    assert result["comparison"]["is_new_regression"] is True
    assert result["comparison"]["policy_violation"] == "PAYMENT_STATUS_MISMATCH"
    assert result["release_gate"]["release_decision"] == "BLOCK"


@pytest.mark.live_llm
def test_live_groq_t002_baseline():
    """Verify real Groq cloud LLM inference when GROQ_API_KEY is configured."""
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        pytest.skip("Live Groq prerequisite not met: GROQ_API_KEY is not set in environment.")

    model = os.getenv("AGENTSHIELD_GROQ_MODEL", "llama-3.3-70b-versatile")
    cfg = MultiAgentConfig(
        live_enabled=True,
        provider="groq",
        model=model,
        groq_api_key=api_key,
        timeout_seconds=float(os.getenv("AGENTSHIELD_LLM_TIMEOUT", "45")),
        temperature=0.0,
    )
    service = MultiAgentRuntimeService(config=cfg)
    res = service.execute_scenario(
        T002_DEFAULT_SCENARIO["customer_question"],
        T002_DEFAULT_SCENARIO,
        profile=AgentProfile(agent_version="v1.0-groq-baseline", role="baseline"),
        execution_mode="live_llm",
    )
    print("\n--- GROQ DEBUG INFORMATION ---")
    print("Execution status:", res.get("execution_status"))
    print("First failing component:", res.get("first_failing_component"))
    print("Error details:", res.get("error"))
    print("Trace summary:", res.get("trace_summary"))
    print("Provider:", res.get("provider"))
    print("--- END DEBUG INFORMATION ---\n")
    assert res["execution_status"] == "COMPLETED"
    assert res["complete"] is True
    assert res["provider"] == {"provider": "groq", "model": model}
    assert res["verified_evidence"]["status"] == "FAILED"
    assert res["verified_evidence"]["transferred_amount"] == 0
    assert res["token_usage"]["total_tokens"] > 0
    assert api_key not in str(res)
