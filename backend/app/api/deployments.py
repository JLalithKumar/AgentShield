"""Controlled deployment workflow, active state inspection, rollback, and audit logs."""
from __future__ import annotations

from typing import Optional, Set
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user, verify_csrf_token
from backend.app.core.config import settings
from backend.app.core.rate_limit import rate_limiter
from backend.app.database.models import (
    Agent,
    AgentVersion,
    Deployment,
    DeploymentAuditLog,
    DeploymentRequest,
    User,
)
from backend.app.database.session import get_db
from backend.app.schemas.v2 import DeploymentCreateRequest, RollbackRequest
from backend.app.services.deployment_controller import (
    _authorize_deployment_action,
    _record_auth_denial,
    finalize_deployment_request,
    format_deployment_request,
    is_release_approver,
    request_evaluate_and_deploy,
    rollback_deployment,
)
from backend.app.services.seed_service import ensure_default_agent_seeded

deploy_limiter = rate_limiter(
    action="deployments",
    max_requests=settings.RATE_LIMIT_EVALUATIONS_MAX,
    window_seconds=settings.RATE_LIMIT_EVALUATIONS_WINDOW_SECONDS,
)

router = APIRouter(prefix="/deployments", tags=["Deployments"])


def _accessible_agent_ids(db: Session, current_user: User) -> Optional[Set[str]]:
    if is_release_approver(current_user):
        return None
    rows = (
        db.query(Agent.agent_id)
        .filter((Agent.is_system.is_(True)) | (Agent.owner_user_id == current_user.id))
        .all()
    )
    return {row[0] for row in rows}


