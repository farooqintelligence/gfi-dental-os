import json
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.deps import CLINIC_ADMIN_ROLES, verify_active_dentist
from app.models.models import User
from app.workforce.database import get_workforce_db
from app.workforce.handlers import handler_registry
from app.workforce.models import WorkforceAgent, WorkforceTask
from app.workforce.permissions import (
    decide_task_approval,
    grant_agent_permission,
    revoke_agent_permission,
)
from app.workforce.registry import (
    create_agent,
    get_agent,
    list_agents,
    set_agent_enabled,
)
from app.workforce.task_ledger import (
    cancel_task,
    create_task,
    get_task,
    list_tasks,
)


router = APIRouter(prefix="/api/v1/workforce", tags=["Agent Workforce"])
logger = logging.getLogger(__name__)


def _audit_workforce_event(
    *,
    actor: User,
    action: str,
    entity_type: str,
    entity_id: int | str,
    metadata: Optional[Dict[str, Any]] = None,
) -> None:
    """Emit structured PHI-safe audit telemetry without coupling to the Dental DB."""
    logger.info(
        json.dumps(
            {
                "event": "workforce_audit",
                "clinic_id": actor.clinic_id,
                "actor_id": actor.id,
                "action": action,
                "entity_type": entity_type,
                "entity_id": str(entity_id),
                "metadata": metadata or {},
            },
            separators=(",", ":"),
            sort_keys=True,
        )
    )


class AgentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    agent_key: str = Field(min_length=1, max_length=100)
    display_name: str = Field(min_length=1, max_length=200)
    role: str = Field(min_length=1, max_length=100)
    instructions: str = Field(min_length=1, max_length=4000)
    capabilities: List[str] = Field(default_factory=list, max_length=20)
    max_retries: int = Field(default=0, ge=0, le=5)


class AgentEnabledRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


class PermissionGrantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    permission: str = Field(min_length=1, max_length=100)
    requires_approval: bool = True


class TaskCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: int = Field(gt=0)
    handler_key: str = Field(min_length=1, max_length=100)
    input_data: Dict[str, Any] = Field(default_factory=dict)
    parent_id: Optional[int] = Field(default=None, gt=0)
    max_attempts: Optional[int] = Field(default=None, ge=1, le=5)


class ApprovalDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    approved: bool
    reason: str = Field(default="", max_length=1000)


class AgentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    clinic_id: int
    agent_key: str
    display_name: str
    role: str
    instructions: str
    capabilities: List[str]
    max_retries: int
    is_enabled: bool
    created_at: datetime
    updated_at: datetime


class TaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    parent_id: Optional[int]
    root_task_id: Optional[int]
    clinic_id: int
    agent_id: int
    handler_key: str
    requested_by: str
    depth: int
    status: str
    input_data: Dict[str, Any]
    result_data: Optional[Dict[str, Any]]
    error_summary: Optional[str]
    attempt_count: int
    max_attempts: int
    cancel_requested: bool
    cancelled_by: Optional[str]
    created_at: datetime
    updated_at: datetime
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    next_attempt_at: Optional[datetime]


class ApprovalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_id: int
    permission: str
    status: str
    requested_by: str
    decided_by: Optional[str]
    reason: Optional[str]
    requested_at: datetime
    decided_at: Optional[datetime]


class ExecutionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_id: int
    attempt_number: int
    status: str
    started_at: datetime
    completed_at: Optional[datetime]
    error_summary: Optional[str]


class HandlerResponse(BaseModel):
    handler_key: str
    required_permission: Optional[str]


def _actor_id(user: User) -> str:
    return f"user:{user.id}"


def _require_clinic_admin(user: User) -> None:
    if user.role not in CLINIC_ADMIN_ROLES:
        raise HTTPException(
            status_code=403,
            detail="A clinic administrator role is required for agent management",
        )


def _commit_or_conflict(database: Session) -> None:
    try:
        database.commit()
    except IntegrityError as error:
        database.rollback()
        raise HTTPException(
            status_code=409,
            detail="The requested Workforce record conflicts with existing data",
        ) from error


