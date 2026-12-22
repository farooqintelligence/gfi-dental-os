from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.workforce.models import (
    WorkforceAgent,
    WorkforceAgentPermission,
    WorkforceApproval,
    WorkforceTask,
)


_MAX_APPROVAL_REASON_LENGTH = 1000


def grant_agent_permission(
    database: Session,
    *,
    agent_id: int,
    clinic_id: int,
    permission: str,
    requires_approval: bool = True,
) -> WorkforceAgentPermission:
    normalized_permission = permission.strip()
    if not normalized_permission or len(normalized_permission) > 100:
        raise ValueError("Permission names must contain 1 to 100 characters")
    agent = (
        database.query(WorkforceAgent)
        .filter_by(id=agent_id, clinic_id=clinic_id)
        .first()
    )
    if agent is None:
        raise LookupError("Agent not found")
    if normalized_permission not in (agent.capabilities or []):
        raise ValueError("Permission must be declared in the agent capabilities")

    grant = (
        database.query(WorkforceAgentPermission)
        .filter_by(agent_id=agent_id, permission=normalized_permission)
        .first()
    )
    if grant is None:
        grant = WorkforceAgentPermission(
            agent_id=agent_id,
            permission=normalized_permission,
        )
        database.add(grant)
    grant.is_granted = True
    grant.requires_approval = requires_approval
    database.flush()
    return grant


def revoke_agent_permission(
    database: Session,
    *,
    agent_id: int,
    clinic_id: int,
    permission: str,
) -> WorkforceAgentPermission:
    grant = (
        database.query(WorkforceAgentPermission)
        .join(WorkforceAgent)
        .filter(
            WorkforceAgentPermission.agent_id == agent_id,
            WorkforceAgentPermission.permission == permission,
            WorkforceAgent.clinic_id == clinic_id,
        )
        .first()
    )
    if grant is None:
        raise LookupError("Agent permission not found")
    grant.is_granted = False
    database.flush()
    return grant


def get_pending_approval(
    database: Session,
    *,
    task_id: int,
) -> Optional[WorkforceApproval]:
    return (
        database.query(WorkforceApproval)
        .filter_by(task_id=task_id, status="pending")
        .order_by(WorkforceApproval.id.desc())
        .first()
    )


def decide_task_approval(
    database: Session,
    *,
    task_id: int,
    clinic_id: int,
    decided_by: str,
    approved: bool,
    reason: str = "",
) -> WorkforceApproval:
    task = (
        database.query(WorkforceTask)
        .filter_by(id=task_id, clinic_id=clinic_id)
        .first()
    )
    if task is None:
        raise LookupError("Task not found")
    if task.status != "awaiting_approval":
        raise ValueError("Task is not awaiting approval")
    if task.requested_by == decided_by:
        raise PermissionError("The task requester cannot approve their own task")
    if len(reason) > _MAX_APPROVAL_REASON_LENGTH:
        raise ValueError("Approval reason exceeds 1000 characters")

    approval = get_pending_approval(database, task_id=task_id)
    if approval is None:
        raise LookupError("Pending approval not found")
    approval.status = "approved" if approved else "rejected"
    approval.decided_by = decided_by
    approval.reason = reason.strip() or None
    approval.decided_at = datetime.now(timezone.utc)
    if approved:
        task.status = "pending"
    else:
        task.status = "rejected"
        task.completed_at = datetime.now(timezone.utc)
    database.flush()
    return approval
