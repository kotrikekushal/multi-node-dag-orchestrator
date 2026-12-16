from pwdlib import PasswordHash
from datetime import datetime, timedelta, timezone
from uuid import UUID
import secrets
from hashlib import sha256
import jwt

from orchestrator.core.config import get_settings

password_hasher = PasswordHash.recommended()

settings = get_settings()

JWT_ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(
    plain_password: str,
    hashed_password: str,
) -> bool:
    return password_hasher.verify(
        plain_password,
        hashed_password,
    )



def create_access_token(
    user_id: UUID,
    session_id: UUID,
) -> str:
    now = datetime.now(timezone.utc)

    payload = {
        "sub": str(user_id),
        "sid": str(session_id),
        "type": "access",
        "iat": now,
        "exp": now + timedelta(
            minutes=settings.access_token_expire_minutes
        ),
    }

    return jwt.encode(
        payload,
        settings.jwt_secret_key.get_secret_value(),
        algorithm=JWT_ALGORITHM,
    )


def decode_access_token(token: str) -> dict:
    payload = jwt.decode(
        token,
        settings.jwt_secret_key.get_secret_value(),
        algorithms=[JWT_ALGORITHM],
        options={
            "require": ["sub", "sid", "type", "iat", "exp"],
        },
    )

    if payload["type"] != "access":
        raise jwt.InvalidTokenError("Invalid token type")

    UUID(payload["sub"])
    UUID(payload["sid"])

    return payload

def generate_refresh_token() -> str:
    return secrets.token_urlsafe(64)


def hash_refresh_token(token: str) -> str:
    return sha256(token.encode("utf-8")).hexdigest()