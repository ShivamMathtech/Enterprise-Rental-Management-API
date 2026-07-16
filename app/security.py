from datetime import datetime, timedelta, timezone
from hashlib import sha256
from secrets import token_urlsafe
from typing import Any
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from app.config import get_settings

settings = get_settings()
ph = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)
ALGORITHM = "HS256"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def hash_password(password: str) -> str:
    return ph.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return ph.verify(hashed, password)
    except (VerifyMismatchError, Exception):
        return False


def create_access_token(subject: str, role: str, extra: dict[str, Any] | None = None) -> str:
    payload: dict[str, Any] = {
        "sub": subject, "role": role, "type": "access",
        "iat": utcnow(), "exp": utcnow() + timedelta(minutes=settings.access_token_minutes),
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


def create_refresh_token(subject: str, family_id: str) -> tuple[str, str, datetime]:
    raw = token_urlsafe(48)
    expires = utcnow() + timedelta(days=settings.refresh_token_days)
    token = jwt.encode({
        "sub": subject, "type": "refresh", "family": family_id, "jti": raw,
        "iat": utcnow(), "exp": expires,
    }, settings.secret_key, algorithm=ALGORITHM)
    return token, hash_token(token), expires


def decode_token(token: str) -> dict[str, Any]:
    return jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])


def hash_token(token: str) -> str:
    return sha256(token.encode()).hexdigest()
