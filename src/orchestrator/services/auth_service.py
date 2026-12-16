
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.core.config import get_settings
from orchestrator.core.security import (
    generate_refresh_token,
    hash_refresh_token,
)
from orchestrator.db.models.auth_session import AuthSession
from orchestrator.db.models.refresh_token import RefreshToken
from orchestrator.core.security import hash_password
from orchestrator.db.models.user import User
from orchestrator.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_refresh_token,
    hash_password,
    verify_password,
)

settings = get_settings()


async def register_user(
    db: AsyncSession,
    email: str,
    password: str,
) -> User | None:
    normalized_email = email.strip().lower()

    result = await db.execute(
        select(User).where(User.email == normalized_email)
    )

    existing_user = result.scalar_one_or_none()

    if existing_user is not None:
        return None

    user = User(
        email=normalized_email,
        password_hash=hash_password(password),
    )

    db.add(user)
    await db.flush()

    return user


async def login_user(
    db: AsyncSession,
    email: str,
    password: str,
) -> tuple[str, str] | None:
    normalized_email = email.strip().lower()

    result = await db.execute(
        select(User).where(User.email == normalized_email)
    )

    user = result.scalar_one_or_none()

    if user is None or not user.is_active:
        return None

    if not verify_password(password, user.password_hash):
        return None

    auth_session, refresh_token = await create_auth_session(
        db=db,
        user_id=user.id,
    )

    access_token = create_access_token(
        user_id=user.id,
        session_id=auth_session.id,
    )

    return access_token, refresh_token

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
        absolute_expires_at=absolute_expires_at,
    )

    db.add(auth_session)
    await db.flush()

    token_record = RefreshToken(
        session_id=auth_session.id,
        token_hash=hash_refresh_token(refresh_token),
        expires_at=refresh_token_expires_at,
    )

    db.add(token_record)
    await db.flush()

    return auth_session, refresh_token


async def rotate_refresh_token(
    db: AsyncSession,
    refresh_token: str,
) -> tuple[AuthSession, str] | None:
    token_hash = hash_refresh_token(refresh_token)

    result = await db.execute(
        select(RefreshToken)
        .where(RefreshToken.token_hash == token_hash)
        .with_for_update()
    )

    token_record = result.scalar_one_or_none()

    if token_record is None:
        return None

    session_result = await db.execute(
        select(AuthSession)
        .where(AuthSession.id == token_record.session_id)
        .with_for_update()
    )

    auth_session = session_result.scalar_one_or_none()

    if auth_session is None:
        return None

    now = datetime.now(timezone.utc)

    if token_record.consumed_at is not None:
        auth_session.revoked_at = auth_session.revoked_at or now

        token_result = await db.execute(
            select(RefreshToken).where(
                RefreshToken.session_id == auth_session.id,
                RefreshToken.revoked_at.is_(None),
            )
        )

        for record in token_result.scalars().all():
            record.revoked_at = now

        await db.flush()
        return None

    if (
        token_record.revoked_at is not None
        or auth_session.revoked_at is not None
        or token_record.expires_at <= now
        or auth_session.absolute_expires_at <= now
    ):
        return None

    new_refresh_token = generate_refresh_token()

    new_token_record = RefreshToken(
        session_id=auth_session.id,
        token_hash=hash_refresh_token(new_refresh_token),
        expires_at=min(
            now + timedelta(days=settings.refresh_token_expire_days),
            auth_session.absolute_expires_at,
        ),
    )

    token_record.consumed_at = now

    db.add(new_token_record)
    await db.flush()

    token_record.replaced_by_id = new_token_record.id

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

    now = datetime.now(timezone.utc)
    auth_session.revoked_at = now

    token_result = await db.execute(
        select(RefreshToken).where(
            RefreshToken.session_id == session_id,
            RefreshToken.revoked_at.is_(None),
        )
    )

    for token_record in token_result.scalars().all():
        token_record.revoked_at = now

    await db.flush()

    return True

async def get_active_sessions(
    db: AsyncSession,
    user_id: UUID,
) -> list[AuthSession]:

    now = datetime.now(timezone.utc)

    result = await db.execute(
        select(AuthSession)
        .where(
            AuthSession.user_id == user_id,
            AuthSession.revoked_at.is_(None),
            AuthSession.absolute_expires_at > now,
        )
        .order_by(AuthSession.created_at.desc())
    )

    return list(result.scalars().all())

async def revoke_all_auth_sessions(
    db: AsyncSession,
    user_id: UUID,
) -> int:

    now = datetime.now(timezone.utc)

    result = await db.execute(
        select(AuthSession)
        .where(
            AuthSession.user_id == user_id,
            AuthSession.revoked_at.is_(None),
        )
        .with_for_update()
    )

    sessions = list(result.scalars().all())

    for session in sessions:
        session.revoked_at = now

        token_result = await db.execute(
            select(RefreshToken)
            .where(
                RefreshToken.session_id == session.id,
                RefreshToken.revoked_at.is_(None),
            )
        )

        for token in token_result.scalars().all():
            token.revoked_at = now

    await db.flush()

    return len(sessions)