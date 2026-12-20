"""Doctor registration isolation tests."""
from fastapi.testclient import TestClient


def _register(client: TestClient, username: str, email: str) -> str:
    response = client.post(
        "/api/v1/platform/auth/register",
        json={
            "full_name": username.title(),
            "username": username,
            "email": email,
            "password": "securepass",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["access_token"]


def test_doctor_sees_only_own_clients(platform_client: TestClient):
    token_a = _register(platform_client, "doctora", "a@example.com")
    token_b = _register(platform_client, "doctorb", "b@example.com")

    created = platform_client.post(
        "/api/v1/platform/clients",
        json={"name": "Asha Client"},
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert created.status_code == 201, created.text
    client_id = created.json()["id"]

    list_a = platform_client.get(
        "/api/v1/platform/clients",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert list_a.status_code == 200
    assert any(item["id"] == client_id for item in list_a.json())

    list_b = platform_client.get(
        "/api/v1/platform/clients",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert list_b.status_code == 200
    assert all(item["id"] != client_id for item in list_b.json())

    hidden = platform_client.get(
        f"/api/v1/platform/clients/{client_id}",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert hidden.status_code == 404

    visible = platform_client.get(
        f"/api/v1/platform/clients/{client_id}",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert visible.status_code == 200
    assert visible.json()["name"] == "Asha Client"
