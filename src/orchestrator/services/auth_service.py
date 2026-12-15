from sqlalchemy import select
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.core.config import get_settings
from orchestrator.core.security import (
    generate_refresh_token,
    hash_refresh_token,
)
from orchestrator.db.models.auth_session import AuthSession


settings = get_settings()


async def create_auth_session(
    db: AsyncSession,
    user_id: UUID,
) -> tuple[AuthSession, str]:
    now = datetime.now(timezone.utc)

    absolute_expires_at = now + timedelta(
        days=settings.session_absolute_expire_days
    )

    refresh_token_expires_at = min(
        now + timedelta(days=settings.refresh_token_expire_days),
        absolute_expires_at,
    )

    refresh_token = generate_refresh_token()

    auth_session = AuthSession(
        user_id=user_id,
        refresh_token_hash=hash_refresh_token(refresh_token),
        refresh_token_expires_at=refresh_token_expires_at,
        absolute_expires_at=absolute_expires_at,
    )

    db.add(auth_session)
    await db.flush()

    return auth_session, refresh_token


from orchestrator.core.security import (
    generate_refresh_token,
    hash_refresh_token,
)

async def rotate_refresh_token(
    db: AsyncSession,
    refresh_token: str,
) -> tuple[AuthSession, str] | None:
    token_hash = hash_refresh_token(refresh_token)

    result = await db.execute(
        select(AuthSession)
        .where(AuthSession.refresh_token_hash == token_hash)
        .with_for_update()
    )

    auth_session = result.scalar_one_or_none()

    if auth_session is None:
        return None

    now = datetime.now(timezone.utc)

    if auth_session.revoked_at is not None:
        return None

    if (
        auth_session.refresh_token_expires_at <= now
        or auth_session.absolute_expires_at <= now
    ):
        return None

    new_refresh_token = generate_refresh_token()

    auth_session.refresh_token_hash = hash_refresh_token(
        new_refresh_token
    )

    auth_session.refresh_token_expires_at = min(
        now + timedelta(days=settings.refresh_token_expire_days),
        auth_session.absolute_expires_at,
    )

    auth_session.last_used_at = now

    await db.flush()

    return auth_session, new_refresh_token


async def revoke_auth_session(
    db: AsyncSession,
    session_id: UUID,
    user_id: UUID,
) -> bool:
    result = await db.execute(
        select(AuthSession)
        .where(
            AuthSession.id == session_id,
            AuthSession.user_id == user_id,
            AuthSession.revoked_at.is_(None),
        )
        .with_for_update()
    )

    auth_session = result.scalar_one_or_none()

    if auth_session is None:
        return False

    auth_session.revoked_at = datetime.now(timezone.utc)

    await db.flush()

    return True
