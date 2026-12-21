
import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from conftest import TestSessionFactory
from orchestrator.db.models.organization_invitation import OrganizationInvitation
from orchestrator.db.models.organization_membership import OrganizationMembership
from orchestrator.db.models.user import User
from orchestrator.services.organization_invitation_service import (
    accept_organization_invitation,
    create_organization_invitation,
    get_organization_invitations,
    revoke_organization_invitation,
)


BASE_URL = "/organizations"
AUTH_URL = "/auth"


def create_user(
    client,
    email="user@example.com",
    password="StrongPassword123!",
):
    return client.post(
        f"{AUTH_URL}/signup",
        json={"email": email, "password": password},
    )


def get_auth_headers(client, email="user@example.com"):
    response = create_user(client, email=email)
    assert response.status_code in (200, 201)

    response = client.post(
        f"{AUTH_URL}/login",
        json={"email": email, "password": "StrongPassword123!"},
    )

    assert response.status_code == 200

    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def create_organization_with_admin(client):
    headers = get_auth_headers(client)

    response = client.post(
        BASE_URL,
        json={
            "name": "Test Organization",
            "slug": "test-organization",
        },
        headers=headers,
    )

    assert response.status_code == 201

    return headers, response.json()["id"]


async def get_user_id(email):
    async with TestSessionFactory() as db:
        result = await db.execute(
            select(User.id).where(User.email == email)
        )
        return result.scalar_one()


async def create_invitation_directly(
    organization_id,
    inviter_user_id,
    email="member@example.com",
    role="viewer",
):
    async with TestSessionFactory() as db:
        invitation, token = await create_organization_invitation(
            db=db,
            organization_id=organization_id,
            inviter_user_id=inviter_user_id,
            email=email,
            role=role,
        )
        await db.commit()
        return invitation.id, token


# 1. Create invitation successfully
def test_create_organization_invitation(client):
    _, organization_id = create_organization_with_admin(client)

    inviter_id = asyncio.run(get_user_id("user@example.com"))

    invitation_id, token = asyncio.run(
        create_invitation_directly(
            organization_id,
            inviter_id,
        )
    )

    assert invitation_id is not None
    assert token is not None
    assert len(token) >= 32


# 2. List organization invitations
def test_get_organization_invitations(client):
    _, organization_id = create_organization_with_admin(client)

    inviter_id = asyncio.run(get_user_id("user@example.com"))

    asyncio.run(
        create_invitation_directly(
            organization_id,
            inviter_id,
        )
    )

    async def get_invitations():
        async with TestSessionFactory() as db:
            return await get_organization_invitations(
                db=db,
                organization_id=organization_id,
                admin_user_id=inviter_id,
            )

    invitations = asyncio.run(get_invitations())

    assert len(invitations) == 1
    assert invitations[0].email == "member@example.com"
    assert invitations[0].role == "viewer"
    assert invitations[0].status == "pending"


# 3. Reject invitation listing by non-admin
def test_get_invitations_without_admin_access(client):
    _, organization_id = create_organization_with_admin(client)

    headers = get_auth_headers(
        client,
        email="second@example.com",
    )
    non_admin_id = asyncio.run(get_user_id("second@example.com"))

    async def get_invitations():
        async with TestSessionFactory() as db:
            return await get_organization_invitations(
                db=db,
                organization_id=organization_id,
                admin_user_id=non_admin_id,
            )

    with pytest.raises(ValueError, match="Admin access required"):
        asyncio.run(get_invitations())


# 4. Accept invitation successfully
def test_accept_organization_invitation(client):
    _, organization_id = create_organization_with_admin(client)

    member_email = "member@example.com"
    get_auth_headers(client, email=member_email)

    inviter_id = asyncio.run(get_user_id("user@example.com"))
    member_id = asyncio.run(get_user_id(member_email))

    _, token = asyncio.run(
        create_invitation_directly(
            organization_id,
            inviter_id,
            email=member_email,
            role="operator",
        )
    )

    async def accept_invitation():
        async with TestSessionFactory() as db:
            membership = await accept_organization_invitation(
                db=db,
                token=token,
                user_id=member_id,
            )
            await db.commit()
            return membership

    membership = asyncio.run(accept_invitation())

    assert membership.user_id == member_id
    assert str(membership.organization_id) == organization_id
    assert membership.role == "operator"
    assert membership.status == "active"


# 5. Reject invalid invitation token
def test_accept_invitation_with_invalid_token(client):
    _, organization_id = create_organization_with_admin(client)

    get_auth_headers(client, email="member@example.com")
    member_id = asyncio.run(get_user_id("member@example.com"))

    async def accept_invitation():
        async with TestSessionFactory() as db:
            return await accept_organization_invitation(
                db=db,
                token="invalid-token-" + "x" * 32,
                user_id=member_id,
            )

    with pytest.raises(ValueError, match="Invalid invitation token"):
        asyncio.run(accept_invitation())


