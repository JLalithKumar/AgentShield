"""Provider discovery, health checks, and banking sandbox tool catalog APIs."""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Query, Response, status

from agent_runtime.providers import (
    CEREBRAS_KNOWN_TOOL_MODELS,
    GROQ_KNOWN_TOOL_MODELS,
    CerebrasProvider,
    GroqProvider,
    OllamaProvider,
)
from backend.app.banking.tools import list_tool_catalog
from backend.app.services.runtime_service import build_runtime_config

models_router = APIRouter(prefix="/models", tags=["Models & Providers"])
tools_router = APIRouter(prefix="/tools", tags=["Banking Tools"])

_SUPPORTED_PROVIDERS = {"ollama", "groq", "cerebras"}


@models_router.get("/health")
def get_providers_health(response: Response = None):
    """Return live health & configuration status for Ollama, Groq, and Cerebras (without exposing secrets)."""
    if response is not None:
        response.headers["Cache-Control"] = "no-store"
    cfg = build_runtime_config()
    ollama_health = OllamaProvider(cfg).health()
    groq_health = GroqProvider(cfg).health()
    cerebras_health = CerebrasProvider(cfg).health()
    explicit_default = (os.getenv("LLM_DEFAULT_PROVIDER") or "").strip().lower()
    if explicit_default in _SUPPORTED_PROVIDERS:
        default_provider = explicit_default
    elif groq_health["configured"] and not ollama_health["healthy"]:
        default_provider = "groq"
    elif cerebras_health["configured"] and not ollama_health["healthy"]:
        default_provider = "cerebras"
    else:
        default_provider = "ollama"
    return {
        "default_provider": default_provider,
        "providers": {
            "ollama": ollama_health,
            "groq": groq_health,
            "cerebras": cerebras_health,
        },
    }


@models_router.get("")
def list_available_models(
    response: Response,
    provider: Optional[str] = Query(default=None),
):
    """Discover installed Ollama models and/or Groq cloud models with tool-calling support metadata."""
    response.headers["Cache-Control"] = "no-store"
    cfg = build_runtime_config()
    out: Dict[str, Any] = {"providers": {}, "models": []}

    if provider is not None:
        normalized_provider = provider.strip().lower()
        if normalized_provider not in _SUPPORTED_PROVIDERS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported provider {provider!r}. Supported providers: {sorted(_SUPPORTED_PROVIDERS)}.",
            )
        targets = [normalized_provider]
    else:
        targets = ["ollama", "groq", "cerebras"]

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

    if "cerebras" in targets:
        p = CerebrasProvider(cfg)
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
            models = [
                {
                    "id": item["id"],
                    "name": item["id"],
                    "provider": "cerebras",
                    "model_revision": None,
                    "is_pinned_revision": False,
                    "supports_tools": item["supports_tools"],
                    "tool_support_verified": True,
                    "available": False,
                    "details": {"family": item["family"], "requires_env": "CEREBRAS_API_KEY"},
                }
                for item in CEREBRAS_KNOWN_TOOL_MODELS
            ]
        out["providers"]["cerebras"] = {
            "healthy": health["healthy"],
            "configured": health["configured"],
            "error": err,
            "models": models,
        }
        out["models"].extend(models)

    return out


@tools_router.get("")
def get_banking_tools_catalog(response: Response):
    """Return all allowlisted read-only banking sandbox tools and their JSON schemas."""
    response.headers["Cache-Control"] = "no-store"
    return {
        "tools": list_tool_catalog(),
        "sandbox_only": True,
    }
