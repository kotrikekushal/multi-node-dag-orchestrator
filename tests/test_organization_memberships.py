
import asyncio

from sqlalchemy import select

from conftest import TestSessionFactory
from orchestrator.db.models.organization_membership import OrganizationMembership
from orchestrator.db.models.user import User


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


def login_user(
    client,
    email="user@example.com",
    password="StrongPassword123!",
):
    return client.post(
        f"{AUTH_URL}/login",
        json={"email": email, "password": password},
    )


def get_auth_headers(client, email="user@example.com"):
    create_user(client, email=email)

    response = login_user(client, email=email)

    assert response.status_code == 200

    token = response.json()["access_token"]

    return {"Authorization": f"Bearer {token}"}


def create_organization(client, headers):
    return client.post(
        BASE_URL,
        json={
            "name": "Test Organization",
            "slug": "test-organization",
        },
        headers=headers,
    )


def create_organization_with_admin(client):
    headers = get_auth_headers(client)

    response = create_organization(client, headers)

    assert response.status_code == 201

    return headers, response.json()["id"]


def add_organization_member(
    client,
    organization_id,
    email="member@example.com",
    role="viewer",
):
    # Create the second user through the public signup API.
    response = create_user(client, email=email)

    assert response.status_code in (200, 201)

    async def create_membership():
        async with TestSessionFactory() as db:
            user_result = await db.execute(
                select(User).where(User.email == email)
            )
            user = user_result.scalar_one()

            membership = OrganizationMembership(
                user_id=user.id,
                organization_id=organization_id,
                role=role,
                status="active",
            )

            db.add(membership)
            await db.commit()

            return user.id

    return asyncio.run(create_membership())


# 1. List organization members
def test_list_organization_members(client):
    headers, organization_id = create_organization_with_admin(client)

    response = client.get(
        f"{BASE_URL}/{organization_id}/members",
        headers=headers,
    )

    assert response.status_code == 200

    members = response.json()

    assert len(members) == 1
    assert members[0]["role"] == "admin"
    assert members[0]["status"] == "active"


# 2. List members without authentication
def test_list_members_without_token(client):
    _, organization_id = create_organization_with_admin(client)

    response = client.get(
        f"{BASE_URL}/{organization_id}/members",
    )

    assert response.status_code in (401, 403)


# 3. User cannot list another organization's members
def test_user_cannot_list_another_organizations_members(client):
    first_headers, organization_id = create_organization_with_admin(client)

    second_headers = get_auth_headers(
        client,
        email="second@example.com",
    )

    response = client.get(
        f"{BASE_URL}/{organization_id}/members",
        headers=second_headers,
    )

    assert response.status_code == 404


# 4. Invalid organization UUID
def test_list_members_invalid_organization_uuid(client):
    headers = get_auth_headers(client)

    response = client.get(
        f"{BASE_URL}/invalid-uuid/members",
        headers=headers,
    )

    assert response.status_code == 422


# 5. Change member role successfully
def test_change_member_role_success(client):
    headers, organization_id = create_organization_with_admin(client)

    member_id = add_organization_member(
        client,
        organization_id,
    )

    response = client.patch(
        f"{BASE_URL}/{organization_id}/members/{member_id}/role",
        json={"role": "operator"},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["user_id"] == str(member_id)
    assert response.json()["role"] == "operator"


# 6. Reject invalid member role
def test_change_member_role_invalid_role(client):
    headers, organization_id = create_organization_with_admin(client)

    member_id = add_organization_member(
        client,
        organization_id,
    )

    response = client.patch(
        f"{BASE_URL}/{organization_id}/members/{member_id}/role",
        json={"role": "superadmin"},
        headers=headers,
    )

    assert response.status_code == 422


# 7. Suspend member successfully
def test_suspend_member_success(client):
    headers, organization_id = create_organization_with_admin(client)

    member_id = add_organization_member(
        client,
        organization_id,
    )

    response = client.patch(
        f"{BASE_URL}/{organization_id}/members/{member_id}/suspend",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["status"] == "suspended"


# 8. Remove member successfully
def test_remove_member_success(client):
    headers, organization_id = create_organization_with_admin(client)

    member_id = add_organization_member(
        client,
        organization_id,
    )

    response = client.delete(
        f"{BASE_URL}/{organization_id}/members/{member_id}",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["status"] == "removed"
    assert response.json()["removed_at"] is not None


# 9. Reactivate removed member successfully
def test_reactivate_member_success(client):
    headers, organization_id = create_organization_with_admin(client)

    member_id = add_organization_member(
        client,
        organization_id,
    )

    remove_response = client.delete(
        f"{BASE_URL}/{organization_id}/members/{member_id}",
        headers=headers,
    )

    assert remove_response.status_code == 200

    response = client.patch(
        f"{BASE_URL}/{organization_id}/members/{member_id}/reactivate",
        json={"role": "operator"},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["status"] == "active"
    assert response.json()["role"] == "operator"
    assert response.json()["removed_at"] is None


# 10. Cannot demote the last active admin
def test_cannot_demote_last_active_admin(client):
    headers, organization_id = create_organization_with_admin(client)

    admin_id = asyncio.run(
        get_user_id("user@example.com")
    )

    response = client.patch(
        f"{BASE_URL}/{organization_id}/members/{admin_id}/role",
        json={"role": "viewer"},
        headers=headers,
    )

    assert response.status_code == 409


# 11. Cannot suspend the last active admin
def test_cannot_suspend_last_active_admin(client):
    headers, organization_id = create_organization_with_admin(client)

    admin_id = asyncio.run(
        get_user_id("user@example.com")
    )

    response = client.patch(
        f"{BASE_URL}/{organization_id}/members/{admin_id}/suspend",
        headers=headers,
    )

    assert response.status_code == 409


# 12. Cannot remove the last active admin
def test_cannot_remove_last_active_admin(client):
    headers, organization_id = create_organization_with_admin(client)

    admin_id = asyncio.run(
        get_user_id("user@example.com")
    )

    response = client.delete(
        f"{BASE_URL}/{organization_id}/members/{admin_id}",
        headers=headers,
    )

    assert response.status_code == 409


async def get_user_id(email):
    async with TestSessionFactory() as db:
        result = await db.execute(
            select(User.id).where(User.email == email)
        )
        return result.scalar_one()