# 6. Reject invitation when email does not match
def test_accept_invitation_email_mismatch(client):
    _, organization_id = create_organization_with_admin(client)

    get_auth_headers(client, email="member@example.com")
    get_auth_headers(client, email="another@example.com")

    inviter_id = asyncio.run(get_user_id("user@example.com"))
    another_user_id = asyncio.run(get_user_id("another@example.com"))

    _, token = asyncio.run(
        create_invitation_directly(
            organization_id,
            inviter_id,
            email="member@example.com",
        )
    )

    async def accept_invitation():
        async with TestSessionFactory() as db:
            return await accept_organization_invitation(
                db=db,
                token=token,
                user_id=another_user_id,
            )

    with pytest.raises(ValueError, match="Invitation email does not match"):
        asyncio.run(accept_invitation())


# 7. Reject duplicate pending invitation
def test_reject_duplicate_pending_invitation(client):
    _, organization_id = create_organization_with_admin(client)

    inviter_id = asyncio.run(get_user_id("user@example.com"))

    asyncio.run(
        create_invitation_directly(
            organization_id,
            inviter_id,
        )
    )

    async def create_duplicate():
        async with TestSessionFactory() as db:
            return await create_organization_invitation(
                db=db,
                organization_id=organization_id,
                inviter_user_id=inviter_id,
                email="member@example.com",
                role="operator",
            )

    with pytest.raises(ValueError, match="pending invitation already exists"):
        asyncio.run(create_duplicate())


# 8. Revoke invitation successfully
def test_revoke_organization_invitation(client):
    _, organization_id = create_organization_with_admin(client)

    inviter_id = asyncio.run(get_user_id("user@example.com"))

    invitation_id, _ = asyncio.run(
        create_invitation_directly(
            organization_id,
            inviter_id,
        )
    )

    async def revoke_invitation():
        async with TestSessionFactory() as db:
            result = await revoke_organization_invitation(
                db=db,
                organization_id=organization_id,
                invitation_id=invitation_id,
                admin_user_id=inviter_id,
            )
            await db.commit()
            return result

    result = asyncio.run(revoke_invitation())

    assert result is True

    async def get_invitation():
        async with TestSessionFactory() as db:
            invitation = await db.get(
                OrganizationInvitation,
                invitation_id,
            )
            return invitation.status

    assert asyncio.run(get_invitation()) == "revoked"


# 9. Reject revocation by non-admin
def test_revoke_invitation_without_admin_access(client):
    _, organization_id = create_organization_with_admin(client)

    get_auth_headers(client, email="second@example.com")

    inviter_id = asyncio.run(get_user_id("user@example.com"))
    non_admin_id = asyncio.run(get_user_id("second@example.com"))

    invitation_id, _ = asyncio.run(
        create_invitation_directly(
            organization_id,
            inviter_id,
        )
    )

    async def revoke_invitation():
        async with TestSessionFactory() as db:
            return await revoke_organization_invitation(
                db=db,
                organization_id=organization_id,
                invitation_id=invitation_id,
                admin_user_id=non_admin_id,
            )

    with pytest.raises(ValueError, match="Admin access required"):
        asyncio.run(revoke_invitation())


# 10. Reject accepting an already revoked invitation
def test_accept_revoked_invitation(client):
    _, organization_id = create_organization_with_admin(client)

    get_auth_headers(client, email="member@example.com")

    inviter_id = asyncio.run(get_user_id("user@example.com"))
    member_id = asyncio.run(get_user_id("member@example.com"))

    invitation_id, token = asyncio.run(
        create_invitation_directly(
            organization_id,
            inviter_id,
        )
    )

    async def revoke_invitation():
        async with TestSessionFactory() as db:
            await revoke_organization_invitation(
                db=db,
                organization_id=organization_id,
                invitation_id=invitation_id,
                admin_user_id=inviter_id,
            )
            await db.commit()

    asyncio.run(revoke_invitation())

    async def accept_invitation():
        async with TestSessionFactory() as db:
            return await accept_organization_invitation(
                db=db,
                token=token,
                user_id=member_id,
            )

    with pytest.raises(ValueError, match="no longer pending"):
        asyncio.run(accept_invitation())

# 10. Reject accepting an already revoked invitation
def test_accept_revoked_invitation(client):
    _, organization_id = create_organization_with_admin(client)

    get_auth_headers(client, email="member@example.com")

    inviter_id = asyncio.run(get_user_id("user@example.com"))
    member_id = asyncio.run(get_user_id("member@example.com"))

    invitation_id, token = asyncio.run(
        create_invitation_directly(
            organization_id,
            inviter_id,
        )
    )

    async def revoke_invitation():
        async with TestSessionFactory() as db:
            await revoke_organization_invitation(
                db=db,
                organization_id=organization_id,
                invitation_id=invitation_id,
                admin_user_id=inviter_id,
            )
            await db.commit()

    asyncio.run(revoke_invitation())

    async def accept_invitation():
        async with TestSessionFactory() as db:
            return await accept_organization_invitation(
                db=db,
                token=token,
                user_id=member_id,
            )

    with pytest.raises(ValueError, match="no longer pending"):
        asyncio.run(accept_invitation())