"""Live deployment script for GFI Dental OS Enterprise SaaS models on Supabase PostgreSQL."""
import os
import sys
from pathlib import Path

# Ensure repo root is on sys.path
repo_root = Path(__file__).resolve().parent
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from sqlalchemy import inspect, text
from app.core.database import engine, Base, SessionLocal
from app.models.enterprise_saas import TenantEnterprise, EnterpriseContract
from app.api.v1.enterprise import evaluate_compliance_flags


def deploy():
    print(f"Connecting to database via engine: {engine.url.render_as_string(hide_password=True)}")
    
    # Verify live connection
    with engine.connect() as conn:
        db_version = conn.execute(text("SELECT version();")).scalar()
        print(f"[OK] Live PostgreSQL connection established!\nVersion: {db_version}\n")

    # Create tables live
    print("Executing Base.metadata.create_all(bind=engine)...")
    Base.metadata.create_all(bind=engine)
    print("[OK] create_all executed successfully.\n")

    # Inspect created tables in Supabase
    inspector = inspect(engine)
    tables = inspector.get_table_names()
    print(f"Total tables detected in Supabase public schema: {len(tables)}")
    
    for target in ["tenant_enterprises", "enterprise_contracts"]:
        if target in tables:
            print(f"\n Table '{target}' deployed successfully!")
            columns = inspector.get_columns(target)
            for col in columns:
                print(f"   - {col['name']}: {col['type']} (nullable={col['nullable']})")
            
            fks = inspector.get_foreign_keys(target)
            for fk in fks:
                print(f"   - FK: {fk['constrained_columns']} -> {fk['referred_table']}.{fk['referred_columns']}")
        else:
            print(f" [ERROR] Table '{target}' NOT found in public schema!")
            sys.exit(1)

    # Verification: Seed/Verify an Enterprise Tenant Record
    session = SessionLocal()
    try:
        tenant_name = "Heartland Dental Enterprise Partner"
        tenant = session.query(TenantEnterprise).filter_by(name=tenant_name).first()
        if not tenant:
            print(f"\nSeeding enterprise tenant: '{tenant_name}'...")
            tenant = TenantEnterprise(
                name=tenant_name,
                region="US-East",
                compliance_framework="HIPAA_DPDP",
            )
            session.add(tenant)
            session.flush()

            contract = EnterpriseContract(
                tenant_id=tenant.id,
                contract_title="Heartland Dental Master Services Agreement & SLA",
                sla_terms="99.99% Uptime, Tier-1 15-minute response SLA, HIPAA BAA Signed",
                status="Active",
            )
            session.add(contract)
            session.commit()
            session.refresh(tenant)
            print(f"[OK] Seeded Enterprise Tenant ID: {tenant.id} with Contract ID: {contract.id}")
        else:
            print(f"\n[OK] Enterprise Tenant '{tenant_name}' already exists with ID: {tenant.id}")

        # Test compliance evaluation
        compliance = evaluate_compliance_flags(tenant.region, tenant.compliance_framework)
        print(f"\n[OK] Compliance Posture for Tenant:")
        print(f"   - Status: {compliance.compliance_status}")
        print(f"   - Framework: {compliance.framework}")
        print(f"   - HIPAA Covered: {compliance.hipaa_covered_entity}")
        print(f"   - DPDP Fiduciary: {compliance.dpdp_digital_data_fiduciary}")
        print(f"   - Jurisdiction: {compliance.data_residency_jurisdiction}")
        print(f"   - BAA Executed: {compliance.baa_executed}")
    finally:
        session.close()

    print("\n Enterprise Multi-Tenant Models & Tables successfully verified and deployed live!")


if __name__ == "__main__":
    deploy()