def _require_agent_access(db: Session, agent_id: str, current_user: User) -> Agent:
    agent = db.query(Agent).filter(Agent.agent_id == agent_id).first()
    if not agent:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Deployment not found.")
    if not is_release_approver(current_user) and not agent.is_system and agent.owner_user_id not in (None, current_user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Deployment not found.")
    return agent


@router.get("")
def list_active_deployments(
    agent_id: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_default_agent_seeded(db)
    allowed_ids = _accessible_agent_ids(db, current_user)
    q = db.query(Deployment)
    if allowed_ids is not None:
        if not allowed_ids:
            return []
        q = q.filter(Deployment.agent_id.in_(allowed_ids))
    if agent_id:
        q = q.filter(Deployment.agent_id == agent_id)
    deps = q.order_by(Deployment.updated_at.desc()).all()
    out = []
    for dep in deps:
        ver = db.query(AgentVersion).filter(AgentVersion.version_id == dep.active_version_id).first()
        out.append({
            "deployment_id": dep.deployment_id,
            "agent_id": dep.agent_id,
            "environment": dep.environment,
            "active_version_id": dep.active_version_id,
            "active_version_label": ver.version_label if ver else dep.active_version_id,
            "active_config_hash": dep.active_config_hash,
            "approved_evaluation_id": dep.approved_evaluation_id,
            "provider": ver.provider if ver else None,
            "model_id": ver.model_id if ver else None,
            "updated_at": dep.updated_at.isoformat() if dep.updated_at else None,
        })
    return out


@router.get("/requests")
def list_deployment_requests(
    agent_id: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_default_agent_seeded(db)
    allowed_ids = _accessible_agent_ids(db, current_user)
    q = db.query(DeploymentRequest)
    if allowed_ids is not None:
        if not allowed_ids:
            return []
        q = q.filter(DeploymentRequest.agent_id.in_(allowed_ids))
    if agent_id:
        q = q.filter(DeploymentRequest.agent_id == agent_id)
    reqs = q.order_by(DeploymentRequest.created_at.desc()).limit(50).all()
    out = []
    for req in reqs:
        dep = db.query(Deployment).filter(
            Deployment.agent_id == req.agent_id, Deployment.environment == req.environment
        ).first()
        if dep:
            out.append(format_deployment_request(db, req, dep))
    return out


@router.get("/audit-logs")
def list_deployment_audit_logs(
    agent_id: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_default_agent_seeded(db)
    allowed_ids = _accessible_agent_ids(db, current_user)
    q = db.query(DeploymentAuditLog)
    if allowed_ids is not None:
        if not allowed_ids:
            return []
        q = q.filter(DeploymentAuditLog.agent_id.in_(allowed_ids))
    if agent_id:
        q = q.filter(DeploymentAuditLog.agent_id == agent_id)
    logs = q.order_by(DeploymentAuditLog.created_at.desc(), DeploymentAuditLog.id.desc()).limit(100).all()
    return [
        {
            "audit_id": row.audit_id,
            "agent_id": row.agent_id,
            "environment": row.environment,
            "action": row.action,
            "deployment_request_id": row.deployment_request_id,
            "evaluation_id": row.evaluation_id,
            "previous_version_id": row.previous_version_id,
            "candidate_version_id": row.candidate_version_id,
            "resulting_active_version_id": row.resulting_active_version_id,
            "candidate_config_hash": row.candidate_config_hash,
            "release_verdict": row.release_verdict,
            "reason": row.reason,
            "actor_label": row.actor_label,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in logs
    ]


@router.post("", status_code=status.HTTP_200_OK)
def trigger_evaluate_and_deploy(
    req: DeploymentCreateRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf_token),
    _rate: None = Depends(deploy_limiter),
    db: Session = Depends(get_db),
):
    """Trigger the controlled Evaluate & Deploy workflow protected by AgentShield Release Gate V2."""
    response.headers["Cache-Control"] = "no-store, private"
    ensure_default_agent_seeded(db)
    try:
        return request_evaluate_and_deploy(
            db,
            agent_id=req.agent_id,
            candidate_version_id=req.candidate_version_id,
            user=current_user,
            environment=req.environment or settings.AGENT_DEFAULT_ENVIRONMENT,
            execution_mode=req.execution_mode,
            scenario_ids=req.scenario_ids,
            require_full_coverage=req.require_full_coverage,
            async_mode=req.async_mode,
            concurrency=req.concurrency,
            timeout_seconds=req.timeout_seconds,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.get("/{deployment_id}")
def get_deployment_status(
    deployment_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_default_agent_seeded(db)
    dep_req = db.query(DeploymentRequest).filter(DeploymentRequest.request_id == deployment_id).first()
    if dep_req:
        _require_agent_access(db, dep_req.agent_id, current_user)
        dep = db.query(Deployment).filter(
            Deployment.agent_id == dep_req.agent_id, Deployment.environment == dep_req.environment
        ).first()
        return format_deployment_request(db, dep_req, dep)

    dep = db.query(Deployment).filter(Deployment.deployment_id == deployment_id).first()
    if not dep:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Deployment not found.")
    _require_agent_access(db, dep.agent_id, current_user)
    ver = db.query(AgentVersion).filter(AgentVersion.version_id == dep.active_version_id).first()
    return {
        "deployment_id": dep.deployment_id,
        "agent_id": dep.agent_id,
        "environment": dep.environment,
        "active_version_id": dep.active_version_id,
        "active_version_label": ver.version_label if ver else dep.active_version_id,
        "active_config_hash": dep.active_config_hash,
        "approved_evaluation_id": dep.approved_evaluation_id,
        "updated_at": dep.updated_at.isoformat() if dep.updated_at else None,
    }


@router.post("/{deployment_id}/finalize")
def finalize_deployment(
    deployment_id: str,
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf_token),
    db: Session = Depends(get_db),
):
    dep_req = db.query(DeploymentRequest).filter(DeploymentRequest.request_id == deployment_id).first()
    if not dep_req:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"DeploymentRequest {deployment_id!r} not found.")

    agent = db.query(Agent).filter(Agent.agent_id == dep_req.agent_id).first()
    try:
        _authorize_deployment_action(
            db,
            agent=agent,
            user=current_user,
            environment=dep_req.environment,
            action="finalize",
            deployment_request_id=dep_req.request_id,
            candidate_version_id=dep_req.candidate_version_id,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))

    if (
        dep_req.requested_by_user_id is not None
        and dep_req.requested_by_user_id != current_user.id
        and not is_release_approver(current_user)
    ):
        reason = "Only the deployment requester, agent owner, or a release approver may finalize this request."
        _record_auth_denial(
            db,
            agent_id=dep_req.agent_id,
            environment=dep_req.environment,
            action="FINALIZE_DENIED",
            reason=reason,
            user=current_user,
            deployment_request_id=dep_req.request_id,
            candidate_version_id=dep_req.candidate_version_id,
        )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason)

    try:
        req = finalize_deployment_request(
            db,
            request_id=deployment_id,
            actor_user_id=current_user.id,
            actor_label=current_user.email,
        )
        dep = db.query(Deployment).filter(
            Deployment.agent_id == req.agent_id, Deployment.environment == req.environment
        ).first()
        return format_deployment_request(db, req, dep)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@router.post("/{deployment_id}/rollback")
def execute_rollback(
    deployment_id: str,
    req: RollbackRequest,
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf_token),
    db: Session = Depends(get_db),
):
    try:
        return rollback_deployment(
            db,
            deployment_id=deployment_id,
            target_version_id=req.target_version_id,
            reason=req.reason,
            user=current_user,
            environment=req.environment,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
