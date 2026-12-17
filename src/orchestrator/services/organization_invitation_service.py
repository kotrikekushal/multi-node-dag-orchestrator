
import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.db.models.organization import Organization
from orchestrator.db.models.organization_invitation import OrganizationInvitation
from orchestrator.db.models.organization_membership import OrganizationMembership
from orchestrator.db.models.user import User


INVITATION_EXPIRY_DAYS = 7


def generate_invitation_token() -> str:
    return secrets.token_urlsafe(32)


def hash_invitation_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def create_organization_invitation(
    db: AsyncSession,
    organization_id: UUID,
    inviter_user_id: UUID,
    email: str,
    role: str,
) -> tuple[OrganizationInvitation, str]:
    now = datetime.now(UTC)
    normalized_email = email.strip().lower()

    organization_result = await db.execute(
        select(Organization)
        .join(
            OrganizationMembership,
            OrganizationMembership.organization_id == Organization.id,
        )
        .where(
            Organization.id == organization_id,
            OrganizationMembership.user_id == inviter_user_id,
            OrganizationMembership.role == "admin",
            OrganizationMembership.status == "active",
            Organization.is_active.is_(True),
        )
        .with_for_update(of=Organization)
    )

    organization = organization_result.scalar_one_or_none()

    if organization is None:
        raise ValueError("Organization not found or admin access required.")

    user_result = await db.execute(
        select(User).where(User.email == normalized_email)
    )
    invited_user = user_result.scalar_one_or_none()

    if invited_user is not None:
        if not invited_user.is_active:
            raise ValueError("Cannot invite an inactive user.")

        membership_result = await db.execute(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.user_id == invited_user.id,
            )
        )
        membership = membership_result.scalar_one_or_none()

        if membership is not None and membership.status == "active":
            raise ValueError("User is already an active organization member.")

    existing_result = await db.execute(
        select(OrganizationInvitation)
        .where(
            OrganizationInvitation.organization_id == organization_id,
            OrganizationInvitation.email == normalized_email,
            OrganizationInvitation.status == "pending",
        )
        .with_for_update()
    )

    existing_invitation = existing_result.scalar_one_or_none()

    if existing_invitation is not None:
        if existing_invitation.expires_at > now:
            raise ValueError("A pending invitation already exists for this email.")

        existing_invitation.status = "expired"
        existing_invitation.expired_at = now

    invitation_token = generate_invitation_token()

    invitation = OrganizationInvitation(
        organization_id=organization_id,
        email=normalized_email,
        role=role,
        token_hash=hash_invitation_token(invitation_token),
        invited_by_user_id=inviter_user_id,
        expires_at=now + timedelta(days=INVITATION_EXPIRY_DAYS),
    )

    db.add(invitation)
    await db.flush()

    return invitation, invitation_token


async def accept_organization_invitation(
    db: AsyncSession,
    token: str,
    user_id: UUID,
) -> OrganizationMembership:
    now = datetime.now(UTC)
    token_hash = hash_invitation_token(token)

    invitation_result = await db.execute(
        select(OrganizationInvitation)
        .where(OrganizationInvitation.token_hash == token_hash)
        .with_for_update()
    )

    invitation = invitation_result.scalar_one_or_none()

    if invitation is None:
        raise ValueError("Invalid invitation token.")

    if invitation.status != "pending":
        raise ValueError("Invitation is no longer pending.")

    if invitation.expires_at <= now:
        invitation.status = "expired"
        invitation.expired_at = now
        await db.flush()
        raise ValueError("Invitation has expired.")

    user_result = await db.execute(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
    )
    user = user_result.scalar_one_or_none()

    if user is None or not user.is_active:
        raise ValueError("User account is unavailable.")

    if user.email.strip().lower() != invitation.email:
        raise ValueError("Invitation email does not match your account.")

    organization_result = await db.execute(
        select(Organization)
        .where(
            Organization.id == invitation.organization_id,
            Organization.is_active.is_(True),
        )
        .with_for_update()
    )
    organization = organization_result.scalar_one_or_none()

    if organization is None:
        raise ValueError("Organization is unavailable.")

    membership_result = await db.execute(
        select(OrganizationMembership)
        .where(
            OrganizationMembership.organization_id == invitation.organization_id,
            OrganizationMembership.user_id == user_id,
        )
        .with_for_update()
    )
    membership = membership_result.scalar_one_or_none()

    if membership is None:
        membership = OrganizationMembership(
            organization_id=invitation.organization_id,
            user_id=user_id,
            role=invitation.role,
            status="active",
        )
        db.add(membership)

    elif membership.status == "active":
        raise ValueError("You are already an active organization member.")

    elif membership.status == "suspended":
        raise ValueError("Your membership is suspended. Contact an organization admin.")

    else:
        membership.role = invitation.role
        membership.status = "active"
        membership.removed_at = None

    invitation.status = "accepted"
    invitation.accepted_by_user_id = user_id
    invitation.accepted_at = now

    await db.flush()

    return membership


async def revoke_organization_invitation(
    db: AsyncSession,
    organization_id: UUID,
    invitation_id: UUID,
    admin_user_id: UUID,
) -> bool:
    admin_result = await db.execute(
        select(OrganizationMembership)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == admin_user_id,
            OrganizationMembership.role == "admin",
            OrganizationMembership.status == "active",
        )
    )

    if admin_result.scalar_one_or_none() is None:
        raise ValueError("Admin access required.")

    invitation_result = await db.execute(
        select(OrganizationInvitation)
        .where(
            OrganizationInvitation.id == invitation_id,
            OrganizationInvitation.organization_id == organization_id,
        )
        .with_for_update()
    )

    invitation = invitation_result.scalar_one_or_none()

    if invitation is None:
        raise ValueError("Invitation not found.")

    if invitation.status != "pending":
        raise ValueError("Only pending invitations can be revoked.")

    now = datetime.now(UTC)

    if invitation.expires_at <= now:
        invitation.status = "expired"
        invitation.expired_at = now
        await db.flush()
        raise ValueError("Invitation has expired.")

    invitation.status = "revoked"
    invitation.revoked_at = now

    await db.flush()

    return True


async def get_organization_invitations(
    db: AsyncSession,
    organization_id: UUID,
    admin_user_id: UUID,
) -> list[OrganizationInvitation]:
    admin_result = await db.execute(
        select(OrganizationMembership)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == admin_user_id,
            OrganizationMembership.role == "admin",
            OrganizationMembership.status == "active",
        )
    )

    if admin_result.scalar_one_or_none() is None:
        raise ValueError("Admin access required.")

    result = await db.execute(
        select(OrganizationInvitation)
        .where(OrganizationInvitation.organization_id == organization_id)
        .order_by(OrganizationInvitation.created_at.desc())
    )

    return list(result.scalars().all())
