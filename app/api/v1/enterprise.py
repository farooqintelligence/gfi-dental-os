"""Enterprise SaaS Management APIRouter.

Enforces multi-tenant isolation, regional compliance verification (HIPAA / DPDP),
and enterprise contract tracking.
"""
from datetime import datetime, timezone
from typing import List
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import bind_enterprise_admin, get_db
from app.models.enterprise_saas import TenantEnterprise, EnterpriseContract
from app.schemas.enterprise_saas import (
    TenantEnterpriseCreate,
    TenantEnterpriseResponse,
    EnterpriseContractCreate,
    EnterpriseContractResponse,
    RegionalComplianceFlags,
)
from app.api.v1.deps import verify_active_clinic_user
from app.models.models import User
from app.services.audit_log import record_audit_event

router = APIRouter(
    prefix="/api/v1/enterprise",
    tags=["Enterprise SaaS Management"],
)


def evaluate_compliance_flags(region: str, framework: str) -> RegionalComplianceFlags:
    """Return unassessed fields; region and framework alone cannot establish compliance."""
    return RegionalComplianceFlags(
        framework=framework,
        hipaa_covered_entity=None,
        dpdp_digital_data_fiduciary=None,
        data_residency_jurisdiction=f"Unverified region: {region.strip()}",
        encryption_at_rest=None,
        encryption_in_transit=None,
        audit_logging_enforced=None,
        baa_executed=None,
        compliance_status="NOT_ASSESSED",
        assessed_at=datetime.now(timezone.utc),
    )


def require_enterprise_admin(
    current_user: User = Depends(verify_active_clinic_user),
    db: Session = Depends(get_db),
) -> User:
    if current_user.role != "SUPER_ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super-admin access is required for enterprise tenant records.",
        )
    bind_enterprise_admin(db)
    return current_user


@router.post(
    "/tenants",
    response_model=TenantEnterpriseResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new Enterprise Tenant",
    description="Registers an enterprise DSO or clinic group, provisions SLA contracts, and evaluates compliance flags.",
)
def register_tenant(
    tenant_in: TenantEnterpriseCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_enterprise_admin),
):
    # Check if a tenant with the same name already exists
    existing = db.query(TenantEnterprise).filter(TenantEnterprise.name == tenant_in.name).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"An enterprise tenant with name '{tenant_in.name}' already exists (ID: {existing.id}).",
        )

    # Create new TenantEnterprise record
    tenant_obj = TenantEnterprise(
        name=tenant_in.name,
        region=tenant_in.region,
        compliance_framework=tenant_in.compliance_framework or "HIPAA_DPDP",
        created_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(tenant_obj)
    db.flush()  # Flush to populate tenant_obj.id

    # Create initial contract if specified
    if tenant_in.initial_contract:
        contract_obj = EnterpriseContract(
            tenant_id=tenant_obj.id,
            contract_title=tenant_in.initial_contract.contract_title,
            sla_terms=tenant_in.initial_contract.sla_terms,
            status=tenant_in.initial_contract.status or "Active",
            created_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        db.add(contract_obj)

    record_audit_event(
        db,
        actor_id=current_user.id,
        clinic_id=current_user.clinic_id,
        action="enterprise.tenant.created",
        entity_type="tenant_enterprise",
        entity_id=tenant_obj.id,
        metadata={"region": tenant_obj.region, "framework": tenant_obj.compliance_framework},
    )
    db.commit()
    db.refresh(tenant_obj)

    # Evaluate regional compliance flags
    compliance_flags = evaluate_compliance_flags(
        region=tenant_obj.region,
        framework=tenant_obj.compliance_framework,
    )

    return TenantEnterpriseResponse(
        id=tenant_obj.id,
        name=tenant_obj.name,
        region=tenant_obj.region,
        compliance_framework=tenant_obj.compliance_framework,
        created_at=tenant_obj.created_at,
        contracts=tenant_obj.contracts,
        compliance_verification=compliance_flags,
    )


@router.get(
    "/tenants",
    response_model=List[TenantEnterpriseResponse],
    summary="List Enterprise Tenants",
    description="Lists all registered enterprise DSO tenants with their active contracts and compliance postures.",
)
def list_tenants(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_enterprise_admin),
):
    tenants = db.query(TenantEnterprise).offset(skip).limit(limit).all()
    results = []
    for t in tenants:
        compliance = evaluate_compliance_flags(t.region, t.compliance_framework)
        results.append(
            TenantEnterpriseResponse(
                id=t.id,
                name=t.name,
                region=t.region,
                compliance_framework=t.compliance_framework,
                created_at=t.created_at,
                contracts=t.contracts,
                compliance_verification=compliance,
            )
        )
    return results


@router.get(
    "/tenants/{tenant_id}",
    response_model=TenantEnterpriseResponse,
    summary="Get Enterprise Tenant by ID",
)
def get_tenant(
    tenant_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_enterprise_admin),
):
    tenant_obj = db.query(TenantEnterprise).filter(TenantEnterprise.id == tenant_id).first()
    if not tenant_obj:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Enterprise tenant with ID {tenant_id} not found.",
        )

    compliance = evaluate_compliance_flags(tenant_obj.region, tenant_obj.compliance_framework)
    return TenantEnterpriseResponse(
        id=tenant_obj.id,
        name=tenant_obj.name,
        region=tenant_obj.region,
        compliance_framework=tenant_obj.compliance_framework,
        created_at=tenant_obj.created_at,
        contracts=tenant_obj.contracts,
        compliance_verification=compliance,
    )


@router.post(
    "/tenants/{tenant_id}/contracts",
    response_model=EnterpriseContractResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add Contract to Enterprise Tenant",
)
def add_contract(
    tenant_id: int,
    contract_in: EnterpriseContractCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_enterprise_admin),
):
    tenant_obj = db.query(TenantEnterprise).filter(TenantEnterprise.id == tenant_id).first()
    if not tenant_obj:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Enterprise tenant with ID {tenant_id} not found.",
        )

    contract_obj = EnterpriseContract(
        tenant_id=tenant_id,
        contract_title=contract_in.contract_title,
        sla_terms=contract_in.sla_terms,
        status=contract_in.status or "Active",
        created_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(contract_obj)
    db.flush()
    record_audit_event(
        db,
        actor_id=current_user.id,
        clinic_id=current_user.clinic_id,
        action="enterprise.contract.created",
        entity_type="enterprise_contract",
        entity_id=contract_obj.id,
        metadata={"tenant_id": tenant_id, "status": contract_obj.status},
    )
    db.commit()
    db.refresh(contract_obj)
    return contract_obj

