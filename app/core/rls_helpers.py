"""Narrow PostgreSQL SECURITY DEFINER helpers for pre-auth and SUPER_ADMIN paths.

Each function returns ``None`` (or ``False`` for anonymous audit insert) on
non-PostgreSQL backends such as local SQLite so callers use standard ORM queries.
"""

from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session


def is_postgres_session(db: Session) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


def _validate_positive_id(value: int, field_name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field_name} must be a positive integer")


def email_exists_postgres(db: Session, email: str) -> bool | None:
    if not is_postgres_session(db):
        return None
    return bool(
        db.execute(
            text("SELECT public.rls_email_exists(:email)"),
            {"email": email},
        ).scalar_one()
    )


def clinic_license_exists_postgres(db: Session, license_number: str) -> bool | None:
    if not is_postgres_session(db):
        return None
    return bool(
        db.execute(
            text("SELECT public.rls_clinic_license_exists(:license_number)"),
            {"license_number": license_number},
        ).scalar_one()
    )


def allocate_clinic_id_postgres(db: Session) -> int | None:
    if not is_postgres_session(db):
        return None
    seq_name = db.execute(
        text("SELECT pg_get_serial_sequence('public.clinics', 'id')")
    ).scalar_one_or_none()
    if not seq_name:
        raise RuntimeError("Could not resolve sequence for public.clinics.id")
    value = db.execute(
        text("SELECT nextval(CAST(:seq_name AS regclass))"),
        {"seq_name": seq_name},
    ).scalar_one()
    return int(value)


def lookup_clinic_id_by_user_email_postgres(db: Session, email: str) -> int | None:
    if not is_postgres_session(db):
        return None
    value = db.execute(
        text("SELECT public.rls_lookup_clinic_id_by_user_email(:email)"),
        {"email": email},
    ).scalar_one_or_none()
    return int(value) if value is not None else None


def lookup_clinic_id_by_refresh_jti_postgres(db: Session, jti: str) -> int | None:
    if not is_postgres_session(db):
        return None
    value = db.execute(
        text("SELECT public.rls_lookup_clinic_id_by_refresh_jti(:jti)"),
        {"jti": jti},
    ).scalar_one_or_none()
    return int(value) if value is not None else None


def lookup_active_clinic_id_by_mobile_postgres(db: Session, mobile: str) -> int | None:
    if not is_postgres_session(db):
        return None
    value = db.execute(
        text("SELECT public.rls_lookup_active_clinic_id_by_mobile(:mobile)"),
        {"mobile": mobile},
    ).scalar_one_or_none()
    return int(value) if value is not None else None


def lookup_clinic_id_by_user_id_postgres(db: Session, user_id: int) -> int | None:
    _validate_positive_id(user_id, "user_id")
    if not is_postgres_session(db):
        return None
    value = db.execute(
        text("SELECT public.rls_lookup_clinic_id_by_user_id(:user_id)"),
        {"user_id": user_id},
    ).scalar_one_or_none()
    return int(value) if value is not None else None


def insert_anonymous_security_audit_postgres(
    db: Session,
    *,
    event_type: str,
    ip_address: str,
) -> bool:
    if not is_postgres_session(db):
        return False
    db.execute(
        text("SELECT public.rls_insert_anonymous_security_audit(:event_type, :ip_address)"),
        {"event_type": event_type, "ip_address": ip_address},
    )
    return True


def list_license_review_accounts_postgres(
    db: Session,
    *,
    status_value: str,
    skip: int,
    limit: int,
) -> list[dict[str, Any]] | None:
    if not is_postgres_session(db):
        return None
    rows = db.execute(
        text(
            "SELECT user_id, clinic_id, email, full_name, clinic_name, "
            "license_number, issuing_council, user_status, clinic_status, "
            "license_certificate_path, created_at "
            "FROM public.rls_list_license_review_accounts(:status_value, :skip, :limit)"
        ),
        {"status_value": status_value, "skip": skip, "limit": limit},
    ).mappings().all()
    return [dict(row) for row in rows]


def list_license_review_audit_postgres(
    db: Session,
    *,
    limit: int,
) -> list[dict[str, Any]] | None:
    if not is_postgres_session(db):
        return None
    rows = db.execute(
        text(
            "SELECT id, user_id, clinic_id, reviewer_id, previous_status, "
            "new_status, review_reason, ip_address, created_at "
            "FROM public.rls_list_license_review_audit(:limit)"
        ),
        {"limit": limit},
    ).mappings().all()
    return [dict(row) for row in rows]
