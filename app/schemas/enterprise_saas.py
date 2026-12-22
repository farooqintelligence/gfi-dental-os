"""Pydantic schemas for Enterprise SaaS tenant isolation, contracts, and compliance."""
from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field, ConfigDict


class EnterpriseContractCreate(BaseModel):
    contract_title: str = Field(..., min_length=2, max_length=255, description="Contract or SLA title")
    sla_terms: Optional[str] = Field(default=None, description="Detailed SLA clauses, uptime guarantees, and support tiers")
    status: Optional[str] = Field(default="Active", description="Contract lifecycle status")


class EnterpriseContractResponse(BaseModel):
    id: int
    tenant_id: int
    contract_title: str
    sla_terms: Optional[str]
    status: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class RegionalComplianceFlags(BaseModel):
    framework: str
    hipaa_covered_entity: Optional[bool]
    dpdp_digital_data_fiduciary: Optional[bool]
    data_residency_jurisdiction: str
    encryption_at_rest: Optional[bool]
    encryption_in_transit: Optional[bool]
    audit_logging_enforced: Optional[bool]
    baa_executed: Optional[bool]
    compliance_status: str
    assessed_at: datetime


class TenantEnterpriseCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=255, description="Enterprise DSO or Clinic Organization Name")
    region: str = Field(..., min_length=2, max_length=100, description="Geographical operation region, e.g. US, IN, EU, APAC")
    compliance_framework: Optional[str] = Field(default="HIPAA_DPDP", description="Default compliance standard")
    initial_contract: Optional[EnterpriseContractCreate] = Field(
        default=None,
        description="Optional initial enterprise service level contract"
    )


class TenantEnterpriseResponse(BaseModel):
    id: int
    name: str
    region: str
    compliance_framework: str
    created_at: datetime
    contracts: List[EnterpriseContractResponse] = []
    compliance_verification: RegionalComplianceFlags

    model_config = ConfigDict(from_attributes=True)