def _agent_or_404(
    database: Session,
    *,
    agent_id: int,
    clinic_id: int,
) -> WorkforceAgent:
    agent = get_agent(database, agent_id=agent_id, clinic_id=clinic_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return agent


def _task_or_404(
    database: Session,
    *,
    task_id: int,
    clinic_id: int,
) -> WorkforceTask:
    task = get_task(database, task_id=task_id, clinic_id=clinic_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@router.get("/handlers", response_model=List[HandlerResponse])
def get_registered_handlers(
    current_user: User = Depends(verify_active_dentist),
):
    del current_user
    return [
        {
            "handler_key": key,
            "required_permission": handler_registry.required_permission(key),
        }
        for key in handler_registry.keys()
    ]


@router.post("/agents", response_model=AgentResponse, status_code=201)
def create_agent_endpoint(
    request: AgentCreateRequest,
    database: Session = Depends(get_workforce_db),
    current_user: User = Depends(verify_active_dentist),
):
    _require_clinic_admin(current_user)
    try:
        agent = create_agent(
            database,
            clinic_id=current_user.clinic_id,
            **request.model_dump(),
        )
    except ValueError as error:
        status_code = 409 if "already exists" in str(error) else 422
        raise HTTPException(status_code=status_code, detail=str(error)) from error
    _commit_or_conflict(database)
    database.refresh(agent)
    _audit_workforce_event(
        actor=current_user,
        action="workforce.agent.created",
        entity_type="workforce_agent",
        entity_id=agent.id,
        metadata={"agent_key": agent.agent_key},
    )
    return agent


@router.get("/agents", response_model=List[AgentResponse])
def get_agents(
    include_disabled: bool = False,
    database: Session = Depends(get_workforce_db),
    current_user: User = Depends(verify_active_dentist),
):
    return list_agents(
        database,
        clinic_id=current_user.clinic_id,
        include_disabled=include_disabled,
    )


@router.patch("/agents/{agent_id}", response_model=AgentResponse)
def update_agent_enabled(
    agent_id: int,
    request: AgentEnabledRequest,
    database: Session = Depends(get_workforce_db),
    current_user: User = Depends(verify_active_dentist),
):
    _require_clinic_admin(current_user)
    try:
        agent = set_agent_enabled(
            database,
            agent_id=agent_id,
            clinic_id=current_user.clinic_id,
            enabled=request.enabled,
        )
    except LookupError as error:
        raise HTTPException(status_code=404, detail="Agent not found") from error
    _commit_or_conflict(database)
    database.refresh(agent)
    _audit_workforce_event(
        actor=current_user,
        action="workforce.agent.updated",
        entity_type="workforce_agent",
        entity_id=agent.id,
        metadata={"is_enabled": agent.is_enabled},
    )
    return agent


@router.put(
    "/agents/{agent_id}/permissions",
    status_code=200,
)
def grant_agent_permission_endpoint(
    agent_id: int,
    request: PermissionGrantRequest,
    database: Session = Depends(get_workforce_db),
    current_user: User = Depends(verify_active_dentist),
):
    _require_clinic_admin(current_user)
    _agent_or_404(
        database,
        agent_id=agent_id,
        clinic_id=current_user.clinic_id,
    )
    try:
        grant = grant_agent_permission(
            database,
            agent_id=agent_id,
            clinic_id=current_user.clinic_id,
            permission=request.permission,
            requires_approval=request.requires_approval,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    _commit_or_conflict(database)
    _audit_workforce_event(
        actor=current_user,
        action="workforce.permission.granted",
        entity_type="workforce_agent",
        entity_id=agent_id,
        metadata={"permission": grant.permission, "requires_approval": grant.requires_approval},
    )
    return {
        "agent_id": grant.agent_id,
        "permission": grant.permission,
        "is_granted": grant.is_granted,
        "requires_approval": grant.requires_approval,
    }


@router.delete("/agents/{agent_id}/permissions/{permission}")
def revoke_agent_permission_endpoint(
    agent_id: int,
    permission: str,
    database: Session = Depends(get_workforce_db),
    current_user: User = Depends(verify_active_dentist),
):
    _require_clinic_admin(current_user)
    _agent_or_404(
        database,
        agent_id=agent_id,
        clinic_id=current_user.clinic_id,
    )
    try:
        grant = revoke_agent_permission(
            database,
            agent_id=agent_id,
            clinic_id=current_user.clinic_id,
            permission=permission,
        )
    except LookupError as error:
        raise HTTPException(
            status_code=404,
            detail="Agent permission not found",
        ) from error
    _commit_or_conflict(database)
    _audit_workforce_event(
        actor=current_user,
        action="workforce.permission.revoked",
        entity_type="workforce_agent",
        entity_id=agent_id,
        metadata={"permission": grant.permission},
    )
    return {"agent_id": grant.agent_id, "permission": grant.permission, "is_granted": False}


@router.post("/tasks", response_model=TaskResponse, status_code=201)
def create_task_endpoint(
    request: TaskCreateRequest,
    database: Session = Depends(get_workforce_db),
    current_user: User = Depends(verify_active_dentist),
):
    try:
        task = create_task(
            database,
            clinic_id=current_user.clinic_id,
            requested_by=_actor_id(current_user),
            **request.model_dump(),
        )
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    _commit_or_conflict(database)
    database.refresh(task)
    _audit_workforce_event(
        actor=current_user,
        action="workforce.task.created",
        entity_type="workforce_task",
        entity_id=task.id,
        metadata={"agent_id": task.agent_id, "handler_key": task.handler_key},
    )
    return task


@router.get("/tasks", response_model=List[TaskResponse])
def get_tasks(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    database: Session = Depends(get_workforce_db),
    current_user: User = Depends(verify_active_dentist),
):
    return list_tasks(
        database,
        clinic_id=current_user.clinic_id,
        limit=limit,
        offset=offset,
    )


@router.get("/tasks/{task_id}", response_model=TaskResponse)
def get_task_endpoint(
    task_id: int,
    database: Session = Depends(get_workforce_db),
    current_user: User = Depends(verify_active_dentist),
):
    return _task_or_404(
        database,
        task_id=task_id,
        clinic_id=current_user.clinic_id,
    )


@router.get(
    "/tasks/{task_id}/approvals",
    response_model=List[ApprovalResponse],
)
def get_task_approvals(
    task_id: int,
    database: Session = Depends(get_workforce_db),
    current_user: User = Depends(verify_active_dentist),
):
    task = _task_or_404(
        database,
        task_id=task_id,
        clinic_id=current_user.clinic_id,
    )
    return task.approvals


@router.post(
    "/tasks/{task_id}/approval",
    response_model=ApprovalResponse,
)
def decide_task_approval_endpoint(
    task_id: int,
    request: ApprovalDecisionRequest,
    database: Session = Depends(get_workforce_db),
    current_user: User = Depends(verify_active_dentist),
):
    try:
        approval = decide_task_approval(
            database,
            task_id=task_id,
            clinic_id=current_user.clinic_id,
            decided_by=_actor_id(current_user),
            approved=request.approved,
            reason=request.reason,
        )
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    _commit_or_conflict(database)
    database.refresh(approval)
    _audit_workforce_event(
        actor=current_user,
        action="workforce.approval.decided",
        entity_type="workforce_task",
        entity_id=task_id,
        metadata={"permission": approval.permission, "status": approval.status},
    )
    return approval


@router.get(
    "/tasks/{task_id}/executions",
    response_model=List[ExecutionResponse],
)
def get_task_executions(
    task_id: int,
    database: Session = Depends(get_workforce_db),
    current_user: User = Depends(verify_active_dentist),
):
    task = _task_or_404(
        database,
        task_id=task_id,
        clinic_id=current_user.clinic_id,
    )
    return task.executions


@router.post("/tasks/{task_id}/cancel", response_model=TaskResponse)
def cancel_task_endpoint(
    task_id: int,
    database: Session = Depends(get_workforce_db),
    current_user: User = Depends(verify_active_dentist),
):
    try:
        task = cancel_task(
            database,
            task_id=task_id,
            clinic_id=current_user.clinic_id,
            cancelled_by=_actor_id(current_user),
        )
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    _commit_or_conflict(database)
    database.refresh(task)
    _audit_workforce_event(
        actor=current_user,
        action="workforce.task.cancelled",
        entity_type="workforce_task",
        entity_id=task.id,
        metadata={"status": task.status},
    )
    return task
