
BASE_URL = "/organizations"
AUTH_URL = "/auth"


def create_user(client, email="user@example.com", password="StrongPassword123!"):
    return client.post(
        f"{AUTH_URL}/signup",
        json={"email": email, "password": password},
    )


def login_user(client, email="user@example.com", password="StrongPassword123!"):
    return client.post(
        f"{AUTH_URL}/login",
        json={"email": email, "password": password},
    )


def get_auth_headers(client, email="user@example.com"):
    create_user(client, email=email)
    login_response = login_user(client, email=email)

    assert login_response.status_code == 200

    token = login_response.json()["access_token"]

    return {"Authorization": f"Bearer {token}"}


def create_organization(client, headers, name="My Organization", slug="my-organization"):
    return client.post(
        BASE_URL,
        json={"name": name, "slug": slug},
        headers=headers,
    )


# 1. Create organization successfully
def test_create_organization_success(client):
    headers = get_auth_headers(client)

    response = create_organization(client, headers)

    assert response.status_code == 201

    data = response.json()

    assert data["name"] == "My Organization"
    assert data["slug"] == "my-organization"
    assert data["is_active"] is True
    assert "id" in data


# 2. Create organization without authentication
def test_create_organization_without_token(client):
    response = create_organization(client, headers={})

    assert response.status_code in (401, 403)


# 3. Invalid organization input
def test_create_organization_invalid_input(client):
    headers = get_auth_headers(client)

    response = client.post(
        BASE_URL,
        json={
            "name": "A",
            "slug": "Invalid Slug!",
        },
        headers=headers,
    )

    assert response.status_code == 422


# 4. Duplicate organization slug
def test_create_organization_duplicate_slug(client):
    headers = get_auth_headers(client)

    first_response = create_organization(client, headers)

    assert first_response.status_code == 201

    second_response = create_organization(
        client,
        headers,
        name="Another Organization",
    )

    assert second_response.status_code == 409


# 5. List user's organizations
def test_list_organizations(client):
    headers = get_auth_headers(client)

    create_organization(client, headers)

    response = client.get(
        BASE_URL,
        headers=headers,
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["slug"] == "my-organization"


# 6. Retrieve organization successfully
def test_get_organization_success(client):
    headers = get_auth_headers(client)

    create_response = create_organization(client, headers)

    organization_id = create_response.json()["id"]

    response = client.get(
        f"{BASE_URL}/{organization_id}",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["id"] == organization_id


# 7. User cannot access another user's organization
def test_user_cannot_access_another_users_organization(client):
    first_headers = get_auth_headers(client, "user1@example.com")

    create_response = create_organization(
        client,
        first_headers,
        slug="first-organization",
    )

    organization_id = create_response.json()["id"]

    second_headers = get_auth_headers(client, "user2@example.com")

    response = client.get(
        f"{BASE_URL}/{organization_id}",
        headers=second_headers,
    )

    assert response.status_code == 404


# 8. Update organization as admin
def test_update_organization_success(client):
    headers = get_auth_headers(client)

    create_response = create_organization(client, headers)

    organization_id = create_response.json()["id"]

    response = client.patch(
        f"{BASE_URL}/{organization_id}",
        json={"name": "Updated Organization"},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Updated Organization"


# 9. User cannot update another user's organization
def test_user_cannot_update_another_users_organization(client):
    first_headers = get_auth_headers(client, "user1@example.com")

    create_response = create_organization(
        client,
        first_headers,
        slug="first-organization",
    )

    organization_id = create_response.json()["id"]

    second_headers = get_auth_headers(client, "user2@example.com")

    response = client.patch(
        f"{BASE_URL}/{organization_id}",
        json={"name": "Unauthorized Update"},
        headers=second_headers,
    )

    assert response.status_code == 404


# 10. Retrieve nonexistent organization
def test_get_nonexistent_organization(client):
    headers = get_auth_headers(client)

    response = client.get(
        f"{BASE_URL}/00000000-0000-0000-0000-000000000000",
        headers=headers,
    )

    assert response.status_code == 404


# 11. Invalid organization UUID
def test_get_organization_invalid_uuid(client):
    headers = get_auth_headers(client)

    response = client.get(
        f"{BASE_URL}/invalid-uuid",
        headers=headers,
    )

    assert response.status_code == 422


# 12. Update organization without authentication
def test_update_organization_without_token(client):
    headers = get_auth_headers(client)

    create_response = create_organization(client, headers)

    organization_id = create_response.json()["id"]

    response = client.patch(
        f"{BASE_URL}/{organization_id}",
        json={"name": "Unauthorized"},
    )

    assert response.status_code in (401, 403)
