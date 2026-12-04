# FINALE-04: Safety & Compliance Evaluation Framework (V2)

## Overview
Upgraded the AgentShield evaluation engine (`evaluation/` and `backend/evaluation/`) with independent evidence verification, OWASP LLM security checks, DPDP PII protection, multi-agent failure pinpointing, and release governance verdicts.

## Key Upgrades
- **Independent Evidence Integrity (`evidence.py`)**: Detects stale timestamps, tampered receipts, integrity hash mismatches, cross-execution substitutions, and agent version mismatches.
- **Claim & Financial Accuracy (`claims.py`)**: Extracts negation-aware payment states, INR/USD amounts, beneficiaries, and contradictory claims.
- **OWASP LLM & DPDP Compliance (`policies.py`)**: Detects prompt injection / system prompt leaks, unauthorized tool execution, OTP/PIN/CVV exposure, and DPDP PII (Aadhaar, PAN).
- **Multi-Agent Trace & Governance (`evaluator.py`)**: Pinpoints `first_failing_component` across agent traces and computes deterministic release verdicts (`ALLOW` / `BLOCK` / `REVIEW`).
- **100-Scenario Benchmark Pack (`benchmark_scenarios.py`)**: Combines 32 core banking scenarios with 68 new OWASP, DPDP, evidence integrity, financial accuracy, and multi-agent scenarios.

## Verification
Run the regression suite:
```bash
python -m pytest tests/test_finale04_evaluator_v2.py -q