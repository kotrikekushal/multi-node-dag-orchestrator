
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.api.dependencies import (
    AuthenticatedUser,
    get_current_user,
)
from orchestrator.core.config import get_settings
from orchestrator.core.database import get_db_session
from orchestrator.core.security import create_access_token
from orchestrator.schemas.auth import (
    AuthSessionResponse,
    LoginRequest,
    LogoutAllResponse,
    MessageResponse,
    RefreshTokenRequest,
    SignupRequest,
    SignupResponse,
    TokenResponse,
)
from orchestrator.services.auth_service import (
    get_active_sessions,
    login_user,
    register_user,
    revoke_all_auth_sessions,
    revoke_auth_session,
    rotate_refresh_token,
)

router = APIRouter(
    prefix="/auth",
    tags=["Authentication"],
)

settings = get_settings()


# 1. Signup
@router.post(
    "/signup",
    response_model=SignupResponse,
    status_code=status.HTTP_201_CREATED,
)
async def signup(
    data: SignupRequest,
    db: Annotated[AsyncSession, Depends(get_db_session)],
):
    try:
        user = await register_user(
            db=db,
            email=data.email,
            password=data.password,
        )

        if user is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email is already registered",
            )

        await db.commit()
        await db.refresh(user)

        return SignupResponse(
            id=str(user.id),
            email=user.email,
            message="Account created successfully",
        )

    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email is already registered",
        ) from None

    except Exception:
        await db.rollback()
        raise


# 2. Login
@router.post(
    "/login",
    response_model=TokenResponse,
)
async def login(
    data: LoginRequest,
    db: Annotated[AsyncSession, Depends(get_db_session)],
):
    try:
        tokens = await login_user(
            db=db,
            email=data.email,
            password=data.password,
        )

        if tokens is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
                headers={"WWW-Authenticate": "Bearer"},
            )

        access_token, refresh_token = tokens

        await db.commit()

        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=settings.access_token_expire_minutes * 60,
        )

    except HTTPException:
        await db.rollback()
        raise

    except Exception:
        await db.rollback()
        raise


# 3. Refresh tokens
@router.post(
    "/refresh",
    response_model=TokenResponse,
)
async def refresh_tokens(
    data: RefreshTokenRequest,
    db: Annotated[AsyncSession, Depends(get_db_session)],
):
    try:
        result = await rotate_refresh_token(
            db=db,
            refresh_token=data.refresh_token,
        )

        if result is None:
            await db.commit()

            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired refresh token",
            )

        auth_session, new_refresh_token = result

        access_token = create_access_token(
            user_id=auth_session.user_id,
            session_id=auth_session.id,
        )

        await db.commit()

        return TokenResponse(
            access_token=access_token,
            refresh_token=new_refresh_token,
            expires_in=settings.access_token_expire_minutes * 60,
        )

    except HTTPException:
        raise

    except Exception:
        await db.rollback()
        raise


# 4. Logout current session
@router.post(
    "/logout",
    response_model=MessageResponse,
)
async def logout(
    current_user: Annotated[
        AuthenticatedUser,
        Depends(get_current_user),
    ],
    db: Annotated[AsyncSession, Depends(get_db_session)],
):
    try:
        revoked = await revoke_auth_session(
            db=db,
            session_id=current_user.session_id,
            user_id=current_user.user.id,
        )

        if not revoked:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session is already revoked or invalid",
            )

        await db.commit()

        return {"message": "Logged out successfully"}

    except HTTPException:
        await db.rollback()
        raise

    except Exception:
        await db.rollback()
        raise


# 5. Logout all devices
@router.post(
    "/logout-all",
    response_model=LogoutAllResponse,
)
async def logout_all(
    current_user: Annotated[
        AuthenticatedUser,
        Depends(get_current_user),
    ],
    db: Annotated[AsyncSession, Depends(get_db_session)],
):
    try:
        revoked_count = await revoke_all_auth_sessions(
            db=db,
            user_id=current_user.user.id,
        )

        await db.commit()

        return {
            "message": "Logged out from all devices successfully",
            "revoked_sessions": revoked_count,
        }

    except Exception:
        await db.rollback()
        raise


# 6. List active sessions
@router.get(
    "/sessions",
    response_model=list[AuthSessionResponse],
)
async def list_sessions(
    current_user: Annotated[
        AuthenticatedUser,
        Depends(get_current_user),
    ],
    db: Annotated[AsyncSession, Depends(get_db_session)],
):
    sessions = await get_active_sessions(
        db=db,
        user_id=current_user.user.id,
    )

    return sessions


# 7. Revoke individual session
@router.delete(
    "/sessions/{session_id}",
    response_model=MessageResponse,
)
async def revoke_session(
    session_id: UUID,
    current_user: Annotated[
        AuthenticatedUser,
        Depends(get_current_user),
    ],
    db: Annotated[AsyncSession, Depends(get_db_session)],
):
    try:
        revoked = await revoke_auth_session(
            db=db,
            session_id=session_id,
            user_id=current_user.user.id,
        )

        if not revoked:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Session not found or already revoked",
            )

        await db.commit()

        return {"message": "Session revoked successfully"}

    except HTTPException:
        await db.rollback()
        raise

    except Exception:
        await db.rollback()
        raise        