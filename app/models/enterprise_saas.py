"""Enterprise SaaS multi-tenant isolation and compliance data models."""
from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Text
from sqlalchemy.orm import relationship

from app.core.database import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class TenantEnterprise(Base):
    __tablename__ = "tenant_enterprises"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False, unique=True, index=True)
    region = Column(String(100), nullable=False)
    compliance_framework = Column(String(100), nullable=False, default="HIPAA_DPDP")
    created_at = Column(DateTime, default=_utc_now, nullable=False)

    contracts = relationship(
        "EnterpriseContract",
        back_populates="tenant",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<TenantEnterprise(id={self.id}, name='{self.name}', region='{self.region}', framework='{self.compliance_framework}')>"


class EnterpriseContract(Base):
    __tablename__ = "enterprise_contracts"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(
        Integer,
        ForeignKey("tenant_enterprises.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    contract_title = Column(String(255), nullable=False)
    sla_terms = Column(Text, nullable=True)
    status = Column(String(50), nullable=False, default="Active", index=True)
    created_at = Column(DateTime, default=_utc_now, nullable=False)

    tenant = relationship("TenantEnterprise", back_populates="contracts")

    def __repr__(self) -> str:
        return f"<EnterpriseContract(id={self.id}, tenant_id={self.tenant_id}, title='{self.contract_title}', status='{self.status}')>"

