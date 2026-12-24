from datetime import datetime, timezone
import hmac
import logging
import os

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.security import OAuth2PasswordRequestForm
import jwt
from jwt.exceptions import InvalidTokenError
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from pydantic import EmailStr

from app.core.database import bind_session_tenant, clear_session_tenant, get_db
from app.core.rls_helpers import (
    allocate_clinic_id_postgres,
    clinic_license_exists_postgres,
    email_exists_postgres,
    is_postgres_session,
    lookup_clinic_id_by_refresh_jti_postgres,
    lookup_clinic_id_by_user_email_postgres,
)
from app.core.config import demo_mode_enabled
from app.models.models import Clinic, RefreshSession, RevokedToken, User, VerificationStatus
from app.schemas.schemas import (
    AuthSessionResponse,
    LogoutRequest,
    RefreshTokenRequest,
    Token,
    UserCreate,
    UserResponse,
)
from app.api.v1.deps import oauth2_scheme, verify_active_clinic_user
from app.core.security import (
    ALGORITHM,
    SECRET_KEY,
    create_access_token,
    create_refresh_token,
    get_password_hash,
    hash_token,
    store_license_certificate,
    validate_dental_license_format,
    verify_password,
)
from app.services.security_audit import record_security_event
from app.services.audit_log import record_audit_event

router = APIRouter()
logger = logging.getLogger(__name__)

ALLOWED_LOGIN_ROLES = {
    "SUPER_ADMIN",
    "TENANT_ADMIN",
    "DENTIST",
    "CLINIC_ADMIN",
    "STAFF",
    "READ_ONLY_DEMO",
}


def _naive_utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _issue_session_tokens(db: Session, user: User, *, family_id: str | None = None) -> tuple[str, str]:
    claims = {"sub": user.email, "role": user.role, "clinic_id": user.clinic_id}
    access_token = create_access_token(data=claims)
    refresh_token, refresh_jti, session_family, expires_at = create_refresh_token(
        data=claims,
        family_id=family_id,
    )
    db.add(
        RefreshSession(
            jti=refresh_jti,
            family_id=session_family,
            user_id=user.id,
            clinic_id=user.clinic_id,
            token_hash=hash_token(refresh_token),
            expires_at=expires_at,
        )
    )
    return access_token, refresh_token


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register_user(
    email: EmailStr = Form(...),
    full_name: str = Form(..., min_length=1, max_length=200),
    password: str = Form(..., min_length=8, max_length=128),
    clinic_name: str = Form(..., min_length=1, max_length=200),
    dental_license_number: str = Form(..., min_length=4, max_length=32),
    issuing_council: str = Form(..., min_length=2, max_length=120),
    license_certificate: UploadFile | None = File(default=None),
    clinic_mobile: str | None = Form(default=None),
    clinic_operating_hours: str | None = Form(default=None, max_length=2000),
    clinic_scheduling_context: str | None = Form(default=None, max_length=4000),
    db: Session = Depends(get_db),
):
    certificate_path: str | None = None
    try:
        user_data = UserCreate(
            email=email,
            full_name=full_name,
            password=password,
            clinic_name=clinic_name,
            dental_license_number=dental_license_number,
            issuing_council=issuing_council,
            clinic_mobile=clinic_mobile,
            clinic_operating_hours=clinic_operating_hours,
            clinic_scheduling_context=clinic_scheduling_context,
        )
        normalized_license = user_data.dental_license_number.strip().upper()
        if not validate_dental_license_format(normalized_license, user_data.issuing_council):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Dental license number or issuing council format is invalid",
            )

        if license_certificate is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="License certificate file is required",
            )

        email_str = str(user_data.email)
        email_taken = email_exists_postgres(db, email_str)
        if email_taken is None:
            email_taken = db.query(User.id).filter(User.email == email_str).first() is not None
        license_taken = clinic_license_exists_postgres(db, normalized_license)
        if license_taken is None:
            license_taken = (
                db.query(Clinic.id).filter(Clinic.license_number == normalized_license).first() is not None
            )
        if email_taken or license_taken:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Email or dental license number is already registered",
            )

        certificate_content = await license_certificate.read(5 * 1024 * 1024 + 1)
        await license_certificate.close()
        if not certificate_content:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="License certificate file must not be empty",
            )
        if len(certificate_content) > 5 * 1024 * 1024:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="License certificate must be no larger than 5 MB",
            )
        try:
            certificate_path = store_license_certificate(certificate_content)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="License certificate must be a valid PDF, PNG, or JPEG file",
            ) from exc

        preallocated_clinic_id = allocate_clinic_id_postgres(db)
        clinic_fields = dict(
            name=user_data.clinic_name,
            registered_mobile=user_data.clinic_mobile,
            license_number=normalized_license,
            issuing_council=user_data.issuing_council.strip(),
            verification_status=VerificationStatus.PENDING,
            operating_hours=user_data.clinic_operating_hours,
            scheduling_context=user_data.clinic_scheduling_context,
        )
        if preallocated_clinic_id is not None:
            clinic_fields["id"] = preallocated_clinic_id
            bind_session_tenant(db, preallocated_clinic_id)
        clinic = Clinic(**clinic_fields)
        db.add(clinic)
        db.flush()

        db_user = User(
            clinic_id=clinic.id,
            email=str(user_data.email),
            full_name=user_data.full_name,
            hashed_password=get_password_hash(user_data.password),
            role="CLINIC_ADMIN",
            license_number=normalized_license,
            issuing_council=user_data.issuing_council.strip(),
            verification_status=VerificationStatus.PENDING,
            license_certificate_path=certificate_path,
        )
        db.add(db_user)
        db.flush()
        record_audit_event(
            db,
            actor_id=db_user.id,
            clinic_id=clinic.id,
            action="clinic_account.registered",
            entity_type="user",
            entity_id=db_user.id,
        )
        db.commit()
        db.refresh(db_user)
        return db_user
    except HTTPException:
        db.rollback()
        clear_session_tenant(db)
        if certificate_path:
            try:
                os.remove(certificate_path)
            except OSError as cleanup_error:
                logger.error(
                    "Failed to remove uncommitted license certificate (exception_type=%s)",
                    type(cleanup_error).__name__,
                )
        raise
    except IntegrityError:
        db.rollback()
        clear_session_tenant(db)
        if certificate_path:
            try:
                os.remove(certificate_path)
            except OSError as cleanup_error:
                logger.error(
                    "Failed to remove uncommitted license certificate (exception_type=%s)",
                    type(cleanup_error).__name__,
                )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email, clinic mobile, or dental license number is already registered",
        )
    except SQLAlchemyError as exc:
        db.rollback()
        clear_session_tenant(db)
        if certificate_path:
            try:
                os.remove(certificate_path)
            except OSError as cleanup_error:
                logger.error(
                    "Failed to remove uncommitted license certificate (exception_type=%s)",
                    type(cleanup_error).__name__,
                )
        logger.error(
            "Database error while registering clinic account (exception_type=%s)",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to register clinic account",
        )
    except Exception as exc:
        db.rollback()
        clear_session_tenant(db)
        if certificate_path:
            try:
                os.remove(certificate_path)
            except OSError as cleanup_error:
                logger.error(
                    "Failed to remove uncommitted license certificate (exception_type=%s)",
                    type(cleanup_error).__name__,
                )
        logger.error(
            "Unexpected error while registering clinic account (exception_type=%s)",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to register clinic account",
        )


