import uuid
from datetime import UTC, datetime

import httpx
import pytest

from app.models.user import User
from app.modules.journeys.service import attach_official_context


async def _register(http: httpx.AsyncClient, login: str) -> str:
    response = await http.post(
        "/api/v1/auth/register",
        json={"login_id": login, "password": "a-long-password"},
    )
    assert response.status_code == 201
    return response.json()["access_token"]


@pytest.fixture
async def http(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


async def test_a_user_cannot_read_another_users_journey(http) -> None:
    owner = await _register(http, "owner@example.com")
    other = await _register(http, "other@example.com")
    created = await http.post(
        "/api/v1/journeys",
        json={},
        headers={"Authorization": f"Bearer {owner}"},
    )
    assert created.status_code == 201
    assert created.json()["fee_inr"] is None
    journey_id = created.json()["journey_id"]
    hidden = await http.get(
        f"/api/v1/journeys/{journey_id}",
        headers={"Authorization": f"Bearer {other}"},
    )
    assert hidden.status_code == 404
    assert hidden.json()["code"] == "not_found"
    leaked = await http.post(
        "/api/v1/journeys",
        json={"fee_inr": 10, "connector_id": "fake"},
        headers={"Authorization": f"Bearer {owner}"},
    )
    assert leaked.status_code == 422


async def test_consent_http_uses_server_context_and_requires_verification(app, http) -> None:
    token = await _register(http, "owner@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    created = await http.post("/api/v1/journeys", json={}, headers=headers)
    journey_id = created.json()["journey_id"]
    denied = await http.post(f"/api/v1/journeys/{journey_id}/consent", json={}, headers=headers)
    assert denied.status_code == 403
    priced = await http.post(
        f"/api/v1/journeys/{journey_id}/consent",
        json={"fee_inr": 1},
        headers=headers,
    )
    assert priced.status_code == 422

    maker = app.state.sessionmaker
    async with maker() as session:
        me = await http.get("/api/v1/users/me", headers=headers)
        user = await session.get(User, uuid.UUID(me.json()["user_id"]))
        assert user is not None
        user.identity_verified = True
        user.updated_at = datetime.now(UTC)
        await attach_official_context(
            session,
            user=user,
            journey_id=uuid.UUID(journey_id),
            service_version="income-v1",
            destination_origin="https://edistrict.delhigovt.nic.in/form",
            connector_id="delhi-api",
            fee_inr=15,
            application_payload_hash="abc123",
            document_ids=("doc-1",),
            consent_text_version="consent-v1",
            pinned_origins=("https://edistrict.delhigovt.nic.in",),
        )
        await session.commit()

    accepted = await http.post(f"/api/v1/journeys/{journey_id}/consent", json={}, headers=headers)
    assert accepted.status_code == 201
    assert accepted.json()["consent_status"] == "active"
    again = await http.post(f"/api/v1/journeys/{journey_id}/consent", json={}, headers=headers)
    assert again.status_code == 409
