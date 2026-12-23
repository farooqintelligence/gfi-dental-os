"""
Agents API Router — Draft-only operational agents with tenant scoping and audit logging.

All 4 domain agents: Insurance Pre-Auth, Patient Retention,
Inventory Auto-Pilot, and Chair-Side Safety Audit.
"""
from datetime import datetime, timezone
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.api.v1.deps import verify_active_clinic_user, verify_active_dentist
from app.models.models import User
from app.agents.graph import AgentLLMAdapter, GeminiAgentLLMAdapter, run_agent_graph
from app.agents.insurance_agent import InsurancePreAuthAgent
from app.agents.retention_agent import RetentionAgent
from app.agents.inventory_agent import InventoryAgent
from app.agents.audit_agent import ClinicalAuditAgent
from app.rag.ingest import EmbeddingAdapter, GeminiEmbeddingAdapter
from app.services.audit_log import persist_audit_event

logger = logging.getLogger("gfi.agents")

router = APIRouter(prefix="/agents", tags=["Agents"])


class AgentAskRequest(BaseModel):
    """Request payload for corrective-RAG clinic Q&A.

    ``clinic_id`` is intentionally ignored even if a client supplies it; tenancy
    is derived solely from the authenticated JWT principal.
    """

    model_config = ConfigDict(extra="ignore")

    question: str = Field(..., min_length=1, max_length=2000)


class AgentCitation(BaseModel):
    document_id: int
    chunk_id: int
    citation: str
    source: str
    title: str
    version: str
    score: float


class AgentAskResponse(BaseModel):
    decision: str
    answer: str
    citations: list[AgentCitation]
    retry_count: int
    intent: str
    trace_id: str


def get_agent_embedder() -> EmbeddingAdapter:
    return GeminiEmbeddingAdapter()


def get_agent_llm() -> AgentLLMAdapter:
    return GeminiAgentLLMAdapter()


@router.post("/ask", response_model=AgentAskResponse)
def ask_clinic_agent(
    payload: AgentAskRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_user),
    embedder: EmbeddingAdapter = Depends(get_agent_embedder),
    llm: AgentLLMAdapter = Depends(get_agent_llm),
):
    """Run the tenant-scoped corrective-RAG LangGraph assistant."""
    try:
        state = run_agent_graph(
            db=db,
            clinic_id=current_user.clinic_id,
            user_id=current_user.id,
            question=payload.question,
            embedder=embedder,
            llm=llm,
            commit=True,
        )
    except Exception as exc:
        logger.error("Agent ask workflow failed (%s)", type(exc).__name__)
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Assistant workflow is temporarily unavailable.",
        ) from exc

    return AgentAskResponse(
        decision=state["decision"],
        answer=state["draft_answer"],
        citations=[AgentCitation(**c) for c in state.get("citations", [])],
        retry_count=int(state.get("retry_count", 0)),
        intent=state["intent"],
        trace_id=state["trace_id"],
    )

# Singleton instances
insurance_agent = InsurancePreAuthAgent()
retention_agent = RetentionAgent()
inventory_agent = InventoryAgent()
audit_agent = ClinicalAuditAgent()


