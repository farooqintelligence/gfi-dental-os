from enum import Enum
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Enum as SQLAlchemyEnum,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from pgvector.sqlalchemy import Vector as PgVector
from sqlalchemy.orm import relationship
from datetime import datetime, timezone
from app.core.config import get_embedding_dim
from app.core.database import Base


class EmbeddingVector(TypeDecorator):
    """Dialect-aware embedding column: pgvector ``vector(N)`` on Postgres, JSON on SQLite."""

    impl = JSON
    cache_ok = True

    def __init__(self, dim: int | None = None):
        super().__init__()
        self.dim = dim if dim is not None else get_embedding_dim()

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(PgVector(self.dim))
        return dialect.type_descriptor(JSON())

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        vec = [float(x) for x in value]
        if len(vec) != self.dim:
            raise ValueError(f"Expected embedding dimension {self.dim}, got {len(vec)}")
        if dialect.name == "postgresql":
            return vec
        return vec

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return [float(x) for x in value]


def utc_now() -> datetime:
    """Return a timezone-naive UTC timestamp matching existing DB column contracts."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class VerificationStatus(str, Enum):
    PENDING = "PENDING"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"
    REVOKED = "REVOKED"


class Clinic(Base):
    __tablename__ = "clinics"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    registered_mobile = Column(String, unique=True, index=True, nullable=True)
    license_number = Column(String, unique=True, index=True, nullable=True)
    issuing_council = Column(String, nullable=True)
    verification_status = Column(
        SQLAlchemyEnum(VerificationStatus, native_enum=False, length=16),
        nullable=False,
        default=VerificationStatus.PENDING,
        index=True,
    )
    operating_hours = Column(Text, nullable=True)
    scheduling_context = Column(Text, nullable=True)
    subscription_status = Column(String, default="active", nullable=False, index=True)
    created_at = Column(DateTime, default=utc_now)

    users = relationship("User", back_populates="clinic")
    patients = relationship("Patient", back_populates="clinic")
    appointments = relationship("Appointment", back_populates="clinic")
    treatments = relationship("TreatmentPlan", back_populates="clinic")
    telephony_calls = relationship("TelephonyCall", back_populates="clinic")
    ecah_audit_logs = relationship("ECAHAuditLog", back_populates="clinic")
    claims_audit_logs = relationship("ClaimsAuditLog", back_populates="clinic")
    agent_execution_traces = relationship("AgentExecutionTraceLog", back_populates="clinic")
    idempotency_records = relationship("IdempotencyRecord", back_populates="clinic")
    branch_nodes = relationship("BranchNode", back_populates="clinic")
    inventory_items = relationship("InventoryItem", back_populates="clinic")

    @property
    def is_verified(self) -> bool:
        return self.verification_status == VerificationStatus.VERIFIED

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    full_name = Column(String, nullable=False)
    hashed_password = Column(String, nullable=False)
    role = Column(String, default="receptionist", index=True)
    license_number = Column(String, unique=True, index=True, nullable=True)
    issuing_council = Column(String, nullable=True)
    verification_status = Column(
        SQLAlchemyEnum(VerificationStatus, native_enum=False, length=16),
        nullable=False,
        default=VerificationStatus.PENDING,
        index=True,
    )
    license_certificate_path = Column(String, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    clinic = relationship("Clinic", back_populates="users")

    @property
    def is_verified(self) -> bool:
        return self.verification_status == VerificationStatus.VERIFIED


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"

    jti = Column(String(64), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=True, index=True)
    expires_at = Column(DateTime, nullable=False, index=True)
    revoked_at = Column(DateTime, default=utc_now, nullable=False)


class RefreshSession(Base):
    __tablename__ = "refresh_sessions"

    id = Column(Integer, primary_key=True, index=True)
    jti = Column(String(64), unique=True, index=True, nullable=False)
    family_id = Column(String(64), index=True, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    token_hash = Column(String(64), unique=True, index=True, nullable=False)
    expires_at = Column(DateTime, nullable=False, index=True)
    revoked_at = Column(DateTime, nullable=True, index=True)
    replaced_by_jti = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)


class Patient(Base):
    __tablename__ = "patients"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    name = Column(String, nullable=False, index=True)
    age = Column(Integer, nullable=False)
    gender = Column(String, nullable=False)
    phone = Column(String, index=True, nullable=False)
    medical_history = Column(String, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    appointments = relationship("Appointment", back_populates="patient", cascade="all, delete-orphan")
    treatments = relationship("TreatmentPlan", back_populates="patient", cascade="all, delete-orphan")
    clinic = relationship("Clinic", back_populates="patients")

    __table_args__ = (
        UniqueConstraint("clinic_id", "phone", name="uq_patient_clinic_phone"),
        UniqueConstraint("id", "clinic_id", name="uq_patients_id_clinic"),
    )

class Appointment(Base):
    __tablename__ = "appointments"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    doctor_name = Column(String, nullable=False)
    appointment_time = Column(DateTime, nullable=False, index=True)
    status = Column(String, default="Scheduled", index=True)
    notes = Column(String, nullable=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    patient = relationship("Patient", back_populates="appointments")
    clinic = relationship("Clinic", back_populates="appointments")

    __table_args__ = (
        UniqueConstraint("id", "clinic_id", name="uq_appointments_id_clinic"),
    )

class TreatmentPlan(Base):
    __tablename__ = "treatment_plans"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    diagnosis = Column(String, nullable=False)
    procedure_name = Column(String, nullable=False)
    cost = Column(Numeric(12, 2), nullable=False)
    status = Column(String, default="Proposed", index=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    patient = relationship("Patient", back_populates="treatments")
    clinic = relationship("Clinic", back_populates="treatments")

    __table_args__ = (
        CheckConstraint("cost >= 0", name="ck_treatment_plans_cost_non_negative"),
        UniqueConstraint("id", "clinic_id", name="uq_treatment_plans_id_clinic"),
    )


class TelephonyCall(Base):
    __tablename__ = "telephony_calls"

    id = Column(String, primary_key=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    status = Column(String, nullable=False, default="processing", index=True)
    intent = Column(String, nullable=True)
    processing_ms = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False, index=True)

    clinic = relationship("Clinic", back_populates="telephony_calls")


class SecurityAuditLog(Base):
    __tablename__ = "security_audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=True, index=True)
    event_type = Column(String, nullable=False, index=True)
    ip_address = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False, index=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    action = Column(String(120), nullable=False, index=True)
    entity_type = Column(String(80), nullable=False, index=True)
    entity_id = Column(String(120), nullable=True)
    metadata_json = Column(Text, nullable=False, default="{}")
    created_at = Column(DateTime, default=utc_now, nullable=False, index=True)


class ECAHAuditLog(Base):
    __tablename__ = "ecah_audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    agent_type = Column(String, nullable=False, index=True)
    execution_time_ms = Column(Integer, nullable=False)
    payload_summary = Column(Text, nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False, index=True)

    clinic = relationship("Clinic", back_populates="ecah_audit_logs")


class ClaimsAuditLog(Base):
    __tablename__ = "claims_audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    claim_status = Column(String, nullable=False, index=True)
    payout_amount = Column(Numeric(12, 2), nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False, index=True)

    clinic = relationship("Clinic", back_populates="claims_audit_logs")


class LicenseReviewAuditLog(Base):
    __tablename__ = "license_review_audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    reviewer_id = Column(String(120), nullable=False)
    previous_status = Column(String(64), nullable=False)
    new_status = Column(String(64), nullable=False)
    review_reason = Column(Text, nullable=False)
    ip_address = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False, index=True)


class BranchNode(Base):
    __tablename__ = "branch_nodes"

    branch_id = Column(String(36), primary_key=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    location_name = Column(String(200), nullable=False)
    device_fingerprint = Column(String(128), nullable=False)
    signing_public_key = Column(Text, nullable=False)
    last_sync_timestamp = Column(DateTime, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True, index=True)
    created_at = Column(DateTime, nullable=False, default=utc_now)

    clinic = relationship("Clinic", back_populates="branch_nodes")

    __table_args__ = (
        UniqueConstraint("clinic_id", "device_fingerprint", name="uq_branch_clinic_fingerprint"),
    )


class BranchSyncAuditLog(Base):
    __tablename__ = "branch_sync_audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    branch_id = Column(String(36), ForeignKey("branch_nodes.branch_id"), nullable=False, index=True)
    batch_id = Column(String(36), nullable=False)
    sync_status = Column(String(24), nullable=False)
    transaction_count = Column(Integer, nullable=False)
    applied_count = Column(Integer, nullable=False)
    conflict_count = Column(Integer, nullable=False)
    payload_sha256 = Column(String(64), nullable=False)
    result_summary = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utc_now, index=True)

    __table_args__ = (
        UniqueConstraint("branch_id", "batch_id", name="uq_branch_sync_batch"),
    )


class InventoryItem(Base):
    __tablename__ = "inventory_items"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    sku = Column(String(100), nullable=False)
    name = Column(String(200), nullable=False)
    quantity = Column(Numeric(12, 3), nullable=False)
    unit = Column(String(40), nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    clinic = relationship("Clinic", back_populates="inventory_items")

    __table_args__ = (UniqueConstraint("clinic_id", "sku", name="uq_inventory_clinic_sku"),)


class AgentExecutionTraceLog(Base):
    __tablename__ = "agent_execution_trace_logs"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    execution_id = Column(String(36), nullable=False, index=True)
    agent_name = Column(String(80), nullable=False, index=True)
    execution_latency_ms = Column(Integer, nullable=False)
    token_consumption = Column(Integer, nullable=False, default=0)
    status = Column(String(16), nullable=False)
    attempt_number = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime, nullable=False, default=utc_now, index=True)

    clinic = relationship("Clinic", back_populates="agent_execution_traces")


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    operation = Column(String(100), nullable=False)
    idempotency_key = Column(String(36), nullable=False)
    request_sha256 = Column(String(64), nullable=False)
    state = Column(String(16), nullable=False, default="PROCESSING", index=True)
    created_at = Column(DateTime, nullable=False, default=utc_now)
    updated_at = Column(DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    clinic = relationship("Clinic", back_populates="idempotency_records")

    __table_args__ = (
        UniqueConstraint("clinic_id", "operation", "idempotency_key", name="uq_idempotency_clinic_operation_key"),
    )


class InsuranceClaim(Base):
    __tablename__ = "insurance_claims"
    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    treatment_plan_id = Column(Integer, ForeignKey("treatment_plans.id"), nullable=False, index=True)
    status = Column(String, default="Generated", index=True)
    packet_data = Column(Text, nullable=False)
    created_at = Column(DateTime, default=utc_now)


class RecallCampaign(Base):
    __tablename__ = "recall_campaigns"
    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    trigger_reason = Column(String, nullable=False)
    message_content = Column(Text, nullable=False)
    status = Column(String, default="Pending", index=True)
    created_at = Column(DateTime, default=utc_now)


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    supplier_name = Column(String, nullable=False)
    items_json = Column(Text, nullable=False)
    total_cost = Column(Numeric(12, 2), nullable=False)
    status = Column(String, default="Draft", index=True)
    created_at = Column(DateTime, default=utc_now)


class ClinicalAudit(Base):
    __tablename__ = "clinical_audits"
    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    procedure_name = Column(String, nullable=False)
    safety_status = Column(String, nullable=False, index=True)
    audit_notes = Column(Text, nullable=False)
    created_at = Column(DateTime, default=utc_now)


class OutboxEvent(Base):
    """Transactional outbox row committed atomically with domain mutations."""
    __tablename__ = "outbox_events"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    event_id = Column(String(120), nullable=False, unique=True, index=True)
    aggregate_type = Column(String(80), nullable=False, index=True)
    aggregate_id = Column(String(120), nullable=False)
    event_type = Column(String(120), nullable=False, index=True)
    payload = Column(JSON().with_variant(JSONB(), "postgresql"), nullable=False, default=dict)
    status = Column(String(24), nullable=False, default="pending", index=True)
    attempts = Column(Integer, nullable=False, default=0)
    next_attempt_at = Column(DateTime, nullable=False, default=utc_now, index=True)
    created_at = Column(DateTime, nullable=False, default=utc_now, index=True)
    processed_at = Column(DateTime, nullable=True)
    last_error = Column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'processing', 'published', 'failed', 'dead_letter')",
            name="ck_outbox_events_status",
        ),
        Index("ix_outbox_events_status_next_attempt_at", "status", "next_attempt_at"),
        Index("ix_outbox_events_clinic_id_created_at", "clinic_id", "created_at"),
    )


class RagDocument(Base):
    """Tenant-scoped knowledge document metadata for clinical/SOP RAG."""

    __tablename__ = "rag_documents"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    source = Column(String(500), nullable=False)
    doc_type = Column(String(80), nullable=False, default="sop", index=True)
    version = Column(String(40), nullable=False, default="1.0")
    title = Column(String(300), nullable=False)
    content_hash = Column(String(64), nullable=False, index=True)
    metadata_json = Column(JSON().with_variant(JSONB(), "postgresql"), nullable=False, default=dict)
    created_at = Column(DateTime, nullable=False, default=utc_now, index=True)
    updated_at = Column(DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    chunks = relationship("RagChunk", back_populates="document", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("clinic_id", "content_hash", name="uq_rag_documents_clinic_content_hash"),
        UniqueConstraint("id", "clinic_id", name="uq_rag_documents_id_clinic"),
    )


class RagChunk(Base):
    """Tenant-scoped text chunk and vector embedding for RAG retrieval."""

    __tablename__ = "rag_chunks"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    document_id = Column(
        Integer,
        ForeignKey("rag_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chunk_index = Column(Integer, nullable=False)
    content = Column(Text, nullable=False)
    content_hash = Column(String(64), nullable=False, index=True)
    token_count = Column(Integer, nullable=False, default=0)
    metadata_json = Column(JSON().with_variant(JSONB(), "postgresql"), nullable=False, default=dict)
    embedding = Column(EmbeddingVector(), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utc_now, index=True)

    document = relationship("RagDocument", back_populates="chunks")

    __table_args__ = (
        UniqueConstraint("clinic_id", "document_id", "chunk_index", name="uq_rag_chunks_clinic_doc_idx"),
        Index("ix_rag_chunks_clinic_id_document_id", "clinic_id", "document_id"),
    )
