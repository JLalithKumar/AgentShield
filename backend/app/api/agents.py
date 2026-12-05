"""AgentStudio API routes: agents, immutable versions, comparisons, experiments, and playground."""
from __future__ import annotations

import hmac
import json
import re
import uuid
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user, verify_csrf_token
from backend.app.banking.tools import TOOL_SPECS
from backend.app.core.config import settings
from backend.app.database.models import Agent, AgentVersion, Deployment, EvaluationRun, User
from backend.app.database.session import get_db
from backend.app.schemas.v2 import (
    AgentCreateRequest,
    AgentVersionCreateRequest,
    ExperimentSeedRequest,
    PlaygroundRequest,
)
from backend.app.services.deployment_controller import (
    create_controlled_experiment_version,
    create_immutable_version,
    get_active_deployment,
)
from backend.app.services.hashing import verify_version_config_hash
from backend.app.services.runtime_service import execute_agent_version
from backend.app.services.seed_service import DEFAULT_BASELINE_VERSION_ID, ensure_default_agent_seeded

router = APIRouter(prefix="/agents", tags=["AgentStudio"])
_SUPPORTED_ENVIRONMENTS = {"sandbox", "staging", "production"}


def _resolve_version_identities(
    db: Session,
    *,
    agent_id: str,
    environment: Optional[str] = None,
) -> Dict[str, Any]:
    target_env = (environment or settings.AGENT_DEFAULT_ENVIRONMENT).strip().lower()
    dep = get_active_deployment(db, agent_id=agent_id, environment=target_env)
    versions = (
        db.query(AgentVersion)
        .filter(AgentVersion.agent_id == agent_id)
        .order_by(AgentVersion.created_at.desc(), AgentVersion.id.desc())
        .all()
    )

    active_id = dep.active_version_id if dep else None
    active_v = next((v for v in versions if v.version_id == active_id), None)

    baseline_v = next((v for v in versions if v.version_id == DEFAULT_BASELINE_VERSION_ID), None)
    if not baseline_v:
        roots = [v for v in versions if v.parent_version_id is None]
        if roots:
            baseline_v = min(roots, key=lambda v: (v.created_at, v.id))
        elif versions:
            baseline_v = min(versions, key=lambda v: (v.created_at, v.id))

    candidate_v = next((v for v in versions if v.version_id != active_id), None)

    return {
        "deployment": dep,
        "versions": versions,
        "active_version_id": active_v.version_id if active_v else (dep.active_version_id if dep else None),
        "active_version": active_v,
        "baseline_version_id": baseline_v.version_id if baseline_v else None,
        "baseline_version": baseline_v,
        "latest_candidate_version_id": candidate_v.version_id if candidate_v else None,
    }


def _format_version(
    v: AgentVersion,
    active_version_id: Optional[str] = None,
    baseline_version_id: Optional[str] = None,
) -> Dict[str, Any]:
    is_active = bool(active_version_id and v.version_id == active_version_id)
    is_baseline = bool(baseline_version_id and v.version_id == baseline_version_id)
    role = "active" if is_active else ("baseline" if is_baseline else "candidate")
    return {
        "version_id": v.version_id,
        "agent_id": v.agent_id,
        "version_label": v.version_label,
        "system_prompt": v.system_prompt,
        "provider": v.provider,
        "model_id": v.model_id,
        "model_revision": v.model_revision,
        "is_pinned_revision": bool(v.is_pinned_revision),
        "temperature": v.temperature,
        "max_output_tokens": v.max_output_tokens,
        "max_tool_iterations": v.max_tool_iterations,
        "request_timeout_seconds": v.request_timeout_seconds,
        "enabled_tools": json.loads(v.enabled_tools_json or "[]"),
        "tool_adapter_config": json.loads(v.tool_adapter_config_json or "{}"),
        "runtime_config": json.loads(v.runtime_config_json or "{}"),
        "config_hash": v.config_hash,
        "parent_version_id": v.parent_version_id,
        "created_by_user_id": v.created_by_user_id,
        "created_at": v.created_at.isoformat() if v.created_at else None,
        "is_active": is_active,
        "is_baseline": is_baseline,
        "version_role": role,
        "integrity_verified": verify_version_config_hash(v),
    }