@router.post("/insurance/process/{clinic_id}/{treatment_plan_id}")
async def trigger_insurance_agent(
    clinic_id: int,
    treatment_plan_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_dentist),
):
    """Trigger the draft-only Insurance & Pre-Authorization Agent."""
    if clinic_id != current_user.clinic_id:
        raise HTTPException(status_code=403, detail="Clinic context mismatch")
    try:
        result = await insurance_agent.process_treatment_plan(db, clinic_id, treatment_plan_id)
        if not result:
            return {
                "status": "Failed",
                "agent": "InsurancePreAuth",
                "packet": {"error": "Treatment plan not found for this clinic."},
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        persist_audit_event(
            db,
            actor_id=current_user.id,
            clinic_id=clinic_id,
            action="agent.insurance.drafted",
            entity_type="insurance_claim",
            entity_id=result.id,
            metadata={"treatment_plan_id": treatment_plan_id},
        )
        return {
            "status": "Drafted",
            "agent": "InsurancePreAuth",
            "packet": {
                "claim_id": result.id,
                "claim_status": result.status,
                "packet_data": result.packet_data,
            },
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    except Exception as exc:
        logger.error("Insurance agent failed (%s)", type(exc).__name__)
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Insurance agent is temporarily unavailable.",
        ) from exc


@router.post("/retention/scan/{clinic_id}")
async def trigger_retention_agent(
    clinic_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_dentist),
):
    """Trigger the draft-only Patient Retention & Reactivation Agent."""
    if clinic_id != current_user.clinic_id:
        raise HTTPException(status_code=403, detail="Clinic context mismatch")
    try:
        results = await retention_agent.scan_and_trigger_recalls(db, clinic_id)
        persist_audit_event(
            db,
            actor_id=current_user.id,
            clinic_id=clinic_id,
            action="agent.retention.scanned",
            entity_type="recall_campaign",
            metadata={"campaigns_created": len(results), "messages_sent": 0},
        )
        return {
            "status": "Drafted",
            "agent": "PatientRetention",
            "packet": {
                "campaigns_created": len(results),
                "messages_sent": 0,
                "details": [{"id": c.id, "reason": c.trigger_reason} for c in results],
            },
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    except Exception as exc:
        logger.error("Retention agent failed (%s)", type(exc).__name__)
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Retention agent is temporarily unavailable.",
        ) from exc


@router.post("/inventory/monitor/{clinic_id}")
async def trigger_inventory_agent(
    clinic_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_dentist),
):
    """Trigger the draft-only Inventory & Supply Chain Auto-Pilot Agent."""
    if clinic_id != current_user.clinic_id:
        raise HTTPException(status_code=403, detail="Clinic context mismatch")
    try:
        result = await inventory_agent.monitor_and_order(db, clinic_id)
        if not result:
            return {
                "status": "Skipped",
                "agent": "InventoryAutoPilot",
                "packet": {"message": "All inventory levels are above safety thresholds."},
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        persist_audit_event(
            db,
            actor_id=current_user.id,
            clinic_id=clinic_id,
            action="agent.inventory.po_drafted",
            entity_type="purchase_order",
            entity_id=result.id,
        )
        return {
            "status": "Drafted",
            "agent": "InventoryAutoPilot",
            "packet": {
                "po_id": result.id,
                "message": "Draft purchase order created; no supplier order was submitted.",
                "supplier": result.supplier_name,
                "total_cost": float(result.total_cost),
                "items": result.items_json,
            },
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    except Exception as exc:
        logger.error("Inventory agent failed (%s)", type(exc).__name__)
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Inventory agent is temporarily unavailable.",
        ) from exc


@router.post("/audit/check/{clinic_id}/{treatment_plan_id}")
async def trigger_audit_agent(
    clinic_id: int,
    treatment_plan_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_dentist),
):
    """Trigger the Chair-Side Clinical Audit & Compliance Guardrail Agent."""
    if clinic_id != current_user.clinic_id:
        raise HTTPException(status_code=403, detail="Clinic context mismatch")
    try:
        result = await audit_agent.run_safety_check(db, clinic_id, treatment_plan_id)
        if not result:
            return {
                "status": "Failed",
                "agent": "ClinicalAuditGuardrail",
                "packet": {"error": "Treatment plan not found for this clinic."},
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        persist_audit_event(
            db,
            actor_id=current_user.id,
            clinic_id=clinic_id,
            action="agent.clinical_audit.completed",
            entity_type="clinical_audit",
            entity_id=result.id,
            metadata={"treatment_plan_id": treatment_plan_id, "safety_status": result.safety_status},
        )
        return {
            "status": "Review Required",
            "agent": "ClinicalAuditGuardrail",
            "packet": {
                "audit_id": result.id,
                "safety_status": result.safety_status,
                "notes": result.audit_notes,
                "clinician_review_required": True,
            },
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    except Exception as exc:
        logger.error("Audit agent failed (%s)", type(exc).__name__)
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Clinical audit agent is temporarily unavailable.",
        ) from exc
