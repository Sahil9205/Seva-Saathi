import uuid
from datetime import UTC, datetime

import httpx

from app.models.user import User
from app.modules.registry.service import register_service_version, verify_service_version

ORIGIN = "https://edistrict.delhigovt.nic.in"


async def _register(http: httpx.AsyncClient, login: str) -> str:
    response = await http.post(
        "/api/v1/auth/register",
        json={"login_id": login, "password": "a-long-password"},
    )
    assert response.status_code == 201
    return response.json()["access_token"]


async def _seed(app) -> None:
    today = datetime.now(UTC).date()
    maker = app.state.sessionmaker
    async with maker() as session:
        await register_service_version(
            session,
            environment="local",
            service_id="dl-income",
            version="2026-1",
            display_name="Income certificate",
            jurisdiction="Delhi",
            source_ref="delhi-revenue-circular-2024",
            fee_inr=15,
            max_age_days=30,
            connector_id="delhi-api",
            connector_kind="official_api",
            destination_origin=ORIGIN,
        )
        await verify_service_version(
            session,
            service_id="dl-income",
            version="2026-1",
            verified_on=today,
        )
        await session.commit()


async def test_http_submit_requests_work_and_cannot_set_the_state(app) -> None:
    await _seed(app)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        token = await _register(http, "owner@example.com")
        headers = {"Authorization": f"Bearer {token}"}
        created = await http.post("/api/v1/journeys", json={}, headers=headers)
        journey_id = created.json()["journey_id"]
        assert created.json()["state"] == "draft"
        selected = await http.post(
            f"/api/v1/journeys/{journey_id}/service",
            json={"service_id": "dl-income", "version": "2026-1"},
            headers=headers,
        )
        assert selected.status_code == 200
        assert selected.json()["fee_inr"] == 15
        leaked = await http.post(
            f"/api/v1/journeys/{journey_id}/application",
            json={
                "answers": {"fee_inr": 1},
                "document_ids": ["doc-1"],
                "consent_text_version": "consent-v1",
            },
            headers=headers,
        )
        assert leaked.status_code == 422
        assert leaked.json()["code"] == "server_owned_field"
        saved = await http.post(
            f"/api/v1/journeys/{journey_id}/application",
            json={
                "answers": {"applicant_name": "Asha"},
                "document_ids": ["doc-1"],
                "consent_text_version": "consent-v1",
                "state": "submitted",
            },
            headers=headers,
        )
        assert saved.status_code == 422
        saved = await http.post(
            f"/api/v1/journeys/{journey_id}/application",
            json={
                "answers": {"applicant_name": "Asha"},
                "document_ids": ["doc-1"],
                "consent_text_version": "consent-v1",
            },
            headers=headers,
        )
        assert saved.status_code == 200
        assert saved.json()["fee_inr"] == 15
        denied = await http.post(f"/api/v1/journeys/{journey_id}/submit", json={}, headers=headers)
        assert denied.status_code == 403
        maker = app.state.sessionmaker
        async with maker() as session:
            me = await http.get("/api/v1/users/me", headers=headers)
            user = await session.get(User, uuid.UUID(me.json()["user_id"]))
            assert user is not None
            user.identity_verified = True
            user.updated_at = datetime.now(UTC)
            await session.commit()
        consent = await http.post(
            f"/api/v1/journeys/{journey_id}/consent",
            json={},
            headers=headers,
        )
        assert consent.status_code == 201
        forged = await http.post(
            f"/api/v1/journeys/{journey_id}/submit",
            json={"state": "submitted", "submission_reference": "DL-1"},
            headers=headers,
        )
        assert forged.status_code == 422
        requested = await http.post(
            f"/api/v1/journeys/{journey_id}/submit",
            json={},
            headers=headers,
        )
        assert requested.status_code == 200
        assert requested.json()["state"] == "submit_requested"
        assert requested.json()["submission_reference"] is None
        replay = await http.post(
            f"/api/v1/journeys/{journey_id}/submit",
            json={},
            headers=headers,
        )
        assert replay.status_code == 200
        assert replay.json()["state"] == "submit_requested"