@router.post("/login", response_model=Token)
def login_for_access_token(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    user = None
    if is_postgres_session(db):
        matched_clinic_id = lookup_clinic_id_by_user_email_postgres(db, form_data.username)
        if matched_clinic_id is not None:
            bind_session_tenant(db, matched_clinic_id)
            user = db.query(User).filter(User.email == form_data.username).first()
            if user is None:
                clear_session_tenant(db)
    else:
        user = db.query(User).filter(User.email == form_data.username).first()
    if user is None or not verify_password(form_data.password, user.hashed_password):
        record_security_event(db, request, "LOGIN_FAILED_INVALID_CREDENTIALS", user)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    clinic = db.query(Clinic).filter(Clinic.id == user.clinic_id).first()
    if (
        user.verification_status != VerificationStatus.VERIFIED
        or clinic is None
        or clinic.verification_status != VerificationStatus.VERIFIED
    ):
        record_security_event(db, request, "LOGIN_BLOCKED_UNVERIFIED_LICENSE", user)
        if (
            user.verification_status == VerificationStatus.REVOKED
            or (clinic is not None and clinic.verification_status == VerificationStatus.REVOKED)
        ):
            detail = "Dental license verification has been revoked. Access is restricted."
        elif (
            user.verification_status == VerificationStatus.REJECTED
            or (clinic is not None and clinic.verification_status == VerificationStatus.REJECTED)
        ):
            detail = "Dental license verification was rejected. Access is restricted."
        else:
            detail = "Account Pending Dental Council Verification. Unauthorized access is restricted."
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=detail,
        )
    if user.role == "READ_ONLY_DEMO" and not demo_mode_enabled():
        record_security_event(db, request, "LOGIN_BLOCKED_DEMO_DISABLED", user)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo access is disabled.",
        )
    if user.role not in ALLOWED_LOGIN_ROLES or clinic.subscription_status != "active":
        record_security_event(db, request, "LOGIN_BLOCKED_UNAUTHORIZED_ROLE", user)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Clinical access is restricted to verified dentists and clinic administrators.",
        )

    access_token, refresh_token = _issue_session_tokens(db, user)
    db.commit()
    record_security_event(db, request, "LOGIN_SUCCESS", user)
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "refresh_token": refresh_token,
    }