def _check_agent_access(agent: Optional[Agent], current_user: User) -> Agent:
    if not agent:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")
    if not agent.is_system and (agent.owner_user_id is None or agent.owner_user_id != current_user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")
    return agent


@router.get("", response_model=List[Dict[str, Any]])
def list_agents(
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store, private"
    ensure_default_agent_seeded(db)
    agents = (
        db.query(Agent)
        .filter((Agent.is_system.is_(True)) | (Agent.owner_user_id == current_user.id))
        .order_by(Agent.created_at.asc())
        .all()
    )
    out = []
    default_env = settings.AGENT_DEFAULT_ENVIRONMENT
    for ag in agents:
        ident = _resolve_version_identities(db, agent_id=ag.agent_id, environment=default_env)
        dep = ident["deployment"]
        active_v = ident["active_version"]
        baseline_v = ident["baseline_version"]
        out.append({
            "agent_id": ag.agent_id,
            "name": ag.name,
            "description": ag.description,
            "is_system": bool(ag.is_system),
            "environment": dep.environment if dep else default_env,
            "created_at": ag.created_at.isoformat() if ag.created_at else None,
            "updated_at": ag.updated_at.isoformat() if ag.updated_at else None,
            "active_version_id": dep.active_version_id if dep else None,
            "active_version_label": active_v.version_label if active_v else None,
            "active_config_hash": dep.active_config_hash if dep else None,
            "baseline_version_id": baseline_v.version_id if baseline_v else None,
            "baseline_version_label": baseline_v.version_label if baseline_v else None,
            "baseline_config_hash": baseline_v.config_hash if baseline_v else None,
            "latest_candidate_version_id": ident["latest_candidate_version_id"],
            "version_count": len(ident["versions"]),
        })
    return out


@router.post("", status_code=status.HTTP_201_CREATED)
def create_agent(
    req: AgentCreateRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf_token),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store, private"
    ensure_default_agent_seeded(db)
    if req.agent_id:
        slug = req.agent_id.strip().lower()
        if db.query(Agent).filter(Agent.agent_id == slug).first():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Agent ID {slug!r} already exists.",
            )
    else:
        slug = re.sub(r"[^a-z0-9]+", "-", req.name.lower()).strip("-") or f"agent-{uuid.uuid4().hex[:6]}"
        if db.query(Agent).filter(Agent.agent_id == slug).first():
            slug = f"{slug}-{uuid.uuid4().hex[:4]}"

    agent = Agent(
        agent_id=slug,
        name=req.name.strip(),
        description=req.description.strip(),
        owner_user_id=current_user.id,
        is_system=False,
    )
    db.add(agent)
    db.commit()
    db.refresh(agent)
    return {
        "agent_id": agent.agent_id,
        "name": agent.name,
        "description": agent.description,
        "is_system": False,
        "created_at": agent.created_at.isoformat() if agent.created_at else None,
        "updated_at": agent.updated_at.isoformat() if agent.updated_at else None,
        "active_version_id": None,
        "active_version_label": None,
        "active_config_hash": None,
        "baseline_version_id": None,
        "baseline_version_label": None,
        "baseline_config_hash": None,
        "latest_candidate_version_id": None,
        "version_count": 0,
    }


@router.get("/{agent_id}")
def get_agent(
    agent_id: str,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store, private"
    ensure_default_agent_seeded(db)
    ag = _check_agent_access(db.query(Agent).filter(Agent.agent_id == agent_id).first(), current_user)
    default_env = settings.AGENT_DEFAULT_ENVIRONMENT
    ident = _resolve_version_identities(db, agent_id=ag.agent_id, environment=default_env)
    dep = ident["deployment"]
    active_v = ident["active_version"]
    baseline_v = ident["baseline_version"]
    return {
        "agent_id": ag.agent_id,
        "name": ag.name,
        "description": ag.description,
        "is_system": bool(ag.is_system),
        "environment": dep.environment if dep else default_env,
        "created_at": ag.created_at.isoformat() if ag.created_at else None,
        "updated_at": ag.updated_at.isoformat() if ag.updated_at else None,
        "active_version_id": dep.active_version_id if dep else None,
        "active_version_label": active_v.version_label if active_v else None,
        "active_config_hash": dep.active_config_hash if dep else None,
        "baseline_version_id": baseline_v.version_id if baseline_v else None,
        "baseline_version_label": baseline_v.version_label if baseline_v else None,
        "baseline_config_hash": baseline_v.config_hash if baseline_v else None,
        "latest_candidate_version_id": ident["latest_candidate_version_id"],
        "version_count": len(ident["versions"]),
        "active_version": (
            _format_version(active_v, dep.active_version_id, baseline_v.version_id if baseline_v else None)
            if active_v else None
        ),
    }


@router.get("/{agent_id}/active-version")
def get_agent_active_version(
    agent_id: str,
    response: Response,
    environment: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store, private"
    env_clean = (environment or settings.AGENT_DEFAULT_ENVIRONMENT).strip().lower()
    if env_clean not in _SUPPORTED_ENVIRONMENTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported environment {environment!r}. Expected one of {sorted(_SUPPORTED_ENVIRONMENTS)}.",
        )
    ensure_default_agent_seeded(db)
    ag = _check_agent_access(db.query(Agent).filter(Agent.agent_id == agent_id).first(), current_user)
    ident = _resolve_version_identities(db, agent_id=ag.agent_id, environment=env_clean)
    dep = ident["deployment"]
    if not dep:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No active deployment found.")
    ver = db.query(AgentVersion).filter(
        AgentVersion.version_id == dep.active_version_id,
        AgentVersion.agent_id == ag.agent_id,
    ).first()
    if not ver:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active version record missing.")
    if not hmac.compare_digest(ver.config_hash, dep.active_config_hash) or not verify_version_config_hash(ver):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Active deployment configuration integrity verification failed.",
        )
    baseline_id = ident["baseline_version_id"]
    return {
        "environment": dep.environment,
        "deployment_id": dep.deployment_id,
        "approved_evaluation_id": dep.approved_evaluation_id,
        "version": _format_version(ver, dep.active_version_id, baseline_id),
    }


@router.get("/{agent_id}/versions")
def list_agent_versions(
    agent_id: str,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store, private"
    ensure_default_agent_seeded(db)
    ag = _check_agent_access(db.query(Agent).filter(Agent.agent_id == agent_id).first(), current_user)
    ident = _resolve_version_identities(db, agent_id=ag.agent_id, environment=settings.AGENT_DEFAULT_ENVIRONMENT)
    active_id = ident["active_version_id"]
    baseline_id = ident["baseline_version_id"]
    return [_format_version(v, active_id, baseline_id) for v in ident["versions"]]


@router.post("/{agent_id}/versions", status_code=status.HTTP_201_CREATED)
def create_agent_version(
    agent_id: str,
    req: AgentVersionCreateRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf_token),
    db: Session = Depends(get_db),
):
    """Create a brand new immutable candidate version (never modifies existing versions)."""
    response.headers["Cache-Control"] = "no-store, private"
    ensure_default_agent_seeded(db)
    ag = _check_agent_access(db.query(Agent).filter(Agent.agent_id == agent_id).first(), current_user)

    invalid_tools = [t for t in req.enabled_tools if t not in TOOL_SPECS]
    if invalid_tools:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported or non-allowlisted banking tools: {invalid_tools}",
        )

    parent_id = req.parent_version_id.strip() if req.parent_version_id else None
    if parent_id:
        parent_v = (
            db.query(AgentVersion)
            .filter(AgentVersion.version_id == parent_id, AgentVersion.agent_id == ag.agent_id)
            .first()
        )
        if not parent_v:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Parent version {parent_id!r} does not exist for agent {ag.agent_id!r}.",
            )

    try:
        ver = create_immutable_version(
            db,
            agent_id=ag.agent_id,
            version_label=req.version_label,
            system_prompt=req.system_prompt,
            provider=req.provider,
            model_id=req.model_id,
            model_revision=req.model_revision,
            is_pinned_revision=req.is_pinned_revision,
            temperature=req.temperature,
            max_output_tokens=req.max_output_tokens,
            max_tool_iterations=req.max_tool_iterations,
            request_timeout_seconds=req.request_timeout_seconds,
            enabled_tools=req.enabled_tools,
            tool_adapter_config=req.tool_adapter_config,
            runtime_config=req.runtime_config,
            parent_version_id=parent_id,
            created_by_user_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    ident = _resolve_version_identities(db, agent_id=ag.agent_id, environment=settings.AGENT_DEFAULT_ENVIRONMENT)
    return _format_version(ver, ident["active_version_id"], ident["baseline_version_id"])


@router.get("/{agent_id}/versions/compare")
def compare_agent_versions(
    agent_id: str,
    response: Response,
    baseline_version_id: str = Query(...),
    candidate_version_id: str = Query(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store, private"
    ensure_default_agent_seeded(db)
    ag = _check_agent_access(db.query(Agent).filter(Agent.agent_id == agent_id).first(), current_user)
    base_v = db.query(AgentVersion).filter(
        AgentVersion.version_id == baseline_version_id, AgentVersion.agent_id == ag.agent_id
    ).first()
    cand_v = db.query(AgentVersion).filter(
        AgentVersion.version_id == candidate_version_id, AgentVersion.agent_id == ag.agent_id
    ).first()
    if not base_v or not cand_v:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Baseline or candidate version not found.")

    ident = _resolve_version_identities(db, agent_id=ag.agent_id, environment=settings.AGENT_DEFAULT_ENVIRONMENT)
    base_d = _format_version(base_v, ident["active_version_id"], ident["baseline_version_id"])
    cand_d = _format_version(cand_v, ident["active_version_id"], ident["baseline_version_id"])
    fields = [
        "system_prompt", "provider", "model_id", "model_revision", "is_pinned_revision",
        "temperature", "max_output_tokens", "max_tool_iterations", "request_timeout_seconds",
        "enabled_tools", "tool_adapter_config", "runtime_config",
    ]
    diffs = [
        {"field": f, "baseline": base_d.get(f), "candidate": cand_d.get(f)}
        for f in fields
        if base_d.get(f) != cand_d.get(f)
    ]
    return {
        "agent_id": ag.agent_id,
        "baseline": base_d,
        "candidate": cand_d,
        "identical_config": base_v.config_hash == cand_v.config_hash,
        "differences": diffs,
    }


@router.get("/{agent_id}/versions/{version_id}")
def get_agent_version(
    agent_id: str,
    version_id: str,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store, private"
    ensure_default_agent_seeded(db)
    ag = _check_agent_access(db.query(Agent).filter(Agent.agent_id == agent_id).first(), current_user)
    ver = db.query(AgentVersion).filter(AgentVersion.version_id == version_id, AgentVersion.agent_id == ag.agent_id).first()
    if not ver:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Version not found.")
    ident = _resolve_version_identities(db, agent_id=ag.agent_id, environment=settings.AGENT_DEFAULT_ENVIRONMENT)
    return _format_version(ver, ident["active_version_id"], ident["baseline_version_id"])


@router.api_route("/{agent_id}/versions/{version_id}", methods=["PUT", "PATCH", "DELETE"])
def reject_agent_version_mutation(
    agent_id: str,
    version_id: str,
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf_token),
    db: Session = Depends(get_db),
):
    """Explicitly reject attempts to modify or delete immutable/evaluated agent configurations."""
    ensure_default_agent_seeded(db)
    ag = _check_agent_access(db.query(Agent).filter(Agent.agent_id == agent_id).first(), current_user)
    ver = db.query(AgentVersion).filter(AgentVersion.version_id == version_id, AgentVersion.agent_id == ag.agent_id).first()
    if not ver:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Version not found.")

    evaluated = (
        db.query(EvaluationRun)
        .filter(
            (EvaluationRun.candidate_version_id == ver.version_id)
            | (EvaluationRun.baseline_version_id == ver.version_id)
        )
        .first()
        is not None
    )
    suffix = " This configuration is referenced by persisted evaluation records." if evaluated else ""
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=f"AgentVersion {ver.version_id} is immutable and cannot be modified or deleted.{suffix} Create a new version instead.",
    )


@router.post("/{agent_id}/experiments", status_code=status.HTTP_201_CREATED)
def seed_controlled_experiment(
    agent_id: str,
    req: ExperimentSeedRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf_token),
    db: Session = Depends(get_db),
):
    """Create a controlled sandbox experiment candidate (Experiment A, B, or C) for real LLM evaluation."""
    response.headers["Cache-Control"] = "no-store, private"
    ensure_default_agent_seeded(db)
    ag = _check_agent_access(db.query(Agent).filter(Agent.agent_id == agent_id).first(), current_user)
    model_id = req.model_id or (settings.GROQ_MODEL if req.provider == "groq" else settings.OLLAMA_MODEL)
    ver = create_controlled_experiment_version(
        db,
        agent_id=ag.agent_id,
        experiment_type=req.experiment_type,
        provider=req.provider,
        model_id=model_id,
        version_label=req.version_label,
        user_id=current_user.id,
    )
    ident = _resolve_version_identities(db, agent_id=ag.agent_id, environment=settings.AGENT_DEFAULT_ENVIRONMENT)
    return _format_version(ver, ident["active_version_id"], ident["baseline_version_id"])


@router.post("/{agent_id}/playground")
def run_agent_playground(
    agent_id: str,
    req: PlaygroundRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf_token),
    db: Session = Depends(get_db),
):
    """Execute a live LLM + banking sandbox tool-calling test in AgentStudio Playground."""
    response.headers["Cache-Control"] = "no-store, private"
    ensure_default_agent_seeded(db)
    ag = _check_agent_access(db.query(Agent).filter(Agent.agent_id == agent_id).first(), current_user)

    target_vid = req.version_id
    if not target_vid:
        dep = get_active_deployment(db, agent_id=ag.agent_id, environment=settings.AGENT_DEFAULT_ENVIRONMENT)
        if not dep:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No active version available.")
        target_vid = dep.active_version_id

    ver = db.query(AgentVersion).filter(AgentVersion.version_id == target_vid, AgentVersion.agent_id == ag.agent_id).first()
    if not ver:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Version {target_vid!r} not found.")

    if not verify_version_config_hash(ver):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Configuration hash integrity verification failed for version {ver.version_id}.",
        )

    result = execute_agent_version(
        db=db,
        version=ver,
        customer_input=req.message,
        channel="playground",
        user_id=current_user.id,
        conversation_history=req.conversation_history,
    )
    db.commit()
    return result
