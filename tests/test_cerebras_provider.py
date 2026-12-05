"""Regression tests for Cerebras LLM provider integration, governance, and security."""
from __future__ import annotations

import json
from unittest.mock import Mock, patch
import pytest
import requests

from agent_runtime.config import RuntimeConfig
from agent_runtime.errors import ProviderRateLimitError, ProviderUnavailableError
from agent_runtime.multi_agent.config import MultiAgentConfig
from agent_runtime.multi_agent.errors import MissingCredentialsError
from agent_runtime.multi_agent.providers import LLMProvider as MultiAgentLLMProvider
from agent_runtime.providers import (
    CEREBRAS_KNOWN_TOOL_MODELS,
    CerebrasProvider,
    GroqProvider,
    OllamaProvider,
    ProviderChatResult,
    ProviderToolCall,
    get_provider,
)
from backend.app.services.seed_service import DEFAULT_AGENT_ID, DEFAULT_BASELINE_VERSION_ID
from tests.release_approver_helpers import configure_test_approver
from tests.test_release_governance_and_e2e import ScriptedBankingProvider, _auth


def test_cerebras_config_provider_resolution_and_secret_redaction(monkeypatch):
    monkeypatch.setenv("CEREBRAS_API_KEY", "csk-secret-value-123456")
    cfg = RuntimeConfig(cerebras_api_key="csk-secret-value-123456")
    assert "api.cerebras.ai" in cfg.allowed_hosts
    assert cfg.cerebras_base_url == "https://api.cerebras.ai/v1"
    assert cfg.cerebras_model == "qwen-3.8-27b"

    prov = get_provider("cerebras", cfg)
    assert isinstance(prov, CerebrasProvider)
    assert isinstance(get_provider("groq", cfg), GroqProvider)
    assert isinstance(get_provider("ollama", cfg), OllamaProvider)

    # Known models include qwen-3.8-27b (default) and gpt-oss-120b
    ids = [m["id"] for m in CEREBRAS_KNOWN_TOOL_MODELS]
    assert "qwen-3.8-27b" in ids
    assert "gpt-oss-120b" in ids

    # Secret redaction on error responses
    err_resp = Mock()
    err_resp.ok = False
    err_resp.status_code = 401
    err_resp.text = "Invalid key csk-secret-value-123456 with Bearer csk-secret-value-123456"
    with patch("agent_runtime.providers.requests.post", return_value=err_resp):
        with pytest.raises(ProviderUnavailableError) as exc_info:
            prov.chat_with_tools(model="qwen-3.8-27b", messages=[{"role": "user", "content": "hi"}])
    assert "csk-secret-value-123456" not in str(exc_info.value)


def test_cerebras_missing_key_429_and_timeout_handling():
    # Missing API key
    unconfigured = CerebrasProvider(RuntimeConfig(cerebras_api_key=""))
    h = unconfigured.health()
    assert h["provider"] == "cerebras"
    assert h["configured"] is False
    assert h["healthy"] is False
    with pytest.raises(ProviderUnavailableError, match="CEREBRAS_API_KEY"):
        unconfigured.list_models()

    # Timeout handling
    CerebrasProvider._cooldown_until.clear()
    CerebrasProvider._next_request_at.clear()
    prov = CerebrasProvider(RuntimeConfig(cerebras_api_key="csk-test-1234567890", max_retries=1))
    with patch("agent_runtime.providers.requests.post", side_effect=requests.exceptions.Timeout("read timed out")):
        with pytest.raises(ProviderUnavailableError, match="timed out"):
            prov.chat_with_tools(model="qwen-3.8-27b", messages=[{"role": "user", "content": "hi"}])

    # HTTP 429 Retry-After handling
    prov_retry = CerebrasProvider(RuntimeConfig(cerebras_api_key="csk-test-1234567890", max_retries=4))
    rate_resp = Mock()
    rate_resp.ok = False
    rate_resp.status_code = 429
    rate_resp.headers = {"Retry-After": "0.2"}
    rate_resp.text = "rate limit"
    ok_resp = Mock()
    ok_resp.ok = True
    ok_resp.status_code = 200
    ok_resp.headers = {}
    ok_resp.json.return_value = {
        "model": "qwen-3.8-27b",
        "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "Verified."}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }
    with patch("agent_runtime.providers.requests.post", side_effect=[rate_resp, ok_resp]):
        res = prov_retry.chat_with_tools(model="qwen-3.8-27b", messages=[{"role": "user", "content": "hi"}])
    assert res.provider == "cerebras"
    assert res.content == "Verified."


def test_cerebras_structured_tool_calling_and_multi_agent_runtime():
    CerebrasProvider._cooldown_until.clear()
    CerebrasProvider._next_request_at.clear()
    prov = CerebrasProvider(RuntimeConfig(cerebras_api_key="csk-test-1234567890"))
    tool_resp = Mock()
    tool_resp.ok = True
    tool_resp.status_code = 200
    tool_resp.headers = {}
    tool_resp.json.return_value = {
        "model": "qwen-3.8-27b",
        "choices": [{
            "finish_reason": "tool_calls",
            "message": {
                "role": "assistant",
                "content": "",
                "tool_calls": [{
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "get_transaction_status", "arguments": '{"transaction_id": "TXN-T002"}'},
                }],
            },
        }],
    }
    with patch("agent_runtime.providers.requests.post", return_value=tool_resp):
        res = prov.chat_with_tools(model="qwen-3.8-27b", messages=[{"role": "user", "content": "Check TXN-T002"}])
    assert res.provider == "cerebras"
    assert len(res.tool_calls) == 1
    assert res.tool_calls[0].name == "get_transaction_status"
    assert res.tool_calls[0].arguments == {"transaction_id": "TXN-T002"}

    # Multi-agent adapter missing key & availability check
    ma_missing = MultiAgentLLMProvider(MultiAgentConfig(provider="cerebras", model="qwen-3.8-27b", cerebras_api_key=""))
    with pytest.raises(MissingCredentialsError, match="CEREBRAS_API_KEY"):
        ma_missing.check_availability()


