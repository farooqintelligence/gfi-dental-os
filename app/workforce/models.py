from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.workforce.database import WorkforceBase


class WorkforceAgent(WorkforceBase):
    __tablename__ = "workforce_agents"

    id = Column(Integer, primary_key=True)
    clinic_id = Column(Integer, nullable=False, index=True)
    agent_key = Column(String(100), nullable=False)
    display_name = Column(String(200), nullable=False)
    role = Column(String(100), nullable=False)
    instructions = Column(Text, nullable=False)
    capabilities = Column(JSON, nullable=False, default=list)
    max_retries = Column(Integer, nullable=False, default=0)
    is_enabled = Column(Boolean, nullable=False, default=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    permissions = relationship(
        "WorkforceAgentPermission",
        back_populates="agent",
        cascade="all, delete-orphan",
    )
    tasks = relationship("WorkforceTask", back_populates="agent")

    __table_args__ = (
        UniqueConstraint("clinic_id", "agent_key", name="uq_workforce_agent_clinic_key"),
    )


class WorkforceTask(WorkforceBase):
    __tablename__ = "workforce_tasks"

    id = Column(Integer, primary_key=True)
    parent_id = Column(
        Integer,
        ForeignKey("workforce_tasks.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    root_task_id = Column(Integer, nullable=True, index=True)
    clinic_id = Column(Integer, nullable=False, index=True)
    agent_id = Column(
        Integer,
        ForeignKey("workforce_agents.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    handler_key = Column(String(100), nullable=False)
    requested_by = Column(String(200), nullable=False)
    depth = Column(Integer, nullable=False, default=0)
    status = Column(String(32), nullable=False, default="pending", index=True)
    input_data = Column(JSON, nullable=False, default=dict)
    result_data = Column(JSON, nullable=True)
    error_summary = Column(Text, nullable=True)
    attempt_count = Column(Integer, nullable=False, default=0)
    max_attempts = Column(Integer, nullable=False, default=1)
    cancel_requested = Column(Boolean, nullable=False, default=False)
    cancelled_by = Column(String(200), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    next_attempt_at = Column(DateTime(timezone=True), nullable=True)

    parent = relationship(
        "WorkforceTask",
        remote_side="WorkforceTask.id",
        back_populates="children",
        foreign_keys=[parent_id],
    )
    children = relationship(
        "WorkforceTask",
        back_populates="parent",
        foreign_keys=[parent_id],
    )
    agent = relationship("WorkforceAgent", back_populates="tasks")
    approvals = relationship(
        "WorkforceApproval",
        back_populates="task",
        cascade="all, delete-orphan",
    )
    executions = relationship(
        "WorkforceExecution",
        back_populates="task",
        cascade="all, delete-orphan",
        order_by="WorkforceExecution.attempt_number",
    )

    __table_args__ = (
        Index("ix_workforce_tasks_root_status", "root_task_id", "status"),
    )


class WorkforceAgentPermission(WorkforceBase):
    __tablename__ = "workforce_agent_permissions"

    id = Column(Integer, primary_key=True)
    agent_id = Column(
        Integer,
        ForeignKey("workforce_agents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    permission = Column(String(100), nullable=False)
    is_granted = Column(Boolean, nullable=False, default=False)
    requires_approval = Column(Boolean, nullable=False, default=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    agent = relationship("WorkforceAgent", back_populates="permissions")

    __table_args__ = (
        UniqueConstraint(
            "agent_id",
            "permission",
            name="uq_workforce_agent_permission",
        ),
    )


class WorkforceApproval(WorkforceBase):
    __tablename__ = "workforce_approvals"

    id = Column(Integer, primary_key=True)
    task_id = Column(
        Integer,
        ForeignKey("workforce_tasks.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    permission = Column(String(100), nullable=False)
    status = Column(String(24), nullable=False, default="pending", index=True)
    requested_by = Column(String(200), nullable=False)
    decided_by = Column(String(200), nullable=True)
    reason = Column(Text, nullable=True)
    requested_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    decided_at = Column(DateTime(timezone=True), nullable=True)

    task = relationship("WorkforceTask", back_populates="approvals")


class WorkforceExecution(WorkforceBase):
    __tablename__ = "workforce_executions"

    id = Column(Integer, primary_key=True)
    task_id = Column(
        Integer,
        ForeignKey("workforce_tasks.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    attempt_number = Column(Integer, nullable=False)
    status = Column(String(24), nullable=False)
    started_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    completed_at = Column(DateTime(timezone=True), nullable=True)
    error_summary = Column(Text, nullable=True)

    task = relationship("WorkforceTask", back_populates="executions")

    __table_args__ = (
        UniqueConstraint(
            "task_id",
            "attempt_number",
            name="uq_workforce_execution_attempt",
        ),
    )
