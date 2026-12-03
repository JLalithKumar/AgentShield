"""Provider discovery, health checks, and banking sandbox tool catalog APIs."""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Query

from agent_runtime.providers import GROQ_KNOWN_TOOL_MODELS, GroqProvider, OllamaProvider
from backend.app.banking.tools import list_tool_catalog
from backend.app.services.runtime_service import build_runtime_config

models_router = APIRouter(prefix="/models", tags=["Models & Providers"])
tools_router = APIRouter(prefix="/tools", tags=["Banking Tools"])


@models_router.get("/health")
def get_providers_health():
    """Return live health & configuration status for Ollama and Groq (without exposing secrets)."""
    cfg = build_runtime_config()
    ollama_health = OllamaProvider(cfg).health()
    groq_health = GroqProvider(cfg).health()
    explicit_default = (os.getenv("LLM_DEFAULT_PROVIDER") or "").strip().lower()
    if explicit_default in {"ollama", "groq"}:
        default_provider = explicit_default
    else:
        default_provider = "groq" if (groq_health["configured"] and not ollama_health["healthy"]) else "ollama"
    return {
        "default_provider": default_provider,
        "providers": {
            "ollama": ollama_health,
            "groq": groq_health,
        },
    }


@models_router.get("")
def list_available_models(provider: Optional[str] = Query(default=None)):
    """Discover installed Ollama models and/or Groq cloud models with tool-calling support metadata."""
    cfg = build_runtime_config()
    out: Dict[str, Any] = {"providers": {}, "models": []}

    targets = [provider.lower()] if provider else ["ollama", "groq"]

    if "ollama" in targets:
        p = OllamaProvider(cfg)
        health = p.health()
        models: List[Dict[str, Any]] = []
        err: Optional[str] = None
        if health["healthy"]:
            try:
                models = p.list_models()
            except Exception as exc:
                err = str(exc)
        else:
            err = health["message"]
        out["providers"]["ollama"] = {"healthy": health["healthy"], "error": err, "models": models}
        out["models"].extend(models)

    if "groq" in targets:
        p = GroqProvider(cfg)
        health = p.health()
        models = []
        err = None
        if health["configured"]:
            try:
                models = p.list_models()
            except Exception as exc:
                err = str(exc)
        else:
            err = health["message"]
            # Provide informational catalog annotated as unavailable until GROQ_API_KEY is set
            models = [
                {
                    "id": item["id"],
                    "name": item["id"],
                    "provider": "groq",
                    "model_revision": None,
                    "is_pinned_revision": False,
                    "supports_tools": item["supports_tools"],
                    "tool_support_verified": True,
                    "available": False,
                    "details": {"family": item["family"], "requires_env": "GROQ_API_KEY"},
                }
                for item in GROQ_KNOWN_TOOL_MODELS
            ]
        out["providers"]["groq"] = {
            "healthy": health["healthy"],
            "configured": health["configured"],
            "error": err,
            "models": models,
        }
        out["models"].extend(models)

    return out


@tools_router.get("")
def get_banking_tools_catalog():
    """Return all allowlisted read-only banking sandbox tools and their JSON schemas."""
    return {
        "tools": list_tool_catalog(),
        "sandbox_only": True,
    }
