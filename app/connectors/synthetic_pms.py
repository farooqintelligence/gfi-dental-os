"""Deterministic synthetic Dental PMS adapter for M2 contract and sync validation."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.connectors.base import (
    BaseConnector,
    CanonicalAppointment,
    CanonicalPatient,
    ConnectionTestResult,
    ConnectorError,
    ConnectorManifest,
    EntityCapability,
    validate_auth_ref,
)


_SIMULATED_ERRORS: dict[str, tuple[str, str, bool]] = {
    "auth_failed": ("AUTH_REJECTED", "External PMS rejected credential reference", False),
    "rate_limited": ("RATE_LIMITED", "External PMS rate limit exceeded", True),
    "timeout": ("UPSTREAM_TIMEOUT", "External PMS request timed out; reconcile before retry", True),
    "upstream_500": ("UPSTREAM_UNAVAILABLE", "External PMS returned HTTP 503", True),
}


def _parse_iso_utc(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


class SyntheticPMSConnector(BaseConnector):
    """Vendor-independent synthetic Dental PMS adapter with repeatable sync datasets."""

    PROVIDER = "synthetic_pms"
    MAPPING_VERSION = "1.0.0"

    def manifest(self) -> ConnectorManifest:
        return ConnectorManifest(
            provider=self.PROVIDER,
            display_name="Synthetic Dental PMS (Reference Adapter)",
            category="dental_pms",
            mapping_version=self.MAPPING_VERSION,
            auth_methods=("synthetic_ref", "vault_secret_ref", "env_secret_ref"),
            capabilities=(
                EntityCapability(
                    entity_type="patient",
                    read=True,
                    write=False,
                    search=True,
                    status_check=True,
                    webhook=False,
                    bulk=True,
                ),
                EntityCapability(
                    entity_type="appointment",
                    read=True,
                    write=False,
                    search=True,
                    status_check=True,
                    webhook=False,
                    bulk=True,
                ),
            ),
            description=(
                "Deterministic synthetic dental PMS adapter for validating canonical mapping, "
                "provenance tracking, conflict detection, and repeatable synchronization."
            ),
        )

    def _raise_if_simulated_failure(self, config: dict[str, Any]) -> None:
        mode = str(config.get("simulate_failure") or "").strip().lower()
        if not mode:
            return
        if mode in _SIMULATED_ERRORS:
            code, msg, retriable = _SIMULATED_ERRORS[mode]
            raise ConnectorError(msg, error_code=code, retriable=retriable)
        raise ConnectorError(
            f"Simulated connector failure: {mode}",
            error_code="CONNECTOR_ERROR",
            retriable=False,
        )

    def test_connection(
        self,
        *,
        auth_ref: str,
        source_clinic_id: str,
        config: dict[str, Any],
    ) -> ConnectionTestResult:
        try:
            validate_auth_ref(auth_ref)
            if not source_clinic_id.strip():
                raise ConnectorError(
                    "source_clinic_id is required",
                    error_code="INVALID_CONFIG",
                    retriable=False,
                )
            self._raise_if_simulated_failure(config)
        except (ValueError, ConnectorError) as exc:
            code = exc.error_code if isinstance(exc, ConnectorError) else "INVALID_AUTH_REF"
            return ConnectionTestResult(
                ok=False,
                latency_ms=8,
                message=str(exc),
                error_code=code,
            )

        return ConnectionTestResult(
            ok=True,
            latency_ms=12,
            message=f"Connected to synthetic PMS clinic '{source_clinic_id}'",
            error_code=None,
        )

    def fetch_patients(
        self,
        *,
        auth_ref: str,
        source_clinic_id: str,
        config: dict[str, Any],
    ) -> list[CanonicalPatient]:
        validate_auth_ref(auth_ref)
        self._raise_if_simulated_failure(config)

        custom = config.get("patients_override")
        if isinstance(custom, list):
            return [
                CanonicalPatient(
                    external_id=str(item["external_id"]),
                    source_clinic_id=source_clinic_id,
                    source_version=str(item.get("source_version", "v1")),
                    name=str(item["name"]),
                    age=int(item["age"]),
                    gender=str(item["gender"]),
                    phone=str(item["phone"]),
                    medical_history=item.get("medical_history"),
                )
                for item in custom
            ]

        version = str(config.get("dataset_version", "v1")).strip().lower()
        prefix = source_clinic_id.strip()
        if version == "v2":
            return [
                CanonicalPatient(
                    external_id=f"{prefix}-PAT-001",
                    source_clinic_id=prefix,
                    source_version="v2",
                    name="Aarav Sharma",
                    age=35,
                    gender="Male",
                    phone="+971500001001",
                    medical_history="Penicillin allergy; updated in PMS v2",
                ),
                CanonicalPatient(
                    external_id=f"{prefix}-PAT-002",
                    source_clinic_id=prefix,
                    source_version="v2",
                    name="Meera Nair",
                    age=29,
                    gender="Female",
                    phone="+971500001002",
                    medical_history="No known allergies",
                ),
                CanonicalPatient(
                    external_id=f"{prefix}-PAT-003",
                    source_clinic_id=prefix,
                    source_version="v2",
                    name="Zayd Al Mansoori",
                    age=42,
                    gender="Male",
                    phone="+971500001003",
                    medical_history="Hypertension controlled",
                ),
            ]

        return [
            CanonicalPatient(
                external_id=f"{prefix}-PAT-001",
                source_clinic_id=prefix,
                source_version="v1",
                name="Aarav Sharma",
                age=34,
                gender="Male",
                phone="+971500001001",
                medical_history="Penicillin allergy",
            ),
            CanonicalPatient(
                external_id=f"{prefix}-PAT-002",
                source_clinic_id=prefix,
                source_version="v1",
                name="Meera Nair",
                age=29,
                gender="Female",
                phone="+971500001002",
                medical_history="No known allergies",
            ),
        ]

    def fetch_appointments(
        self,
        *,
        auth_ref: str,
        source_clinic_id: str,
        config: dict[str, Any],
    ) -> list[CanonicalAppointment]:
        validate_auth_ref(auth_ref)
        self._raise_if_simulated_failure(config)

        custom = config.get("appointments_override")
        if isinstance(custom, list):
            return [
                CanonicalAppointment(
                    external_id=str(item["external_id"]),
                    patient_external_id=str(item["patient_external_id"]),
                    source_clinic_id=source_clinic_id,
                    source_version=str(item.get("source_version", "v1")),
                    doctor_name=str(item["doctor_name"]),
                    appointment_time=_parse_iso_utc(str(item["appointment_time"])),
                    status=str(item["status"]),
                    notes=item.get("notes"),
                )
                for item in custom
            ]

        version = str(config.get("dataset_version", "v1")).strip().lower()
        prefix = source_clinic_id.strip()
        if version == "v2":
            return [
                CanonicalAppointment(
                    external_id=f"{prefix}-APT-101",
                    patient_external_id=f"{prefix}-PAT-001",
                    source_clinic_id=prefix,
                    source_version="v2",
                    doctor_name="Dr. Nadia Hassan",
                    appointment_time=datetime(2026, 12, 28, 9, 30, 0),
                    status="Confirmed",
                    notes="Crown prep confirmed via PMS v2",
                ),
                CanonicalAppointment(
                    external_id=f"{prefix}-APT-102",
                    patient_external_id=f"{prefix}-PAT-002",
                    source_clinic_id=prefix,
                    source_version="v2",
                    doctor_name="Dr. Rohan Verma",
                    appointment_time=datetime(2026, 12, 28, 11, 0, 0),
                    status="Cancelled",
                    notes="Patient rescheduled; open chair slot",
                ),
            ]

        return [
            CanonicalAppointment(
                external_id=f"{prefix}-APT-101",
                patient_external_id=f"{prefix}-PAT-001",
                source_clinic_id=prefix,
                source_version="v1",
                doctor_name="Dr. Nadia Hassan",
                appointment_time=datetime(2026, 12, 28, 9, 30, 0),
                status="Scheduled",
                notes="Crown preparation",
            ),
            CanonicalAppointment(
                external_id=f"{prefix}-APT-102",
                patient_external_id=f"{prefix}-PAT-002",
                source_clinic_id=prefix,
                source_version="v1",
                doctor_name="Dr. Rohan Verma",
                appointment_time=datetime(2026, 12, 28, 11, 0, 0),
                status="Cancelled",
                notes="Patient cancelled 18h ahead; open chair slot",
            ),
        ]
