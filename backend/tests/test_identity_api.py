import httpx
import pytest


@pytest.fixture
async def http(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


async def test_register_login_and_logout(http) -> None:
    created = await http.post(
        "/api/v1/auth/register",
        json={"login_id": "sahil@example.com", "password": "a-long-password"},
    )
    assert created.status_code == 201
    body = created.json()
    assert body["identity_verified"] is False
    assert "password" not in body
    token = body["access_token"]
    me = await http.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["login_id"] == "sahil@example.com"
    logged_out = await http.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert logged_out.status_code == 204
    again = await http.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})
    assert again.status_code == 401


async def test_register_rejects_client_owned_flags_and_short_passwords(http) -> None:
    extra = await http.post(
        "/api/v1/auth/register",
        json={
            "login_id": "sahil@example.com",
            "password": "a-long-password",
            "identity_verified": True,
        },
    )
    assert extra.status_code == 422
    short = await http.post(
        "/api/v1/auth/register",
        json={"login_id": "sahil@example.com", "password": "short"},
    )
    assert short.status_code == 422
    unknown = await http.post(
        "/api/v1/auth/login",
        json={"login_id": "missing@example.com", "password": "a-long-password"},
    )
    wrong = await http.post(
        "/api/v1/auth/login",
        json={"login_id": "sahil@example.com", "password": "wrong-long-password"},
    )
    assert unknown.status_code == 401
    assert wrong.status_code == 401
    assert unknown.json() == wrong.json()
