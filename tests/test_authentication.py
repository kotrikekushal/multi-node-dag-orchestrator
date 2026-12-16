
import pytest
import jwt

BASE_URL = "/auth"


def create_user(client, email="user@example.com", password="StrongPassword123!"):
    return client.post(
        f"{BASE_URL}/signup",
        json={
            "email": email,
            "password": password,
        },
    )


def login_user(client, email="user@example.com", password="StrongPassword123!"):
    return client.post(
        f"{BASE_URL}/login",
        json={
            "email": email,
            "password": password,
        },
    )


# 1. User registration
def test_signup_success(client):
    response = create_user(client)

    assert response.status_code == 201
    assert response.json()["email"] == "user@example.com"


# 2. Duplicate email registration
def test_signup_duplicate_email(client):
    create_user(client)

    response = create_user(client)

    assert response.status_code == 409


# 3. Invalid signup input
def test_signup_invalid_email(client):
    response = client.post(
        f"{BASE_URL}/signup",
        json={
            "email": "invalid-email",
            "password": "StrongPassword123!",
        },
    )

    assert response.status_code == 422


# 4. Login with correct credentials
def test_login_success(client):
    create_user(client)

    response = login_user(client)

    assert response.status_code == 200

    data = response.json()

    assert "access_token" in data
    assert "refresh_token" in data
    assert data["token_type"] == "bearer"


# 5. Login with incorrect password
def test_login_wrong_password(client):
    create_user(client)

    response = login_user(
        client,
        password="WrongPassword123!",
    )

    assert response.status_code == 401


# 6. Login with unknown email
def test_login_unknown_user(client):
    response = login_user(
        client,
        email="unknown@example.com",
    )

    assert response.status_code == 401


# 7. Access protected endpoint with valid JWT
def test_access_with_valid_token(client):
    create_user(client)
    login_response = login_user(client)

    access_token = login_response.json()["access_token"]

    response = client.get(
        f"{BASE_URL}/sessions",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 200


# 8. Access protected endpoint without JWT
def test_access_without_token(client):
    response = client.get(f"{BASE_URL}/sessions")

    assert response.status_code in (401, 403)


# 9. Refresh token successfully
def test_refresh_token_success(client):
    create_user(client)
    login_response = login_user(client)

    refresh_token = login_response.json()["refresh_token"]

    response = client.post(
        f"{BASE_URL}/refresh",
        json={"refresh_token": refresh_token},
    )

    assert response.status_code == 200

    data = response.json()

    assert "access_token" in data
    assert "refresh_token" in data
    assert data["refresh_token"] != refresh_token


# 10. Reuse old refresh token
def test_refresh_token_reuse(client):
    create_user(client)
    login_response = login_user(client)

    old_refresh_token = login_response.json()["refresh_token"]

    first_response = client.post(
        f"{BASE_URL}/refresh",
        json={"refresh_token": old_refresh_token},
    )

    assert first_response.status_code == 200

    second_response = client.post(
        f"{BASE_URL}/refresh",
        json={"refresh_token": old_refresh_token},
    )

    assert second_response.status_code == 401


# 11. List active sessions
def test_list_active_sessions(client):
    create_user(client)
    login_response = login_user(client)

    access_token = login_response.json()["access_token"]

    response = client.get(
        f"{BASE_URL}/sessions",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 200
    assert len(response.json()) >= 1


# 12. Logout current session
def test_logout_current_session(client):
    create_user(client)
    login_response = login_user(client)

    access_token = login_response.json()["access_token"]

    response = client.post(
        f"{BASE_URL}/logout",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 200

    protected_response = client.get(
        f"{BASE_URL}/sessions",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert protected_response.status_code == 401


# 13. Logout all sessions
def test_logout_all_sessions(client):
    create_user(client)

    first_login = login_user(client)
    second_login = login_user(client)

    access_token = first_login.json()["access_token"]

    response = client.post(
        f"{BASE_URL}/logout-all",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 200
    assert response.json()["revoked_sessions"] >= 2

    second_access_token = second_login.json()["access_token"]

    protected_response = client.get(
        f"{BASE_URL}/sessions",
        headers={
            "Authorization": f"Bearer {second_access_token}",
        },
    )

    assert protected_response.status_code == 401


# 14. Revoke individual session
def test_revoke_individual_session(client):
    create_user(client)

    first_login = login_user(client)
    second_login = login_user(client)

    first_token = first_login.json()["access_token"]
    second_token = second_login.json()["access_token"]

    # Extract the session ID belonging to the first login.
    first_payload = jwt.decode(
        first_token,
        options={"verify_signature": False},
    )
    first_session_id = first_payload["sid"]

    revoke_response = client.delete(
        f"{BASE_URL}/sessions/{first_session_id}",
        headers={
            "Authorization": f"Bearer {first_token}",
        },
    )

    assert revoke_response.status_code == 200

    # First session must now be rejected.
    first_response = client.get(
        f"{BASE_URL}/sessions",
        headers={
            "Authorization": f"Bearer {first_token}",
        },
    )

    assert first_response.status_code == 401

    # Second session must remain active.
    second_response = client.get(
        f"{BASE_URL}/sessions",
        headers={
            "Authorization": f"Bearer {second_token}",
        },
    )

    assert second_response.status_code == 200



# 15. User cannot revoke another user's session
def test_user_cannot_revoke_another_users_session(client):
    create_user(client, email="user1@example.com")
    first_login = login_user(client, email="user1@example.com")

    create_user(client, email="user2@example.com")
    second_login = login_user(client, email="user2@example.com")

    first_token = first_login.json()["access_token"]
    second_token = second_login.json()["access_token"]

    sessions_response = client.get(
        f"{BASE_URL}/sessions",
        headers={
            "Authorization": f"Bearer {second_token}",
        },
    )

    session_id = sessions_response.json()[0]["id"]

    response = client.delete(
        f"{BASE_URL}/sessions/{session_id}",
        headers={
            "Authorization": f"Bearer {first_token}",
        },
    )

    assert response.status_code == 404
