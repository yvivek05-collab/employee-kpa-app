import hashlib
import secrets
from datetime import timedelta, timezone
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError
from fastapi import HTTPException
from app.core.config import settings
from app.db.base import utcnow

hasher = PasswordHasher()
DUMMY_HASH = hasher.hash(secrets.token_urlsafe(32))


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def check_password(value, encoded):
    try:
        return hasher.verify(encoded, value)
    except (VerifyMismatchError, InvalidHashError):
        return False


def hash_password(value):
    if not settings().password_min_length <= len(value) <= 256 or not all(
        (
            any(c.isupper() for c in value),
            any(c.islower() for c in value),
            any(c.isdigit() for c in value),
            any(not c.isalnum() for c in value),
        )
    ):
        raise HTTPException(
            422,
            "Password requires at least 12 characters, uppercase, lowercase, a number and a symbol",
        )
    return hasher.hash(value)


def aware(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def access_token(user_id, session_id):
    now = utcnow()
    return jwt.encode(
        {
            "sub": user_id,
            "sid": session_id,
            "iat": now,
            "exp": now + timedelta(minutes=settings().access_token_expire_minutes),
            "iss": "kpa-api",
            "aud": "kpa-web",
        },
        settings().jwt_secret,
        algorithm="HS256",
    )
