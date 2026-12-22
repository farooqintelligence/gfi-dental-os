from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from datetime import datetime
from decimal import Decimal
from typing import Optional

# --- User Schemas ---
class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=8, max_length=128)
    clinic_name: Optional[str] = None
    dental_license_number: str = Field(
        min_length=4,
        max_length=32,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9/-]{3,31}$",
    )
    issuing_council: str = Field(min_length=2, max_length=120)
    clinic_mobile: Optional[str] = Field(
        default=None,
        pattern=r"^\+[1-9]\d{7,14}$",
    )
    clinic_operating_hours: Optional[str] = Field(default=None, max_length=2000)
    clinic_scheduling_context: Optional[str] = Field(default=None, max_length=4000)

class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    clinic_id: int
    email: EmailStr
    full_name: str
    role: str
    created_at: datetime

class Token(BaseModel):
    access_token: str
    token_type: str
    refresh_token: Optional[str] = None

class RefreshTokenRequest(BaseModel):
    refresh_token: str = Field(min_length=20, max_length=4096)

class LogoutRequest(BaseModel):
    refresh_token: Optional[str] = Field(default=None, max_length=4096)

class AuthSessionResponse(BaseModel):
    user_id: int
    clinic_id: int
    role: str

class TokenData(BaseModel):
    email: Optional[str] = None
    role: Optional[str] = None
    clinic_id: Optional[int] = None
    jti: Optional[str] = None
    token_type: Optional[str] = None

# --- Patient Schemas ---
class PatientCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    age: int = Field(ge=0, le=130)
    gender: str = Field(min_length=1, max_length=40)
    phone: str = Field(min_length=3, max_length=32)
    medical_history: Optional[str] = Field(default=None, max_length=4000)

class PatientResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    clinic_id: int
    name: str
    age: int
    gender: str
    phone: str
    medical_history: Optional[str] = None
    created_at: datetime

# --- Appointment Schemas ---
class AppointmentCreate(BaseModel):
    patient_id: int = Field(gt=0)
    doctor_name: str = Field(min_length=1, max_length=200)
    appointment_time: datetime
    notes: Optional[str] = Field(default=None, max_length=4000)

class AppointmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    clinic_id: int
    patient_id: int
    doctor_name: str
    appointment_time: datetime
    status: str
    notes: Optional[str] = None

# --- Treatment Plan Schemas ---
class TreatmentPlanCreate(BaseModel):
    patient_id: int = Field(gt=0)
    diagnosis: str = Field(min_length=1, max_length=4000)
    procedure_name: str = Field(min_length=1, max_length=200)
    cost: Decimal = Field(ge=0, le=Decimal("9999999999.99"), max_digits=12, decimal_places=2)

    @field_validator("cost")
    @classmethod
    def validate_finite_cost(cls, value: Decimal) -> Decimal:
        if not value.is_finite():
            raise ValueError("cost must be a finite currency amount")
        return value.quantize(Decimal("0.01"))

class TreatmentPlanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    clinic_id: int
    patient_id: int
    diagnosis: str
    procedure_name: str
    cost: Decimal
    status: str
