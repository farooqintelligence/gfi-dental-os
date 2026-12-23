"""Baseline core and enterprise schema (23 tables; audit_logs follows in 20260201_add_audit_logs).

Revision ID: 20260101_baseline_core
Revises:
Create Date: 2026-01-01
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20260101_baseline_core"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "clinics",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("registered_mobile", sa.String(), nullable=True),
        sa.Column("license_number", sa.String(), nullable=True),
        sa.Column("issuing_council", sa.String(), nullable=True),
        sa.Column(
            "verification_status",
            sa.Enum("PENDING", "VERIFIED", "REJECTED", "REVOKED", name="verificationstatus", native_enum=False, length=16),
            nullable=False,
        ),
        sa.Column("operating_hours", sa.Text(), nullable=True),
        sa.Column("scheduling_context", sa.Text(), nullable=True),
        sa.Column("subscription_status", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_clinics_id", "clinics", ["id"], unique=False)
    op.create_index("ix_clinics_registered_mobile", "clinics", ["registered_mobile"], unique=True)
    op.create_index("ix_clinics_license_number", "clinics", ["license_number"], unique=True)
    op.create_index("ix_clinics_verification_status", "clinics", ["verification_status"], unique=False)
    op.create_index("ix_clinics_subscription_status", "clinics", ["subscription_status"], unique=False)

    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("full_name", sa.String(), nullable=False),
        sa.Column("hashed_password", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=True),
        sa.Column("license_number", sa.String(), nullable=True),
        sa.Column("issuing_council", sa.String(), nullable=True),
        sa.Column(
            "verification_status",
            sa.Enum("PENDING", "VERIFIED", "REJECTED", "REVOKED", name="verificationstatus", native_enum=False, length=16),
            nullable=False,
        ),
        sa.Column("license_certificate_path", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_users_id", "users", ["id"], unique=False)
    op.create_index("ix_users_clinic_id", "users", ["clinic_id"], unique=False)
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_index("ix_users_role", "users", ["role"], unique=False)
    op.create_index("ix_users_license_number", "users", ["license_number"], unique=True)
    op.create_index("ix_users_verification_status", "users", ["verification_status"], unique=False)

    op.create_table(
        "revoked_tokens",
        sa.Column("jti", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("clinic_id", sa.Integer(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("jti"),
    )
    op.create_index("ix_revoked_tokens_user_id", "revoked_tokens", ["user_id"], unique=False)
    op.create_index("ix_revoked_tokens_clinic_id", "revoked_tokens", ["clinic_id"], unique=False)
    op.create_index("ix_revoked_tokens_expires_at", "revoked_tokens", ["expires_at"], unique=False)

    op.create_table(
        "refresh_sessions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("jti", sa.String(length=64), nullable=False),
        sa.Column("family_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("replaced_by_jti", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_refresh_sessions_id", "refresh_sessions", ["id"], unique=False)
    op.create_index("ix_refresh_sessions_jti", "refresh_sessions", ["jti"], unique=True)
    op.create_index("ix_refresh_sessions_family_id", "refresh_sessions", ["family_id"], unique=False)
    op.create_index("ix_refresh_sessions_user_id", "refresh_sessions", ["user_id"], unique=False)
    op.create_index("ix_refresh_sessions_clinic_id", "refresh_sessions", ["clinic_id"], unique=False)
    op.create_index("ix_refresh_sessions_token_hash", "refresh_sessions", ["token_hash"], unique=True)
    op.create_index("ix_refresh_sessions_expires_at", "refresh_sessions", ["expires_at"], unique=False)
    op.create_index("ix_refresh_sessions_revoked_at", "refresh_sessions", ["revoked_at"], unique=False)

    op.create_table(
        "patients",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("age", sa.Integer(), nullable=False),
        sa.Column("gender", sa.String(), nullable=False),
        sa.Column("phone", sa.String(), nullable=False),
        sa.Column("medical_history", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("clinic_id", "phone", name="uq_patient_clinic_phone"),
        sa.UniqueConstraint("id", "clinic_id", name="uq_patients_id_clinic"),
    )
    op.create_index("ix_patients_id", "patients", ["id"], unique=False)
    op.create_index("ix_patients_clinic_id", "patients", ["clinic_id"], unique=False)
    op.create_index("ix_patients_name", "patients", ["name"], unique=False)
    op.create_index("ix_patients_phone", "patients", ["phone"], unique=False)

    op.create_table(
        "appointments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("patient_id", sa.Integer(), nullable=False),
        sa.Column("doctor_name", sa.String(), nullable=False),
        sa.Column("appointment_time", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(), nullable=True),
        sa.Column("notes", sa.String(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "clinic_id", name="uq_appointments_id_clinic"),
    )
    op.create_index("ix_appointments_id", "appointments", ["id"], unique=False)
    op.create_index("ix_appointments_clinic_id", "appointments", ["clinic_id"], unique=False)
    op.create_index("ix_appointments_patient_id", "appointments", ["patient_id"], unique=False)
    op.create_index("ix_appointments_appointment_time", "appointments", ["appointment_time"], unique=False)
    op.create_index("ix_appointments_status", "appointments", ["status"], unique=False)

    op.create_table(
        "treatment_plans",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("patient_id", sa.Integer(), nullable=False),
        sa.Column("diagnosis", sa.String(), nullable=False),
        sa.Column("procedure_name", sa.String(), nullable=False),
        sa.Column("cost", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("status", sa.String(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("cost >= 0", name="ck_treatment_plans_cost_non_negative"),
        sa.UniqueConstraint("id", "clinic_id", name="uq_treatment_plans_id_clinic"),
    )
    op.create_index("ix_treatment_plans_id", "treatment_plans", ["id"], unique=False)
    op.create_index("ix_treatment_plans_clinic_id", "treatment_plans", ["clinic_id"], unique=False)
    op.create_index("ix_treatment_plans_patient_id", "treatment_plans", ["patient_id"], unique=False)
    op.create_index("ix_treatment_plans_status", "treatment_plans", ["status"], unique=False)

    op.create_table(
        "telephony_calls",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("intent", sa.String(), nullable=True),
        sa.Column("processing_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_telephony_calls_clinic_id", "telephony_calls", ["clinic_id"], unique=False)
    op.create_index("ix_telephony_calls_status", "telephony_calls", ["status"], unique=False)
    op.create_index("ix_telephony_calls_created_at", "telephony_calls", ["created_at"], unique=False)

    op.create_table(
        "security_audit_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("clinic_id", sa.Integer(), nullable=True),
        sa.Column("event_type", sa.String(), nullable=False),
        sa.Column("ip_address", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_security_audit_logs_id", "security_audit_logs", ["id"], unique=False)
    op.create_index("ix_security_audit_logs_user_id", "security_audit_logs", ["user_id"], unique=False)
    op.create_index("ix_security_audit_logs_clinic_id", "security_audit_logs", ["clinic_id"], unique=False)
    op.create_index("ix_security_audit_logs_event_type", "security_audit_logs", ["event_type"], unique=False)
    op.create_index("ix_security_audit_logs_created_at", "security_audit_logs", ["created_at"], unique=False)

    op.create_table(
        "ecah_audit_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("agent_type", sa.String(), nullable=False),
        sa.Column("execution_time_ms", sa.Integer(), nullable=False),
        sa.Column("payload_summary", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ecah_audit_logs_id", "ecah_audit_logs", ["id"], unique=False)
    op.create_index("ix_ecah_audit_logs_clinic_id", "ecah_audit_logs", ["clinic_id"], unique=False)
    op.create_index("ix_ecah_audit_logs_agent_type", "ecah_audit_logs", ["agent_type"], unique=False)
    op.create_index("ix_ecah_audit_logs_created_at", "ecah_audit_logs", ["created_at"], unique=False)

    op.create_table(
        "claims_audit_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("claim_status", sa.String(), nullable=False),
        sa.Column("payout_amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_claims_audit_logs_id", "claims_audit_logs", ["id"], unique=False)
    op.create_index("ix_claims_audit_logs_clinic_id", "claims_audit_logs", ["clinic_id"], unique=False)
    op.create_index("ix_claims_audit_logs_claim_status", "claims_audit_logs", ["claim_status"], unique=False)
    op.create_index("ix_claims_audit_logs_created_at", "claims_audit_logs", ["created_at"], unique=False)

    op.create_table(
        "license_review_audit_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("reviewer_id", sa.String(length=120), nullable=False),
        sa.Column("previous_status", sa.String(length=64), nullable=False),
        sa.Column("new_status", sa.String(length=64), nullable=False),
        sa.Column("review_reason", sa.Text(), nullable=False),
        sa.Column("ip_address", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_license_review_audit_logs_id", "license_review_audit_logs", ["id"], unique=False)
    op.create_index("ix_license_review_audit_logs_user_id", "license_review_audit_logs", ["user_id"], unique=False)
    op.create_index("ix_license_review_audit_logs_clinic_id", "license_review_audit_logs", ["clinic_id"], unique=False)
    op.create_index("ix_license_review_audit_logs_created_at", "license_review_audit_logs", ["created_at"], unique=False)

    op.create_table(
        "branch_nodes",
        sa.Column("branch_id", sa.String(length=36), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("location_name", sa.String(length=200), nullable=False),
        sa.Column("device_fingerprint", sa.String(length=128), nullable=False),
        sa.Column("signing_public_key", sa.Text(), nullable=False),
        sa.Column("last_sync_timestamp", sa.DateTime(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.PrimaryKeyConstraint("branch_id"),
        sa.UniqueConstraint("clinic_id", "device_fingerprint", name="uq_branch_clinic_fingerprint"),
    )
    op.create_index("ix_branch_nodes_clinic_id", "branch_nodes", ["clinic_id"], unique=False)
    op.create_index("ix_branch_nodes_is_active", "branch_nodes", ["is_active"], unique=False)

    op.create_table(
        "branch_sync_audit_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("branch_id", sa.String(length=36), nullable=False),
        sa.Column("batch_id", sa.String(length=36), nullable=False),
        sa.Column("sync_status", sa.String(length=24), nullable=False),
        sa.Column("transaction_count", sa.Integer(), nullable=False),
        sa.Column("applied_count", sa.Integer(), nullable=False),
        sa.Column("conflict_count", sa.Integer(), nullable=False),
        sa.Column("payload_sha256", sa.String(length=64), nullable=False),
        sa.Column("result_summary", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["branch_id"], ["branch_nodes.branch_id"]),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("branch_id", "batch_id", name="uq_branch_sync_batch"),
    )
    op.create_index("ix_branch_sync_audit_logs_id", "branch_sync_audit_logs", ["id"], unique=False)
    op.create_index("ix_branch_sync_audit_logs_clinic_id", "branch_sync_audit_logs", ["clinic_id"], unique=False)
    op.create_index("ix_branch_sync_audit_logs_branch_id", "branch_sync_audit_logs", ["branch_id"], unique=False)
    op.create_index("ix_branch_sync_audit_logs_created_at", "branch_sync_audit_logs", ["created_at"], unique=False)

    op.create_table(
        "inventory_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("sku", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column("unit", sa.String(length=40), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("clinic_id", "sku", name="uq_inventory_clinic_sku"),
    )
    op.create_index("ix_inventory_items_id", "inventory_items", ["id"], unique=False)
    op.create_index("ix_inventory_items_clinic_id", "inventory_items", ["clinic_id"], unique=False)

    op.create_table(
        "agent_execution_trace_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("execution_id", sa.String(length=36), nullable=False),
        sa.Column("agent_name", sa.String(length=80), nullable=False),
        sa.Column("execution_latency_ms", sa.Integer(), nullable=False),
        sa.Column("token_consumption", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_agent_execution_trace_logs_id", "agent_execution_trace_logs", ["id"], unique=False)
    op.create_index("ix_agent_execution_trace_logs_clinic_id", "agent_execution_trace_logs", ["clinic_id"], unique=False)
    op.create_index("ix_agent_execution_trace_logs_execution_id", "agent_execution_trace_logs", ["execution_id"], unique=False)
    op.create_index("ix_agent_execution_trace_logs_agent_name", "agent_execution_trace_logs", ["agent_name"], unique=False)
    op.create_index("ix_agent_execution_trace_logs_created_at", "agent_execution_trace_logs", ["created_at"], unique=False)

    op.create_table(
        "idempotency_records",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("operation", sa.String(length=100), nullable=False),
        sa.Column("idempotency_key", sa.String(length=36), nullable=False),
        sa.Column("request_sha256", sa.String(length=64), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("clinic_id", "operation", "idempotency_key", name="uq_idempotency_clinic_operation_key"),
    )
    op.create_index("ix_idempotency_records_id", "idempotency_records", ["id"], unique=False)
    op.create_index("ix_idempotency_records_clinic_id", "idempotency_records", ["clinic_id"], unique=False)
    op.create_index("ix_idempotency_records_state", "idempotency_records", ["state"], unique=False)

    op.create_table(
        "insurance_claims",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("patient_id", sa.Integer(), nullable=False),
        sa.Column("treatment_plan_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=True),
        sa.Column("packet_data", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.id"]),
        sa.ForeignKeyConstraint(["treatment_plan_id"], ["treatment_plans.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_insurance_claims_id", "insurance_claims", ["id"], unique=False)
    op.create_index("ix_insurance_claims_clinic_id", "insurance_claims", ["clinic_id"], unique=False)
    op.create_index("ix_insurance_claims_patient_id", "insurance_claims", ["patient_id"], unique=False)
    op.create_index("ix_insurance_claims_treatment_plan_id", "insurance_claims", ["treatment_plan_id"], unique=False)
    op.create_index("ix_insurance_claims_status", "insurance_claims", ["status"], unique=False)

    op.create_table(
        "recall_campaigns",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("patient_id", sa.Integer(), nullable=False),
        sa.Column("trigger_reason", sa.String(), nullable=False),
        sa.Column("message_content", sa.Text(), nullable=False),
        sa.Column("status", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_recall_campaigns_id", "recall_campaigns", ["id"], unique=False)
    op.create_index("ix_recall_campaigns_clinic_id", "recall_campaigns", ["clinic_id"], unique=False)
    op.create_index("ix_recall_campaigns_patient_id", "recall_campaigns", ["patient_id"], unique=False)
    op.create_index("ix_recall_campaigns_status", "recall_campaigns", ["status"], unique=False)

    op.create_table(
        "purchase_orders",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("supplier_name", sa.String(), nullable=False),
        sa.Column("items_json", sa.Text(), nullable=False),
        sa.Column("total_cost", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("status", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_purchase_orders_id", "purchase_orders", ["id"], unique=False)
    op.create_index("ix_purchase_orders_clinic_id", "purchase_orders", ["clinic_id"], unique=False)
    op.create_index("ix_purchase_orders_status", "purchase_orders", ["status"], unique=False)

    op.create_table(
        "clinical_audits",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("patient_id", sa.Integer(), nullable=False),
        sa.Column("procedure_name", sa.String(), nullable=False),
        sa.Column("safety_status", sa.String(), nullable=False),
        sa.Column("audit_notes", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_clinical_audits_id", "clinical_audits", ["id"], unique=False)
    op.create_index("ix_clinical_audits_clinic_id", "clinical_audits", ["clinic_id"], unique=False)
    op.create_index("ix_clinical_audits_patient_id", "clinical_audits", ["patient_id"], unique=False)
    op.create_index("ix_clinical_audits_safety_status", "clinical_audits", ["safety_status"], unique=False)

    op.create_table(
        "tenant_enterprises",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("region", sa.String(length=100), nullable=False),
        sa.Column("compliance_framework", sa.String(length=100), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tenant_enterprises_id", "tenant_enterprises", ["id"], unique=False)
    op.create_index("ix_tenant_enterprises_name", "tenant_enterprises", ["name"], unique=True)

    op.create_table(
        "enterprise_contracts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("contract_title", sa.String(length=255), nullable=False),
        sa.Column("sla_terms", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenant_enterprises.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_enterprise_contracts_id", "enterprise_contracts", ["id"], unique=False)
    op.create_index("ix_enterprise_contracts_tenant_id", "enterprise_contracts", ["tenant_id"], unique=False)
    op.create_index("ix_enterprise_contracts_status", "enterprise_contracts", ["status"], unique=False)


def downgrade() -> None:
    op.drop_table("enterprise_contracts")
    op.drop_table("tenant_enterprises")
    op.drop_table("clinical_audits")
    op.drop_table("purchase_orders")
    op.drop_table("recall_campaigns")
    op.drop_table("insurance_claims")
    op.drop_table("idempotency_records")
    op.drop_table("agent_execution_trace_logs")
    op.drop_table("inventory_items")
    op.drop_table("branch_sync_audit_logs")
    op.drop_table("branch_nodes")
    op.drop_table("license_review_audit_logs")
    op.drop_table("claims_audit_logs")
    op.drop_table("ecah_audit_logs")
    op.drop_table("security_audit_logs")
    op.drop_table("telephony_calls")
    op.drop_table("treatment_plans")
    op.drop_table("appointments")
    op.drop_table("patients")
    op.drop_table("refresh_sessions")
    op.drop_table("revoked_tokens")
    op.drop_table("users")
    op.drop_table("clinics")
