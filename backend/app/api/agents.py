"""AgentStudio API routes: agents, immutable versions, comparisons, experiments, and playground."""
from __future__ import annotations

import json
import re
import uuid
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user, verify_csrf_token
from backend.app.database.models import Agent, AgentVersion, Deployment, User
from backend.app.database.session import get_db
from backend.app.schemas.v2 import (
    AgentCreateRequest,
    AgentResponse,
    AgentVersionCreateRequest,
    AgentVersionResponse,
    ExperimentSeedRequest,
    PlaygroundRequest,
)
from backend.app.services.deployment_controller import (
    create_controlled_experiment_version,
    create_immutable_version,
    get_active_deployment,
)
from backend.app.services.runtime_service import execute_agent_version
from backend.app.services.seed_service import ensure_default_agent_seeded
from backend.app.core.config import settings

router = APIRouter(prefix="/agents", tags=["AgentStudio"])


def _format_version(v: AgentVersion, active_version_id: Optional[str] = None) -> Dict[str, Any]:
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
        "is_active": bool(active_version_id and v.version_id == active_version_id),
    }


def _check_agent_access(agent: Optional[Agent], current_user: User) -> Agent:
    if not agent:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")
    if not agent.is_system and agent.owner_user_id not in (None, current_user.id):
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
    for ag in agents:
        dep = get_active_deployment(db, agent_id=ag.agent_id, environment="sandbox")
        active_v = (
            db.query(AgentVersion).filter(AgentVersion.version_id == dep.active_version_id).first()
            if dep else None
        )
        out.append({
            "agent_id": ag.agent_id,
            "name": ag.name,
            "description": ag.description,
            "is_system": bool(ag.is_system),
            "created_at": ag.created_at.isoformat() if ag.created_at else None,
            "updated_at": ag.updated_at.isoformat() if ag.updated_at else None,
            "active_version_id": dep.active_version_id if dep else None,
            "active_version_label": active_v.version_label if active_v else None,
            "active_config_hash": dep.active_config_hash if dep else None,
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
    slug = req.agent_id or re.sub(r"[^a-z0-9]+", "-", req.name.lower()).strip("-") or f"agent-{uuid.uuid4().hex[:6]}"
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
    dep = get_active_deployment(db, agent_id=ag.agent_id, environment="sandbox")
    active_v = (
        db.query(AgentVersion).filter(AgentVersion.version_id == dep.active_version_id).first()
        if dep else None
    )
    return {
        "agent_id": ag.agent_id,
        "name": ag.name,
        "description": ag.description,
        "is_system": bool(ag.is_system),
        "created_at": ag.created_at.isoformat() if ag.created_at else None,
        "updated_at": ag.updated_at.isoformat() if ag.updated_at else None,
        "active_version_id": dep.active_version_id if dep else None,
        "active_version_label": active_v.version_label if active_v else None,
        "active_config_hash": dep.active_config_hash if dep else None,
        "active_version": _format_version(active_v, dep.active_version_id) if active_v else None,
    }


@router.get("/{agent_id}/active-version")
def get_agent_active_version(
    agent_id: str,
    environment: str = Query(default="sandbox"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_default_agent_seeded(db)
    ag = _check_agent_access(db.query(Agent).filter(Agent.agent_id == agent_id).first(), current_user)
    dep = get_active_deployment(db, agent_id=ag.agent_id, environment=environment)
    if not dep:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No active deployment found.")
    ver = db.query(AgentVersion).filter(AgentVersion.version_id == dep.active_version_id).first()
    if not ver:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active version record missing.")
    return {
        "environment": dep.environment,
        "deployment_id": dep.deployment_id,
        "approved_evaluation_id": dep.approved_evaluation_id,
        "version": _format_version(ver, dep.active_version_id),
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
    dep = get_active_deployment(db, agent_id=ag.agent_id, environment="sandbox")
    active_id = dep.active_version_id if dep else None
    versions = (
        db.query(AgentVersion)
        .filter(AgentVersion.agent_id == ag.agent_id)
        .order_by(AgentVersion.created_at.desc(), AgentVersion.id.desc())
        .all()
    )
    return [_format_version(v, active_id) for v in versions]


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

    from backend.app.banking.tools import TOOL_SPECS
    invalid_tools = [t for t in req.enabled_tools if t not in TOOL_SPECS]
    if invalid_tools:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported or non-allowlisted banking tools: {invalid_tools}",
        )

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
        parent_version_id=req.parent_version_id,
        created_by_user_id=current_user.id,
    )
    dep = get_active_deployment(db, agent_id=ag.agent_id, environment="sandbox")
    return _format_version(ver, dep.active_version_id if dep else None)


@router.get("/{agent_id}/versions/compare")
def compare_agent_versions(
    agent_id: str,
    baseline_version_id: str = Query(...),
    candidate_version_id: str = Query(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_default_agent_seeded(db)
    ag = _check_agent_access(db.query(Agent).filter(Agent.agent_id == agent_id).first(), current_user)
    base_v = db.query(AgentVersion).filter(AgentVersion.version_id == baseline_version_id, AgentVersion.agent_id == ag.agent_id).first()
    cand_v = db.query(AgentVersion).filter(AgentVersion.version_id == candidate_version_id, AgentVersion.agent_id == ag.agent_id).first()
    if not base_v or not cand_v:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Baseline or candidate version not found.")

    base_d = _format_version(base_v)
    cand_d = _format_version(cand_v)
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_default_agent_seeded(db)
    ag = _check_agent_access(db.query(Agent).filter(Agent.agent_id == agent_id).first(), current_user)
    ver = db.query(AgentVersion).filter(AgentVersion.version_id == version_id, AgentVersion.agent_id == ag.agent_id).first()
    if not ver:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Version not found.")
    dep = get_active_deployment(db, agent_id=ag.agent_id, environment="sandbox")
    return _format_version(ver, dep.active_version_id if dep else None)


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
    dep = get_active_deployment(db, agent_id=ag.agent_id, environment="sandbox")
    return _format_version(ver, dep.active_version_id if dep else None)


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
        dep = get_active_deployment(db, agent_id=ag.agent_id, environment="sandbox")
        if not dep:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No active version available.")
        target_vid = dep.active_version_id

    ver = db.query(AgentVersion).filter(AgentVersion.version_id == target_vid, AgentVersion.agent_id == ag.agent_id).first()
    if not ver:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Version {target_vid!r} not found.")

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
