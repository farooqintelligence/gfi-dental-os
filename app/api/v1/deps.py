from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
import jwt
from jwt.exceptions import InvalidTokenError
from sqlalchemy.orm import Session

from app.core.database import bind_session_tenant, clear_session_tenant, get_db
from app.core.config import demo_mode_enabled
from app.core.security import SECRET_KEY, ALGORITHM
from app.models.models import Clinic, RevokedToken, User, VerificationStatus
from app.schemas.schemas import TokenData
from app.services.security_audit import record_security_event

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)
ALLOWED_JWT_KIND = "access"

CLINIC_ADMIN_ROLES = frozenset({"SUPER_ADMIN", "TENANT_ADMIN", "CLINIC_ADMIN"})
CLINICAL_WRITE_ROLES = CLINIC_ADMIN_ROLES | {"DENTIST"}
APPOINTMENT_WRITE_ROLES = CLINICAL_WRITE_ROLES | {"STAFF"}


def get_current_user(request: Request, token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        role: str = payload.get("role")
        clinic_id = payload.get("clinic_id")
        jti = payload.get("jti")
        token_type = payload.get("token_type", ALLOWED_JWT_KIND)
        if email is None or clinic_id is None or token_type != ALLOWED_JWT_KIND:
            raise credentials_exception
        token_data = TokenData(email=email, role=role, clinic_id=clinic_id, jti=jti, token_type=token_type)
    except InvalidTokenError:
        raise credentials_exception

    if isinstance(token_data.clinic_id, bool) or not isinstance(token_data.clinic_id, int) or token_data.clinic_id <= 0:
        raise credentials_exception

    bind_session_tenant(db, token_data.clinic_id)

    if token_data.jti:
        revoked = db.query(RevokedToken.jti).filter(RevokedToken.jti == token_data.jti).first()
        if revoked is not None:
            clear_session_tenant(db)
            raise credentials_exception

    user = (
        db.query(User)
        .join(Clinic)
        .filter(
            User.email == token_data.email,
            User.clinic_id == token_data.clinic_id,
            Clinic.id == token_data.clinic_id,
            Clinic.subscription_status == "active",
        )
        .first()
    )
    if user is None:
        clear_session_tenant(db)
        raise credentials_exception
    return user


def require_role(allowed_roles: list[str]):
    def role_dependency(current_user: User = Depends(get_current_user)):
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Operation not permitted for role '{current_user.role}'. Required roles: {allowed_roles}"
            )
        return current_user
    return role_dependency


def verify_active_clinic_user(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    clinic = db.query(Clinic).filter(Clinic.id == current_user.clinic_id).first()
    allowed_roles = {
        "SUPER_ADMIN",
        "TENANT_ADMIN",
        "CLINIC_ADMIN",
        "DENTIST",
        "STAFF",
        "READ_ONLY_DEMO",
    }
    role_is_allowed = current_user.role in allowed_roles
    demo_role_enabled = current_user.role != "READ_ONLY_DEMO" or demo_mode_enabled()
    if (
        not role_is_allowed
        or not demo_role_enabled
        or current_user.verification_status != VerificationStatus.VERIFIED
        or clinic is None
        or clinic.verification_status != VerificationStatus.VERIFIED
        or clinic.subscription_status != "active"
    ):
        record_security_event(db, request, "UNVERIFIED_OR_UNAUTHORIZED_ACCESS", current_user)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Verified active clinic membership is required.",
        )
    return current_user


def verify_active_dentist(
    request: Request,
    current_user: User = Depends(verify_active_clinic_user),
) -> User:
    if current_user.role not in CLINICAL_WRITE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This operation requires a clinical or clinic administrator role.",
        )
    return current_user


def verify_active_appointment_writer(
    current_user: User = Depends(verify_active_clinic_user),
) -> User:
    if current_user.role not in APPOINTMENT_WRITE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This operation requires an authorized appointment role.",
        )
    return current_user


def verify_active_clinic_admin(
    current_user: User = Depends(verify_active_clinic_user),
) -> User:
    if current_user.role not in CLINIC_ADMIN_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This operation requires a clinic administrator role.",
        )
    return current_user
