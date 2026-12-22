"""
Agents API Router — Production-grade with structured error handling and logging.

All 4 monopoly agent endpoints: Insurance Pre-Auth, Patient Retention,
Inventory Auto-Pilot, and Chair-Side Safety Audit.
"""
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.api.v1.deps import verify_active_dentist
from app.models.models import User
from app.agents.insurance_agent import InsurancePreAuthAgent
from app.agents.retention_agent import RetentionAgent
from app.agents.inventory_agent import InventoryAgent
from app.agents.audit_agent import ClinicalAuditAgent

logger = logging.getLogger("gfi.agents")

router = APIRouter(prefix="/agents", tags=["Agents"])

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
    if clinic_id != current_user.clinic_id:
        raise HTTPException(status_code=403, detail="Clinic context mismatch")
    """Trigger the Autonomous Insurance & Pre-Authorization Agent."""
    try:
        result = await insurance_agent.process_treatment_plan(db, clinic_id, treatment_plan_id)
        if not result:
            return {
                "status": "Failed",
                "agent": "InsurancePreAuth",
                "packet": {"error": "Treatment plan not found for this clinic."},
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        return {
            "status": "Drafted",
            "agent": "InsurancePreAuth",
            "packet": {
                "claim_id": result.id,
                "claim_status": result.status,
                "packet_data": result.packet_data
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
    if clinic_id != current_user.clinic_id:
        raise HTTPException(status_code=403, detail="Clinic context mismatch")
    """Trigger the Predictive Patient Retention & Reactivation Agent."""
    try:
        results = await retention_agent.scan_and_trigger_recalls(db, clinic_id)
        return {
            "status": "Drafted",
            "agent": "PatientRetention",
            "packet": {
                "campaigns_created": len(results),
                "messages_sent": 0,
                "details": [{"id": c.id, "reason": c.trigger_reason} for c in results]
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
    if clinic_id != current_user.clinic_id:
        raise HTTPException(status_code=403, detail="Clinic context mismatch")
    """Trigger the Inventory & Supply Chain Auto-Pilot Agent."""
    try:
        result = await inventory_agent.monitor_and_order(db, clinic_id)
        if not result:
            return {
                "status": "Skipped",
                "agent": "InventoryAutoPilot",
                "packet": {"message": "All inventory levels are above safety thresholds."},
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        return {
            "status": "Drafted",
            "agent": "InventoryAutoPilot",
            "packet": {
                "po_id": result.id,
                "message": "Draft purchase order created; no supplier order was submitted.",
                "supplier": result.supplier_name,
                "total_cost": float(result.total_cost),
                "items": result.items_json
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
    if clinic_id != current_user.clinic_id:
        raise HTTPException(status_code=403, detail="Clinic context mismatch")
    """Trigger the Chair-Side Clinical Audit & Compliance Guardrail Agent (synchronous)."""
    try:
        result = await audit_agent.run_safety_check(db, clinic_id, treatment_plan_id)
        if not result:
            return {
                "status": "Failed",
                "agent": "ClinicalAuditGuardrail",
                "packet": {"error": "Treatment plan not found for this clinic."},
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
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
