"""ECAH Multi-Agent Mesh FastAPI Router.

Provides endpoints for autonomous multi-agent coordination:
- Emergency dental triage scoring
- US HIPAA & India DPDP compliance audit
- Multi-agent coordinated mesh workflows
"""
import logging
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.services.ai_service import GeminiServiceError
from app.services.ecah_service import ecah_mesh
from app.api.v1.deps import verify_active_dentist
from app.models.models import User
from app.core.config import demo_mode_enabled

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/api/v1/ecah",
    tags=["ECAH Multi-Agent Mesh"],
)


class ECAHRequest(BaseModel):
    workflow_type: str = Field(
        ...,
        description="Type of mesh workflow to execute: 'emergency_triage', 'compliance_audit', or 'full_mesh'",
        examples=["emergency_triage", "compliance_audit", "full_mesh"],
    )
    payload: str = Field(
        ...,
        min_length=1,
        max_length=20000,
        description="Clinical symptoms narrative or clinical encounter notes for evaluation",
        examples=["Patient reports throbbing pain in lower right molar with swelling spreading to jaw."],
    )


class ECAHResponse(BaseModel):
    status: str
    workflow_type: str
    model: str
    execution_timestamp: str
    result: Dict[str, Any]
    error: Optional[str] = None


@router.post(
    "/execute",
    response_model=ECAHResponse,
    status_code=status.HTTP_200_OK,
    summary="Execute ECAH Multi-Agent Mesh Workflow",
    description="Dispatches clinical payload across Gemini 2.5 Flash powered triage and compliance audit agents.",
)
async def execute_mesh(
    request: ECAHRequest,
    current_user: User = Depends(verify_active_dentist),
):
    try:
        output = await ecah_mesh.execute_mesh_workflow(
            workflow_type=request.workflow_type,
            payload=request.payload,
        )
    except GeminiServiceError as exc:
        logger.warning("ECAH mesh request failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ECAH AI service is unavailable; verify egress and provider configuration.",
        ) from exc

    if output.get("status") == "unrecognized_workflow_type":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=output.get("error", "Invalid workflow_type specified."),
        )

    return ECAHResponse(
        status=output.get("status", "success"),
        workflow_type=output.get("workflow_type", request.workflow_type),
        model=output.get("model", ecah_mesh.model),
        execution_timestamp=output.get("execution_timestamp", ""),
        result=output.get("result", {}),
        error=output.get("error"),
    )


@router.post(
    "/triage",
    summary="Execute Emergency Triage Agent",
    description="Direct endpoint for evaluating acute dental emergencies and urgency levels.",
)
async def emergency_triage(
    symptoms: str,
    current_user: User = Depends(verify_active_dentist),
):
    try:
        return await ecah_mesh.run_emergency_triage_agent(symptoms)
    except GeminiServiceError as exc:
        logger.warning("ECAH triage request failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ECAH AI service is unavailable; verify egress and provider configuration.",
        ) from exc


@router.post(
    "/audit",
    summary="Execute Statutory Compliance Audit Agent",
    description="Direct endpoint for scanning clinical notes for HIPAA §164.312 and DPDP Act 2023 compliance.",
)
async def compliance_audit(
    clinical_notes: str,
    current_user: User = Depends(verify_active_dentist),
):
    try:
        return await ecah_mesh.run_compliance_audit_agent(clinical_notes)
    except GeminiServiceError as exc:
        logger.warning("ECAH audit request failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ECAH AI service is unavailable; verify egress and provider configuration.",
        ) from exc


@router.get(
    "/status",
    summary="ECAH Mesh Status & Diagnostics",
    description="Inspects active model, Gemini GenAI client initialization, and agent capabilities.",
)
def get_mesh_status():
    live_client_connected = ecah_mesh.client is not None
    demo_mode = demo_mode_enabled()
    return {
        "service": "ECAH Multi-Agent Mesh",
        "model": ecah_mesh.model,
        "live_genai_client_connected": live_client_connected,
        "mode": "demo" if demo_mode else "live" if live_client_connected else "fallback",
        "agents": [
            "emergency_triage_agent (Severity 0-100, Red/Yellow/Green triage)",
            "compliance_audit_agent (US HIPAA §164.312 & India DPDP Act 2023 §8-9)",
        ],
        "status": "configured" if live_client_connected and not demo_mode else "simulated",
    }

