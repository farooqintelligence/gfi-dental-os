from datetime import datetime, timedelta, timezone
import hashlib
import os
import re
import secrets
from pathlib import Path
from uuid import uuid4
from typing import Optional
import jwt
from passlib.context import CryptContext
from app.core.config import get_app_environment

SECRET_KEY = os.getenv("JWT_SECRET_KEY")
APP_ENVIRONMENT = get_app_environment()
if not SECRET_KEY:
    if APP_ENVIRONMENT in {"staging", "production"}:
        raise RuntimeError("JWT_SECRET_KEY must be set in staging and production")
    SECRET_KEY = secrets.token_urlsafe(48)
if len(SECRET_KEY) < 32:
    raise RuntimeError("JWT_SECRET_KEY must contain at least 32 characters")

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", str(60 * 24)))
REFRESH_TOKEN_EXPIRE_DAYS = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "7"))
LICENSE_NUMBER_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9/-]{3,31}$")

pwd_context = CryptContext(
    schemes=["pbkdf2_sha256", "bcrypt"],
    deprecated="auto",
)


def validate_dental_license_format(license_number: str, issuing_council: str) -> bool:
    normalized_number = license_number.strip().upper()
    normalized_council = issuing_council.strip()
    return bool(
        LICENSE_NUMBER_PATTERN.fullmatch(normalized_number)
        and 2 <= len(normalized_council) <= 120
    )


def license_certificate_directory() -> Path:
    default_directory = Path(__file__).resolve().parents[2] / "private_uploads" / "licenses"
    return Path(os.getenv("LICENSE_CERTIFICATE_DIR", str(default_directory))).resolve()


def store_license_certificate(content: bytes) -> str:
    if content.startswith(b"%PDF-"):
        extension = ".pdf"
    elif content.startswith(b"\x89PNG\r\n\x1a\n"):
        extension = ".png"
    elif content.startswith(b"\xff\xd8\xff"):
        extension = ".jpg"
    else:
        raise ValueError("Certificate must be a valid PDF, PNG, or JPEG file")

    directory = license_certificate_directory()
    directory.mkdir(parents=True, exist_ok=True)
    try:
        directory.chmod(0o700)
    except OSError:
        pass

    destination = directory / f"{uuid4().hex}{extension}"
    with destination.open("xb") as certificate_file:
        certificate_file.write(content)
    try:
        destination.chmod(0o600)
    except OSError:
        pass
    return str(destination)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    now = datetime.now(timezone.utc)
    to_encode = data.copy()
    expire = now + (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    to_encode.setdefault("jti", uuid4().hex)
    to_encode.setdefault("iat", int(now.timestamp()))
    to_encode.setdefault("token_type", "access")
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def create_refresh_token(
    data: dict,
    *,
    family_id: Optional[str] = None,
    expires_delta: Optional[timedelta] = None,
) -> tuple[str, str, str, datetime]:
    """Create a signed refresh JWT and return (token, jti, family_id, expires_at_naive_utc)."""
    now = datetime.now(timezone.utc)
    jti = uuid4().hex
    session_family = family_id or uuid4().hex
    expire = now + (
        expires_delta
        if expires_delta is not None
        else timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
    )
    payload = {
        "sub": data["sub"],
        "clinic_id": data["clinic_id"],
        "role": data.get("role"),
        "jti": jti,
        "family_id": session_family,
        "token_type": "refresh",
        "iat": int(now.timestamp()),
        "exp": expire,
    }
    token = jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)
    return token, jti, session_family, expire.replace(tzinfo=None)
