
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
    response = client.post(
        f"{BASE_URL}/{organization_id}/workflows",
        json={
            "name": "Data Processing",
            "description": "Process customer data",
        },
        headers=headers,
    )

    assert response.status_code == 201

    return response.json()["id"]


def valid_definition():
    return {
        "name": "Data Processing",
        "description": "Process customer data",
        "nodes": [
            {
                "node_id": "extract",
                "name": "Extract Data",
                "task_type": "data.extract",
                "config": {},
                "dependencies": [],
                "timeout_seconds": 300,
                "max_retries": 3,
            },
            {
                "node_id": "transform",
                "name": "Transform Data",
                "task_type": "data.transform",
                "config": {},
                "dependencies": ["extract"],
                "timeout_seconds": 300,
                "max_retries": 3,
            },
        ],
    }


def create_workflow_version(
    client,
    headers,
    organization_id,
    workflow_id,
):
    return client.post(
        f"{BASE_URL}/{organization_id}/workflows/{workflow_id}/versions",
        json={
            "definition": valid_definition(),
        },
        headers=headers,
    )


# 1. Create workflow version successfully
def test_create_workflow_version(client):
    headers, organization_id = create_organization_with_admin(client)

    workflow_id = create_workflow(
        client,
        headers,
        organization_id,
    )

    response = create_workflow_version(
        client,
        headers,
        organization_id,
        workflow_id,
    )

    assert response.status_code == 201

    data = response.json()

    assert data["workflow_id"] == workflow_id
    assert data["version_number"] == 1
    assert data["status"] == "draft"
    assert data["definition"]["name"] == "Data Processing"
    assert "id" in data
    assert "created_at" in data


# 2. Create sequential workflow versions
def test_create_sequential_workflow_versions(client):
    headers, organization_id = create_organization_with_admin(client)

    workflow_id = create_workflow(
        client,
        headers,
        organization_id,
    )

    first_response = create_workflow_version(
        client,
        headers,
        organization_id,
        workflow_id,
    )
    assert first_response.status_code == 201

    second_response = create_workflow_version(
        client,
        headers,
        organization_id,
        workflow_id,
    )
    assert second_response.status_code == 201

    assert first_response.json()["version_number"] == 1
    assert second_response.json()["version_number"] == 2


# 3. List workflow versions
def test_list_workflow_versions(client):
    headers, organization_id = create_organization_with_admin(client)

    workflow_id = create_workflow(
        client,
        headers,
        organization_id,
    )

    create_workflow_version(
        client,
        headers,
        organization_id,
        workflow_id,
    )

    response = client.get(
        f"{BASE_URL}/{organization_id}/workflows/{workflow_id}/versions",
        headers=headers,
    )

    assert response.status_code == 200

    versions = response.json()

    assert len(versions) == 1
    assert versions[0]["version_number"] == 1


# 4. Retrieve a specific workflow version
def test_get_workflow_version(client):
    headers, organization_id = create_organization_with_admin(client)

    workflow_id = create_workflow(
        client,
        headers,
        organization_id,
    )

    create_response = create_workflow_version(
        client,
        headers,
        organization_id,
        workflow_id,
    )
    version_id = create_response.json()["id"]

    response = client.get(
        f"{BASE_URL}/{organization_id}/workflows/{workflow_id}/versions/{version_id}",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["id"] == version_id
    assert response.json()["version_number"] == 1


# 5. Publish a workflow version
def test_publish_workflow_version(client):
    headers, organization_id = create_organization_with_admin(client)

    workflow_id = create_workflow(
        client,
        headers,
        organization_id,
    )

    create_response = create_workflow_version(
        client,
        headers,
        organization_id,
        workflow_id,
    )
    version_id = create_response.json()["id"]

    response = client.post(
        f"{BASE_URL}/{organization_id}/workflows/{workflow_id}/versions/{version_id}/publish",
        headers=headers,
    )

    assert response.status_code == 200

    data = response.json()

    assert data["id"] == version_id
    assert data["status"] == "published"
    assert data["published_at"] is not None

    workflow_response = client.get(
        f"{BASE_URL}/{organization_id}/workflows/{workflow_id}",
        headers=headers,
    )

    assert workflow_response.status_code == 200
    assert workflow_response.json()["status"] == "active"


# 6. Reject invalid DAG during version creation
def test_create_version_with_invalid_dag(client):
    headers, organization_id = create_organization_with_admin(client)

    workflow_id = create_workflow(
        client,
        headers,
        organization_id,
    )

    invalid_definition = {
        "name": "Invalid Workflow",
        "description": "Contains an unknown dependency",
        "nodes": [
            {
                "node_id": "extract",
                "name": "Extract Data",
                "task_type": "data.extract",
                "config": {},
                "dependencies": ["missing-node"],
                "timeout_seconds": 300,
                "max_retries": 3,
            },
        ],
    }

    response = client.post(
        f"{BASE_URL}/{organization_id}/workflows/{workflow_id}/versions",
        json={"definition": invalid_definition},
        headers=headers,
    )

    assert response.status_code == 400
    assert "Invalid workflow DAG" in response.json()["detail"]


# 7. Reject retrieving a nonexistent version
def test_get_nonexistent_workflow_version(client):
    headers, organization_id = create_organization_with_admin(client)

    workflow_id = create_workflow(
        client,
        headers,
        organization_id,
    )

    nonexistent_version_id = (
        "00000000-0000-0000-0000-000000000001"
    )

    response = client.get(
        f"{BASE_URL}/{organization_id}/workflows/{workflow_id}/versions/{nonexistent_version_id}",
        headers=headers,
    )

    assert response.status_code == 404


# 8. Reject publishing an already published version
def test_cannot_publish_version_twice(client):
    headers, organization_id = create_organization_with_admin(client)

    workflow_id = create_workflow(
        client,
        headers,
        organization_id,
    )

    create_response = create_workflow_version(
        client,
        headers,
        organization_id,
        workflow_id,
    )
    version_id = create_response.json()["id"]

    publish_url = (
        f"{BASE_URL}/{organization_id}/workflows/"
        f"{workflow_id}/versions/{version_id}/publish"
    )

    first_response = client.post(
        publish_url,
        headers=headers,
    )
    assert first_response.status_code == 200

    second_response = client.post(
        publish_url,
        headers=headers,
    )

    assert second_response.status_code == 400
    assert second_response.json()["detail"] == (
        "Workflow version is already published"
    )


# 9. Reject version creation without authentication
def test_create_workflow_version_without_token(client):
    headers, organization_id = create_organization_with_admin(client)

    workflow_id = create_workflow(
        client,
        headers,
        organization_id,
    )

    response = client.post(
        f"{BASE_URL}/{organization_id}/workflows/{workflow_id}/versions",
        json={"definition": valid_definition()},
    )

    assert response.status_code == 401
