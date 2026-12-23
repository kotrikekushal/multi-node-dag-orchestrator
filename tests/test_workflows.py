
BASE_URL = "/organizations"
AUTH_URL = "/auth"


def create_user(client, email="user@example.com"):
    return client.post(
        f"{AUTH_URL}/signup",
        json={
            "email": email,
            "password": "StrongPassword123!",
        },
    )


def get_auth_headers(client, email="user@example.com"):
    response = create_user(client, email=email)
    assert response.status_code in (200, 201)

    response = client.post(
        f"{AUTH_URL}/login",
        json={
            "email": email,
            "password": "StrongPassword123!",
        },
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


def create_workflow(client, headers, organization_id):
    return client.post(
        f"{BASE_URL}/{organization_id}/workflows",
        json={
            "name": "Data Processing",
            "description": "Process customer data",
        },
        headers=headers,
    )


# 1. Create workflow successfully
def test_create_workflow(client):
    headers, organization_id = create_organization_with_admin(client)

    response = create_workflow(
        client,
        headers,
        organization_id,
    )

    assert response.status_code == 201

    data = response.json()

    assert data["name"] == "Data Processing"
    assert data["description"] == "Process customer data"
    assert data["organization_id"] == organization_id
    assert data["status"] == "draft"
    assert "id" in data
    assert "created_at" in data
    assert "updated_at" in data


# 2. Reject workflow creation without authentication
def test_create_workflow_without_token(client):
    _, organization_id = create_organization_with_admin(client)

    response = client.post(
        f"{BASE_URL}/{organization_id}/workflows",
        json={
            "name": "Unauthorized Workflow",
            "description": "Should not be created",
        },
    )

    assert response.status_code == 401


# 3. Reject invalid workflow input
def test_create_workflow_with_invalid_input(client):
    headers, organization_id = create_organization_with_admin(client)

    response = client.post(
        f"{BASE_URL}/{organization_id}/workflows",
        json={
            "name": "",
            "description": "Invalid workflow",
        },
        headers=headers,
    )

    assert response.status_code == 422


# 4. List workflows
def test_list_workflows(client):
    headers, organization_id = create_organization_with_admin(client)

    create_response = create_workflow(
        client,
        headers,
        organization_id,
    )
    assert create_response.status_code == 201

    response = client.get(
        f"{BASE_URL}/{organization_id}/workflows",
        headers=headers,
    )

    assert response.status_code == 200

    workflows = response.json()

    assert len(workflows) == 1
    assert workflows[0]["name"] == "Data Processing"


# 5. Retrieve a workflow
def test_get_workflow(client):
    headers, organization_id = create_organization_with_admin(client)

    create_response = create_workflow(
        client,
        headers,
        organization_id,
    )
    workflow_id = create_response.json()["id"]

    response = client.get(
        f"{BASE_URL}/{organization_id}/workflows/{workflow_id}",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["id"] == workflow_id
    assert response.json()["name"] == "Data Processing"


# 6. Update workflow successfully
def test_update_workflow(client):
    headers, organization_id = create_organization_with_admin(client)

    create_response = create_workflow(
        client,
        headers,
        organization_id,
    )
    workflow_id = create_response.json()["id"]

    response = client.patch(
        f"{BASE_URL}/{organization_id}/workflows/{workflow_id}",
        json={
            "name": "Updated Workflow",
            "description": "Updated description",
        },
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Updated Workflow"
    assert response.json()["description"] == "Updated description"


# 7. Reject an empty workflow update
def test_update_workflow_without_fields(client):
    headers, organization_id = create_organization_with_admin(client)

    create_response = create_workflow(
        client,
        headers,
        organization_id,
    )
    workflow_id = create_response.json()["id"]

    response = client.patch(
        f"{BASE_URL}/{organization_id}/workflows/{workflow_id}",
        json={},
        headers=headers,
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "At least one field must be provided"


# 8. Archive workflow successfully
def test_archive_workflow(client):
    headers, organization_id = create_organization_with_admin(client)

    create_response = create_workflow(
        client,
        headers,
        organization_id,
    )
    workflow_id = create_response.json()["id"]

    response = client.delete(
        f"{BASE_URL}/{organization_id}/workflows/{workflow_id}",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["status"] == "archived"


# 9. Reject retrieving a nonexistent workflow
def test_get_nonexistent_workflow(client):
    headers, organization_id = create_organization_with_admin(client)

    nonexistent_workflow_id = (
        "00000000-0000-0000-0000-000000000001"
    )

    response = client.get(
        f"{BASE_URL}/{organization_id}/workflows/{nonexistent_workflow_id}",
        headers=headers,
    )

    assert response.status_code == 404


# 10. Reject workflow access from another organization
def test_cannot_access_another_organization_workflow(client):
    headers, organization_id = create_organization_with_admin(client)

    create_response = create_workflow(
        client,
        headers,
        organization_id,
    )
    workflow_id = create_response.json()["id"]

    second_headers = get_auth_headers(
        client,
        email="second@example.com",
    )

    second_organization_response = client.post(
        BASE_URL,
        json={
            "name": "Second Organization",
            "slug": "second-organization",
        },
        headers=second_headers,
    )
    assert second_organization_response.status_code == 201

    second_organization_id = second_organization_response.json()["id"]

    response = client.get(
        f"{BASE_URL}/{second_organization_id}/workflows/{workflow_id}",
        headers=second_headers,
    )

    assert response.status_code == 404
