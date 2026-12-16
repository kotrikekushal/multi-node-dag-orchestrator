
from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.core.database import get_db_session
from orchestrator.core.security import decode_access_token
from orchestrator.db.models.auth_session import AuthSession
from orchestrator.db.models.user import User


bearer_scheme = HTTPBearer()


from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.core.database import get_db_session
from orchestrator.core.security import decode_access_token
from orchestrator.db.models.auth_session import AuthSession
from orchestrator.db.models.user import User


bearer_scheme = HTTPBearer()


@dataclass
class AuthenticatedUser:
    user: User
    session_id: UUID


async def get_current_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials,
        Depends(bearer_scheme),
    ],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> AuthenticatedUser:

    try:
        payload = decode_access_token(credentials.credentials)

        user_id = UUID(payload["sub"])
        session_id = UUID(payload["sid"])

    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    result = await db.execute(
        select(User, AuthSession.id)
        .join(
            AuthSession,
            AuthSession.user_id == User.id,
        )
        .where(
            User.id == user_id,
            User.is_active.is_(True),
            AuthSession.id == session_id,
            AuthSession.revoked_at.is_(None),
            AuthSession.absolute_expires_at > datetime.now(timezone.utc),
        )
    )

    record = result.one_or_none()

    if record is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User or session is no longer active",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user, active_session_id = record

    return AuthenticatedUser(
        user=user,
        session_id=active_session_id,
    )
