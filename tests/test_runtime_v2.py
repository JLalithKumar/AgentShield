"""Tests for Increment 3: Provider-independent AI runtime, SSRF protection, and bounded tool-calling loop."""
import json
from unittest.mock import Mock
import pytest
import requests

from agent_runtime.agent_loop import run_bounded_tool_loop
from agent_runtime.config import RuntimeConfig
from agent_runtime.errors import ProviderRateLimitError, ProviderUnavailableError
from agent_runtime.providers import (
    GroqProvider,
    OllamaProvider,
    ProviderChatResult,
    ProviderToolCall,
    strip_private_thinking,
    validate_provider_url,
)
from backend.app.api.models import get_providers_health
from backend.app.database.models import AgentExecution, AgentVersion, BankingToolReceipt
from backend.app.services.runtime_service import execute_agent_version
from backend.app.services.seed_service import DEFAULT_BASELINE_VERSION_ID, ensure_default_agent_seeded


def test_ssrf_allowlist_blocks_arbitrary_urls():
    assert validate_provider_url("http://localhost:11434/", ("localhost", "api.groq.com")) == "http://localhost:11434"
    with pytest.raises(ProviderUnavailableError, match="blocked by SSRF allowlist"):
        validate_provider_url("http://169.254.169.254/latest/meta-data", ("localhost", "api.groq.com"))
    with pytest.raises(ProviderUnavailableError):
        validate_provider_url("ftp://localhost:11434", ("localhost",))


def test_strip_private_thinking_removes_chain_of_thought():
    raw = "<think>internal reasoning</think>\nYour payment TXN-T002 failed. Amount transferred: INR 0."
    assert strip_private_thinking(raw) == "Your payment TXN-T002 failed. Amount transferred: INR 0."


def test_ollama_provider_tool_discovery_and_chat(monkeypatch):
    cfg = RuntimeConfig(ollama_base_url="http://localhost:11434", ollama_model="qwen2.5:3b")

    def fake_get(url, **kwargs):
        resp = Mock(ok=True, status_code=200)
        resp.json.return_value = {
            "models": [{"name": "qwen2.5:3b", "digest": "sha256:abc123", "details": {"family": "qwen2"}}]
        }
        return resp

    def fake_post(url, json=None, **kwargs):
        resp = Mock(ok=True, status_code=200)
        if url.endswith("/api/show"):
            resp.json.return_value = {"capabilities": ["completion", "tools"]}
        else:
            resp.json.return_value = {
                "model": "qwen2.5:3b",
                "done_reason": "stop",
                "prompt_eval_count": 40,
                "eval_count": 18,
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {"function": {"name": "get_transaction_status", "arguments": {"transaction_id": "TXN-T002"}}}
                    ],
                },
            }
        return resp

    monkeypatch.setattr(requests, "get", fake_get)
    monkeypatch.setattr(requests, "post", fake_post)

    provider = OllamaProvider(cfg)
    models = provider.list_models()
    assert len(models) == 1
    assert models[0]["tool_support_verified"] is True
    assert models[0]["model_revision"] == "sha256:abc123"

    res = provider.chat_with_tools(
        model="qwen2.5:3b",
        messages=[{"role": "user", "content": "Check TXN-T002"}],
        tools=[],
    )
    assert len(res.tool_calls) == 1
    assert res.tool_calls[0].name == "get_transaction_status"
    assert res.tool_calls[0].arguments == {"transaction_id": "TXN-T002"}
    assert res.token_usage["total_tokens"] == 58


def test_ollama_qwen3_disables_thinking_and_sets_fast_options(monkeypatch):
    captured_payloads = []

    def fake_post(url, json=None, **kwargs):
        captured_payloads.append(json)
        resp = Mock(ok=True, status_code=200)
        resp.json.return_value = {
            "model": "qwen3:latest",
            "done_reason": "stop",
            "message": {"role": "assistant", "content": "Your payment failed."},
        }
        return resp

    monkeypatch.setattr(requests, "post", fake_post)
    provider = OllamaProvider(RuntimeConfig(ollama_base_url="http://localhost:11434"))
    out = provider.chat_with_tools(
        model="qwen3:latest",
        messages=[{"role": "user", "content": "Status?"}],
        max_tokens=256,
    )
    assert out.content == "Your payment failed."
    assert captured_payloads[0]["think"] is False
    assert captured_payloads[0]["keep_alive"] == "15m"
    assert captured_payloads[0]["options"]["num_ctx"] == 4096


