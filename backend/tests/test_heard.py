import uuid
from datetime import UTC, datetime

import httpx

from app.models.journey import Journey
from app.modules.registry.service import register_service_version, verify_service_version

ORIGIN = "https://edistrict.delhigovt.nic.in"


async def _register(http: httpx.AsyncClient, login: str) -> str:
    response = await http.post(
        "/api/v1/auth/register",
        json={"login_id": login, "password": "a-long-password"},
    )
    assert response.status_code == 201
    return response.json()["access_token"]


async def _journey(app, http: httpx.AsyncClient, headers: dict[str, str]) -> str:
    created = await http.post("/api/v1/journeys", json={}, headers=headers)
    journey_id = created.json()["journey_id"]
    await http.post(
        f"/api/v1/journeys/{journey_id}/service",
        json={"service_id": "dl-income", "version": "2026-1"},
        headers=headers,
    )
    saved = await http.post(
        f"/api/v1/journeys/{journey_id}/application",
        json={
            "answers": {"applicant_name": "Asha"},
            "document_ids": [],
            "consent_text_version": "consent-v1",
        },
        headers=headers,
    )
    assert saved.status_code == 200
    return journey_id


async def test_a_transcript_is_heard_and_does_not_change_the_journey(app) -> None:
    today = datetime.now(UTC).date()
    async with app.state.sessionmaker() as session:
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
            session, service_id="dl-income", version="2026-1", verified_on=today
        )
        await session.commit()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        token = await _register(http, "owner@example.com")
        headers = {"Authorization": f"Bearer {token}"}
        journey_id = await _journey(app, http, headers)
        heard = await http.post(
            f"/api/v1/journeys/{journey_id}/heard",
            json={"transcript": "income certificate chahiye", "language": "hi"},
            headers=headers,
        )
        assert heard.status_code == 200
        body = heard.json()
        assert body["heard"] == "income certificate chahiye"
        assert body["acted"] is False
        assert body["listener"] == "device_speech"
        assert body["speaker"] == "server_sentence"
        assert body["state"] == "draft"
        assert "15 INR" in body["spoken"]
        assert "Asha" not in body["spoken"]
        audio = await http.post(
            f"/api/v1/journeys/{journey_id}/heard",
            json={
                "transcript": "income certificate chahiye",
                "audio_base64": "AAAA",
            },
            headers=headers,
        )
        assert audio.status_code == 422
        other = await _register(http, "other@example.com")
        hidden = await http.post(
            f"/api/v1/journeys/{journey_id}/heard",
            json={"transcript": "income certificate chahiye"},
            headers={"Authorization": f"Bearer {other}"},
        )
        assert hidden.status_code == 404
    async with app.state.sessionmaker() as session:
        journey = await session.get(Journey, uuid.UUID(journey_id))
    assert journey is not None
    assert journey.state == "draft"
    assert journey.submission_reference is None
