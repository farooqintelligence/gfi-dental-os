"""Versioned Connector Gateway SDK contracts (M2)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


ALLOWED_AUTH_REF_PREFIXES: tuple[str, ...] = (
    "vault://",
    "env://",
    "kms://",
    "synthetic://",
)


class ConnectorError(RuntimeError):
    """Typed external connector failure surfaced visibly in sync jobs and health checks."""

    def __init__(self, message: str, *, error_code: str, retriable: bool = False) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.retriable = retriable


def validate_auth_ref(auth_ref: str) -> str:
    """Ensure only secret references (never raw credentials) are stored."""
    cleaned = auth_ref.strip()
    if not cleaned or len(cleaned) > 255:
        raise ValueError("auth_ref must be 1..255 non-whitespace characters")
    if any(ch.isspace() for ch in cleaned):
        raise ValueError("auth_ref must not contain whitespace")
    if not cleaned.startswith(ALLOWED_AUTH_REF_PREFIXES):
        allowed = ", ".join(ALLOWED_AUTH_REF_PREFIXES)
        raise ValueError(f"auth_ref must start with a supported secret scheme ({allowed})")
    suffix = cleaned.split("://", 1)[1]
    if not suffix or ":" in suffix or "@" in suffix:
        raise ValueError("auth_ref must be a secret path reference, not an inline credential")
    return cleaned


@dataclass(frozen=True)
class EntityCapability:
    entity_type: str
    read: bool = True
    write: bool = False
    search: bool = False
    status_check: bool = False
    webhook: bool = False
    bulk: bool = False


@dataclass(frozen=True)
class ConnectorManifest:
    provider: str
    display_name: str
    category: str
    mapping_version: str
    auth_methods: tuple[str, ...]
    capabilities: tuple[EntityCapability, ...]
    description: str

    def to_capabilities_dict(self) -> dict[str, dict[str, bool]]:
        return {
            cap.entity_type: {
                "read": cap.read,
                "write": cap.write,
                "search": cap.search,
                "status_check": cap.status_check,
                "webhook": cap.webhook,
                "bulk": cap.bulk,
            }
            for cap in self.capabilities
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "display_name": self.display_name,
            "category": self.category,
            "mapping_version": self.mapping_version,
            "auth_methods": list(self.auth_methods),
            "capabilities": self.to_capabilities_dict(),
            "description": self.description,
        }


@dataclass(frozen=True)
class CanonicalPatient:
    external_id: str
    source_clinic_id: str
    source_version: str
    name: str
    age: int
    gender: str
    phone: str
    medical_history: str | None = None
    updated_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )


@dataclass(frozen=True)
class CanonicalAppointment:
    external_id: str
    patient_external_id: str
    source_clinic_id: str
    source_version: str
    doctor_name: str
    appointment_time: datetime
    status: str
    notes: str | None = None
    updated_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )


@dataclass(frozen=True)
class ConnectionTestResult:
    ok: bool
    latency_ms: int
    message: str
    error_code: str | None = None
    checked_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["checked_at"] = self.checked_at.isoformat()
        return data


class BaseConnector(ABC):
    """Abstract contract every vendor adapter must implement."""

    @abstractmethod
    def manifest(self) -> ConnectorManifest:
        raise NotImplementedError

    @abstractmethod
    def test_connection(
        self,
        *,
        auth_ref: str,
        source_clinic_id: str,
        config: dict[str, Any],
    ) -> ConnectionTestResult:
        raise NotImplementedError

    @abstractmethod
    def fetch_patients(
        self,
        *,
        auth_ref: str,
        source_clinic_id: str,
        config: dict[str, Any],
    ) -> list[CanonicalPatient]:
        raise NotImplementedError

    @abstractmethod
    def fetch_appointments(
        self,
        *,
        auth_ref: str,
        source_clinic_id: str,
        config: dict[str, Any],
    ) -> list[CanonicalAppointment]:
        raise NotImplementedError

    def read_appointment_status(
        self,
        *,
        auth_ref: str,
        source_clinic_id: str,
        external_id: str,
        config: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Read-back hook used for post-action outcome verification."""
        for appt in self.fetch_appointments(
            auth_ref=auth_ref,
            source_clinic_id=source_clinic_id,
            config=config,
        ):
            if appt.external_id == external_id:
                return {
                    "external_id": appt.external_id,
                    "source_version": appt.source_version,
                    "status": appt.status,
                    "appointment_time": appt.appointment_time.isoformat(),
                    "doctor_name": appt.doctor_name,
                }
        return None