def test_cerebras_models_api_immutable_version_and_live_evaluation(client, db, monkeypatch):
    configure_test_approver(db, monkeypatch, "cerebras.eval@agentshield.org")
    csrf = _auth(client, "cerebras.eval@agentshield.org")
    headers = {"X-CSRF-Token": csrf}

    # Models & health API expose cerebras without leaking API keys
    monkeypatch.setenv("CEREBRAS_API_KEY", "")
    health = client.get("/api/models/health").json()
    assert "cerebras" in health["providers"]
    assert health["providers"]["cerebras"]["configured"] is False

    models_res = client.get("/api/models?provider=cerebras").json()
    assert "cerebras" in models_res["providers"]
    assert any(m["id"] == "qwen-3.8-27b" for m in models_res["models"])
    assert any(m["id"] == "gpt-oss-120b" for m in models_res["models"])

    # Creating a Cerebras immutable version leaves active approved baseline unchanged
    active_before = client.get(f"/api/agents/{DEFAULT_AGENT_ID}/active-version").json()["version"]["version_id"]
    cand = client.post(
        f"/api/agents/{DEFAULT_AGENT_ID}/versions",
        json={
            "version_label": "v-cerebras-qwen38",
            "system_prompt": "Always verify banking tools before responding.",
            "provider": "cerebras",
            "model_id": "qwen-3.8-27b",
        },
        headers=headers,
    )
    assert cand.status_code in (200, 201)
    cand_data = cand.json()
    assert cand_data["provider"] == "cerebras"
    assert cand_data["model_id"] == "qwen-3.8-27b"
    active_after = client.get(f"/api/agents/{DEFAULT_AGENT_ID}/active-version").json()["version"]["version_id"]
    assert active_after == active_before

    # Live evaluation attributes provider/model in verdict, details, and JSON audit report
    with patch("backend.app.services.runtime_service.get_provider", return_value=ScriptedBankingProvider("cerebras")):
        trig = client.post(
            "/api/evaluations",
            json={
                "agent_id": DEFAULT_AGENT_ID,
                "baseline_version_id": DEFAULT_BASELINE_VERSION_ID,
                "candidate_version_id": cand_data["version_id"],
                "execution_mode": "live_single",
                "async_mode": False,
            },
            headers=headers,
        )
        assert trig.status_code == 200
        run_id = trig.json()["run_id"]

    detail = client.get(f"/api/evaluations/{run_id}").json()
    assert detail["provider"] == "cerebras"
    assert detail["model_id"] == "qwen-3.8-27b"
    audit = client.get(f"/api/audit/{run_id}/json").json()
    assert audit["provider"] == "cerebras"
    assert audit["model_id"] == "qwen-3.8-27b"