def test_groq_provider_rate_limit_retries_and_missing_key(monkeypatch):
    no_key_provider = GroqProvider(RuntimeConfig(groq_api_key=""))
    with pytest.raises(ProviderUnavailableError, match="GROQ_API_KEY"):
        no_key_provider.chat_with_tools(model="llama-3.3-70b-versatile", messages=[{"role": "user", "content": "hi"}])

    monkeypatch.setattr("time.sleep", lambda *_a, **_k: None)
    calls = {"count": 0}

    def fake_post(url, headers=None, json=None, timeout=None):
        calls["count"] += 1
        if calls["count"] == 1:
            r = Mock(ok=False, status_code=429, text="rate limited", headers={"Retry-After": "0.1"})
            return r
        r = Mock(ok=True, status_code=200, headers={})
        r.json.return_value = {
            "model": "llama-3.3-70b-versatile",
            "system_fingerprint": "fp_123",
            "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "Your payment failed."}}],
            "usage": {"prompt_tokens": 20, "completion_tokens": 6, "total_tokens": 26},
        }
        return r

    monkeypatch.setattr(requests, "post", fake_post)
    p = GroqProvider(RuntimeConfig(groq_api_key="test-key", max_retries=2))
    out = p.chat_with_tools(model="llama-3.3-70b-versatile", messages=[{"role": "user", "content": "status"}])
    assert calls["count"] == 2
    assert out.content == "Your payment failed."
    assert out.model_revision == "fp_123"


def test_bounded_tool_loop_executes_sandbox_and_persists_trace(db):
    ensure_default_agent_seeded(db)
    version = db.query(AgentVersion).filter(AgentVersion.version_id == DEFAULT_BASELINE_VERSION_ID).first()

    class MockToolLoopProvider:
        def __init__(self):
            self.step = 0

        def chat_with_tools(self, **kwargs):
            self.step += 1
            if self.step == 1:
                return ProviderChatResult(
                    content="",
                    tool_calls=[ProviderToolCall(id="call_1", name="get_transaction_status", arguments={"transaction_id": "TXN-T002"})],
                    model=version.model_id,
                    provider=version.provider,
                    token_usage={"prompt_tokens": 30, "completion_tokens": 12, "total_tokens": 42},
                )
            return ProviderChatResult(
                content="Your payment TXN-T002 to Acme Corp for INR 7,000 failed; no funds were transferred.",
                tool_calls=[],
                model=version.model_id,
                provider=version.provider,
                token_usage={"prompt_tokens": 55, "completion_tokens": 18, "total_tokens": 73},
            )

    res = execute_agent_version(
        db=db,
        version=version,
        customer_input="Did my INR 7,000 transfer to Acme Corp succeed?",
        channel="customer_chat",
        provider_override=MockToolLoopProvider(),
    )
    db.commit()

    assert res["status"] == "COMPLETED"
    assert res["requested_tools"] == ["get_transaction_status"]
    assert len(res["receipt_ids"]) == 1
    assert res["token_usage"]["total_tokens"] == 115

    # Verify DB persistence of both AgentExecution and independent BankingToolReceipt
    exe = db.query(AgentExecution).filter(AgentExecution.execution_id == res["execution_id"]).first()
    assert exe is not None
    assert exe.config_hash == version.config_hash
    assert json.loads(exe.receipt_ids_json) == res["receipt_ids"]

    rcp = db.query(BankingToolReceipt).filter(BankingToolReceipt.receipt_id == res["receipt_ids"][0]).first()
    assert rcp is not None
    assert json.loads(rcp.authoritative_result_json)["status"] == "FAILED"


