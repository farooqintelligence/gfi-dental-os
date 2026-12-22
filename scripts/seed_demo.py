from datetime import datetime, timedelta
from pathlib import Path
import os
import re
import secrets

Path("data").mkdir(exist_ok=True)

from app.core.config import demo_mode_enabled
from app.core.database import Base, SessionLocal, engine
from app.models import models
from app.models.models import (
    Appointment,
    AuditLog,
    Clinic,
    Patient,
    TreatmentPlan,
    User,
    VerificationStatus,
)
from app.core.security import get_password_hash
from app.services.audit_log import record_audit_event


DEMO_EMAIL = "demo@gfi.app"


def _demo_password() -> str:
    password = os.environ.get("GFI_DEMO_PASSWORD", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", password):
        raise RuntimeError(
            "A valid local GFI_DEMO_PASSWORD is required. Run npm run seed to generate one."
        )
    return password


def seed_demo_data() -> None:
    if not demo_mode_enabled():
        raise RuntimeError("Set DEMO_MODE=true before seeding local demo data.")
    demo_password = _demo_password()

    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == DEMO_EMAIL).first()
        if user is None:
            clinic = Clinic(
                name="GFI Local Demo Clinic",
                license_number="GFI-DEMO-0001",
                issuing_council="DEMO",
                verification_status=VerificationStatus.VERIFIED,
                subscription_status="active",
            )
            db.add(clinic)
            db.flush()
            user = User(
                clinic_id=clinic.id,
                email=DEMO_EMAIL,
                full_name="GFI Demo Reviewer",
                hashed_password=get_password_hash(demo_password),
                role="READ_ONLY_DEMO",
                verification_status=VerificationStatus.VERIFIED,
            )
            db.add(user)
            db.flush()
            record_audit_event(
                db,
                actor_id=user.id,
                clinic_id=clinic.id,
                action="demo.tenant.seeded",
                entity_type="clinic",
                entity_id=clinic.id,
                metadata={"mode": "local", "read_only": True},
            )
        else:
            clinic = db.query(Clinic).filter(Clinic.id == user.clinic_id).one()
            user.hashed_password = get_password_hash(demo_password)
            user.role = "READ_ONLY_DEMO"
            user.verification_status = VerificationStatus.VERIFIED

        for email, full_name, role in (
            ("demo-admin@gfi.app", "Demo Tenant Administrator", "TENANT_ADMIN"),
            ("demo-staff@gfi.app", "Demo Clinic Staff", "STAFF"),
        ):
            if db.query(User).filter(User.email == email).first() is None:
                db.add(
                    User(
                        clinic_id=clinic.id,
                        email=email,
                        full_name=full_name,
                        hashed_password=get_password_hash(secrets.token_urlsafe(32)),
                        role=role,
                        verification_status=VerificationStatus.VERIFIED,
                    )
                )

        patient_data = [
            ("Morgan Sample", "DEMO-555-0101", 34),
            ("Taylor Example", "DEMO-555-0102", 47),
        ]
        patients: list[Patient] = []
        for name, phone, age in patient_data:
            patient = (
                db.query(Patient)
                .filter(Patient.clinic_id == clinic.id, Patient.phone == phone)
                .first()
            )
            if patient is None:
                patient = Patient(
                    clinic_id=clinic.id,
                    name=name,
                    age=age,
                    gender="Not specified",
                    phone=phone,
                    medical_history="Synthetic demo record; not a real patient.",
                )
                db.add(patient)
                db.flush()
            patients.append(patient)

        now = datetime.now().replace(microsecond=0)
        if not db.query(Appointment).filter(
            Appointment.clinic_id == clinic.id,
            Appointment.patient_id == patients[0].id,
            Appointment.notes == "Synthetic local demo appointment",
        ).first():
            db.add(
                Appointment(
                    clinic_id=clinic.id,
                    patient_id=patients[0].id,
                    doctor_name="Demo Dentist",
                    appointment_time=now + timedelta(days=1),
                    status="Scheduled",
                    notes="Synthetic local demo appointment",
                )
            )

        if not db.query(TreatmentPlan).filter(
            TreatmentPlan.clinic_id == clinic.id,
            TreatmentPlan.patient_id == patients[0].id,
            TreatmentPlan.procedure_name == "Demo preventive review",
        ).first():
            db.add(
                TreatmentPlan(
                    clinic_id=clinic.id,
                    patient_id=patients[0].id,
                    diagnosis="Demo-only sample entry for interface review",
                    procedure_name="Demo preventive review",
                    cost=0.0,
                    status="Proposed",
                )
            )

        if not db.query(AuditLog).filter(
            AuditLog.clinic_id == clinic.id,
            AuditLog.action == "demo.sample_records.seeded",
        ).first():
            record_audit_event(
                db,
                actor_id=user.id,
                clinic_id=clinic.id,
                action="demo.sample_records.seeded",
                entity_type="demo_data",
                metadata={"patient_count": len(patients)},
            )

        db.commit()
    print("Seeded local demo tenant. Demo credentials were not printed.")


if __name__ == "__main__":
    seed_demo_data()
