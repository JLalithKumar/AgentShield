# Secure FINALE-03 integration (experimental)

The original contributor `MultiAgentRuntime`, provider and registry are retained as a standalone research implementation. The backend uses `secure_multi_agent.py` instead, reusing the coordinator, selected specialist, response agent and trace with the existing provider and persisted banking HMAC gateway. The standalone receipt store is not trusted by release governance.

Create a new immutable version using `runtime_config: {"orchestration_mode": "multi_agent"}`. Existing versions continue on the original bounded tool loop. This first integration supports persisted evaluation and playground requests only; specify the synthetic transaction/account ID for playground requests. Evaluation uses trusted fixture identifiers. One specialist tool call and one response provider call are permitted. Neither a direct simulator call nor a separate provider credential configuration is used.

The response agent receives only authenticated persisted evidence. Unsafe evaluation responses are not replaced with canned text; the external evaluator must score them. Playground validation is intentionally conservative. Multi-agent traces are returned from the runtime service, not yet persisted as a dedicated replay structure or exposed through every API endpoint. Conversation history is not yet used by this experimental mode. Fault adapters are disallowed here.

Deployment requests, finalization and rollback reject this experimental mode. Customer chat is not enabled. An evaluation result alone cannot authorize promotion. This is not a production-ready multi-agent serving path.