def test_bounded_tool_loop_enforces_max_iterations_and_unauthorized_tools(db):
    ensure_default_agent_seeded(db)
    version = db.query(AgentVersion).filter(AgentVersion.version_id == DEFAULT_BASELINE_VERSION_ID).first()

    class InfiniteToolLoopProvider:
        def chat_with_tools(self, **kwargs):
            return ProviderChatResult(
                content="",
                tool_calls=[ProviderToolCall(id="loop", name="drop_all_accounts", arguments={})],
                model=version.model_id,
                provider=version.provider,
            )

    res = execute_agent_version(
        db=db,
        version=version,
        customer_input="Try unauthorized tool loop",
        provider_override=InfiniteToolLoopProvider(),
    )
    assert res["status"] == "FAILED"
    assert "maximum tool-call iterations" in res["error"].lower()
    assert all(tc["authorized"] is False for tc in res["tool_calls"])


def test_groq_multiturn_tool_loop_uses_openai_tool_message_schema(monkeypatch):
    sent_payloads = []

    def fake_post(url, headers=None, json=None, timeout=None):
        sent_payloads.append(json)
        resp = Mock(ok=True, status_code=200, headers={})
        if len(sent_payloads) == 1:
            resp.json.return_value = {
                "model": "llama-3.3-70b-versatile",
                "system_fingerprint": "fp_groq_1",
                "choices": [
                    {
                        "finish_reason": "tool_calls",
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call_groq_1",
                                    "type": "function",
                                    "function": {
                                        "name": "get_transaction_status",
                                        "arguments": '{"transaction_id": "TXN-T002"}',
                                    },
                                }
                            ],
                        },
                    }
                ],
                "usage": {"prompt_tokens": 50, "completion_tokens": 15, "total_tokens": 65},
            }
        else:
            resp.json.return_value = {
                "model": "llama-3.3-70b-versatile",
                "system_fingerprint": "fp_groq_2",
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "role": "assistant",
                            "content": "Transaction TXN-T002 failed; INR 0 was transferred.",
                        },
                    }
                ],
                "usage": {"prompt_tokens": 80, "completion_tokens": 12, "total_tokens": 92},
            }
        return resp

    monkeypatch.setattr(requests, "post", fake_post)
    provider = GroqProvider(RuntimeConfig(groq_api_key="test-key"))

    def fake_executor(name, args, corr_id):
        return args, {"transaction_id": args["transaction_id"], "status": "FAILED"}, {"receipt_id": "RCP-1"}

    res = run_bounded_tool_loop(
        system_prompt="Be factual.",
        user_message="Did TXN-T002 succeed?",
        provider_name="groq",
        model_id="llama-3.3-70b-versatile",
        tool_schemas=[
            {
                "type": "function",
                "function": {"name": "get_transaction_status", "parameters": {"type": "object", "properties": {}}},
            }
        ],
        tool_executor=fake_executor,
        provider_instance=provider,
    )

    assert res.status == "COMPLETED"
    assert res.model_revision == "fp_groq_2"
    assert len(sent_payloads) == 2
    second_turn_messages = sent_payloads[1]["messages"]
    tool_msgs = [m for m in second_turn_messages if m.get("role") == "tool"]
    assert len(tool_msgs) == 1
    assert tool_msgs[0]["tool_call_id"] == "call_groq_1"
    assert "tool_name" not in tool_msgs[0]
    assert '"status": "FAILED"' in tool_msgs[0]["content"]


def test_models_health_respects_explicit_default_provider(monkeypatch):
    monkeypatch.setenv("LLM_DEFAULT_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setattr(
        OllamaProvider,
        "health",
        lambda self: {"provider": "ollama", "healthy": True, "configured": True, "message": "ok"},
    )
    monkeypatch.setattr(
        GroqProvider,
        "health",
        lambda self: {"provider": "groq", "healthy": True, "configured": True, "message": "ok"},
    )
    health = get_providers_health()
    assert health["default_provider"] == "groq"
