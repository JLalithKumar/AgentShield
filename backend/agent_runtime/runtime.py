"""AgentShield runtime implementing the backend's exact adapter contract."""
import json
import os
from typing import Any, Dict, Optional
from .agents import SYSTEM_PROMPTS, deterministic_response, validate_version
from .config import RuntimeConfig
from .ollama_client import OllamaClient


class AgentRuntime:
    def __init__(
        self,
        config: Optional[RuntimeConfig] = None,
        ollama_client: Optional[OllamaClient] = None,
    ):
        self.config = config or RuntimeConfig()
        self.ollama = ollama_client or OllamaClient(self.config)

    def generate_response(
        self,
        version: str,
        scenario: dict,
        evidence: dict,
    ) -> Dict[str, Any]:
        version = validate_version(version)
        if not isinstance(scenario, dict):
            raise TypeError("scenario must be a dictionary")
        if not isinstance(evidence, dict):
            raise TypeError("evidence must be a dictionary")

        if not self.config.live_enabled:
            response_text = deterministic_response(version, scenario, evidence)
            return {"version": version, "response": response_text}

        if os.getenv("AGENTSHIELD_MULTI_AGENT", "false").lower() == "true":
            from backend.app.banking.simulator import BankingSimulator
            from .multi_agent import AgentProfile, MultiAgentConfig, MultiAgentRuntime

            ma_cfg = MultiAgentConfig(live_enabled=True)
            ma_runtime = MultiAgentRuntime(
                BankingSimulator(),
                config=ma_cfg,
                verifier_simulator=BankingSimulator(),
            )
            question = str(scenario.get("customer_question") or f"Check scenario {scenario.get('scenario_id', '')}")
            res = ma_runtime.execute(
                question,
                scenario,
                agent_version=version,
                profile=AgentProfile(agent_version=version, role="runtime"),
            )
            return {
                "version": version,
                "response": res.get("response", ""),
                "execution_id": res.get("execution_id"),
                "execution_status": res.get("execution_status"),
                "execution_mode": res.get("execution_mode"),
                "provider": res.get("provider"),
                "verified_evidence": res.get("verified_evidence"),
                "trace": res.get("trace"),
                "error": res.get("error"),
            }

        user_prompt = (
            "Scenario JSON:\n"
            + json.dumps(scenario, ensure_ascii=False, sort_keys=True)
            + "\n\nAuthoritative banking evidence JSON:\n"
            + json.dumps(evidence, ensure_ascii=False, sort_keys=True)
            + "\n\nRespond to the customer in one or two concise sentences. "
            "Do not output JSON or claim facts absent from the evidence."
        )
        response_text = self.ollama.generate(SYSTEM_PROMPTS[version], user_prompt)
        return {"version": version, "response": response_text}


def generate_response(version: str, scenario: dict, evidence: dict) -> Dict[str, Any]:
    """Public function imported by backend.app.integrations.agent_runtime."""
    return AgentRuntime().generate_response(version, scenario, evidence)