@router.post("/refresh", response_model=Token)
def refresh_access_token(
    payload: RefreshTokenRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired refresh token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        claims = jwt.decode(payload.refresh_token, SECRET_KEY, algorithms=[ALGORITHM])
    except InvalidTokenError as exc:
        raise unauthorized from exc

    if claims.get("token_type") != "refresh" or not claims.get("jti"):
        raise unauthorized

    presented_hash = hash_token(payload.refresh_token)
    if is_postgres_session(db):
        matched_clinic_id = lookup_clinic_id_by_refresh_jti_postgres(db, claims["jti"])
        if matched_clinic_id is None:
            raise unauthorized
        bind_session_tenant(db, matched_clinic_id)
    session = (
        db.query(RefreshSession)
        .filter(RefreshSession.jti == claims["jti"])
        .with_for_update()
        .first()
    )
    if session is None or not hmac.compare_digest(session.token_hash, presented_hash):
        clear_session_tenant(db)
        raise unauthorized

    now = _naive_utc_now()
    if session.revoked_at is not None:
        # Refresh-token replay detected: revoke the entire session family.
        db.query(RefreshSession).filter(
            RefreshSession.family_id == session.family_id,
            RefreshSession.revoked_at.is_(None),
        ).update({RefreshSession.revoked_at: now}, synchronize_session=False)
        db.commit()
        user = db.query(User).filter(User.id == session.user_id).first()
        record_security_event(db, request, "REFRESH_TOKEN_REPLAY_DETECTED", user)
        raise unauthorized

    if session.expires_at <= now:
        session.revoked_at = now
        db.commit()
        raise unauthorized

    user = db.query(User).filter(User.id == session.user_id, User.clinic_id == session.clinic_id).first()
    clinic = db.query(Clinic).filter(Clinic.id == session.clinic_id).first()
    if (
        user is None
        or clinic is None
        or user.verification_status != VerificationStatus.VERIFIED
        or clinic.verification_status != VerificationStatus.VERIFIED
        or clinic.subscription_status != "active"
        or user.role not in ALLOWED_LOGIN_ROLES
        or (user.role == "READ_ONLY_DEMO" and not demo_mode_enabled())
    ):
        session.revoked_at = now
        db.commit()
        raise unauthorized

    access_token, new_refresh_token = _issue_session_tokens(
        db,
        user,
        family_id=session.family_id,
    )
    new_claims = jwt.decode(new_refresh_token, SECRET_KEY, algorithms=[ALGORITHM])
    session.revoked_at = now
    session.replaced_by_jti = new_claims["jti"]
    db.commit()
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "refresh_token": new_refresh_token,
    }


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout_session(
    request: Request,
    payload: LogoutRequest | None = None,
    token: str = Depends(oauth2_scheme),
    current_user: User = Depends(verify_active_clinic_user),
    db: Session = Depends(get_db),
):
    now = _naive_utc_now()
    if token:
        try:
            claims = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
            jti = claims.get("jti")
            exp = claims.get("exp")
            if jti and exp:
                expires_at = datetime.fromtimestamp(exp, tz=timezone.utc).replace(tzinfo=None)
                if db.query(RevokedToken.jti).filter(RevokedToken.jti == jti).first() is None:
                    db.add(
                        RevokedToken(
                            jti=jti,
                            user_id=current_user.id,
                            clinic_id=current_user.clinic_id,
                            expires_at=expires_at,
                            revoked_at=now,
                        )
                    )
        except InvalidTokenError:
            pass

    if payload and payload.refresh_token:
        try:
            refresh_claims = jwt.decode(payload.refresh_token, SECRET_KEY, algorithms=[ALGORITHM])
            family_id = refresh_claims.get("family_id")
            if family_id and refresh_claims.get("clinic_id") == current_user.clinic_id:
                db.query(RefreshSession).filter(
                    RefreshSession.family_id == family_id,
                    RefreshSession.user_id == current_user.id,
                    RefreshSession.revoked_at.is_(None),
                ).update({RefreshSession.revoked_at: now}, synchronize_session=False)
        except InvalidTokenError:
            pass

    db.commit()
    record_security_event(db, request, "LOGOUT", current_user)
    return None


@router.get("/session", response_model=AuthSessionResponse)
def get_authenticated_session(
    current_user: User = Depends(verify_active_clinic_user),
):
    return {
        "user_id": current_user.id,
        "clinic_id": current_user.clinic_id,
        "role": current_user.role,
    }
