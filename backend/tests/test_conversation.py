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
            session,
            service_id="dl-income",
            version="2026-1",
            verified_on=today,
        )
        await session.commit()


async def test_conversation_speaks_the_registry_and_hides_the_applicant(app) -> None:
    await _seed(app)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        token = await _register(http, "owner@example.com")
        headers = {"Authorization": f"Bearer {token}"}
        created = await http.post("/api/v1/journeys", json={}, headers=headers)
        journey_id = created.json()["journey_id"]
        draft = await http.get(
            f"/api/v1/journeys/{journey_id}/conversation",
            headers=headers,
        )
        assert draft.status_code == 200
        assert draft.json()["fee_inr"] is None
        assert "not verified" in draft.json()["spoken"]
        assert "Asha" not in draft.json()["spoken"]
        await http.post(
            f"/api/v1/journeys/{journey_id}/service",
            json={"service_id": "dl-income", "version": "2026-1"},
            headers=headers,
        )
        await http.post(
            f"/api/v1/journeys/{journey_id}/application",
            json={
                "answers": {"applicant_name": "Asha"},
                "document_ids": [],
                "consent_text_version": "consent-v1",
            },
            headers=headers,
        )
        spoken = await http.get(
            f"/api/v1/journeys/{journey_id}/conversation?language=en",
            headers=headers,
        )
        body = spoken.json()
        assert spoken.status_code == 200
        assert body["display_name"] == "Income certificate"
        assert body["jurisdiction"] == "Delhi"
        assert body["fee_inr"] == 15
        assert body["state"] == "draft"
        assert body["submission_reference"] is None
        assert "15 INR" in body["spoken"]
        assert "Eligibility is not decided yet." in body["spoken"]
        assert "Asha" not in body["spoken"]
        hindi = await http.get(
            f"/api/v1/journeys/{journey_id}/conversation?language=hi",
            headers=headers,
        )
        assert hindi.status_code == 200
        assert "Eligibility abhi decide nahi hui." in hindi.json()["spoken"]
        assert "15 INR" in hindi.json()["spoken"]
        unsupported = await http.get(
            f"/api/v1/journeys/{journey_id}/conversation?language=fr",
            headers=headers,
        )
        assert unsupported.status_code == 422
        assert unsupported.json()["code"] == "language_unsupported"
        other = await _register(http, "other@example.com")
        hidden = await http.get(
            f"/api/v1/journeys/{journey_id}/conversation",
            headers={"Authorization": f"Bearer {other}"},
        )
        assert hidden.status_code == 404
        missing = await http.get(
            f"/api/v1/journeys/{uuid.uuid4()}/conversation",
            headers=headers,
        )
        assert missing.status_code == 404


async def test_conversation_does_not_invent_a_fee_for_an_unverified_service(app) -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        token = await _register(http, "owner@example.com")
        headers = {"Authorization": f"Bearer {token}"}
        created = await http.post("/api/v1/journeys", json={}, headers=headers)
        journey_id = created.json()["journey_id"]
        async with app.state.sessionmaker() as session:
            me = await http.get("/api/v1/users/me", headers=headers)
            user = await session.get(User, uuid.UUID(me.json()["user_id"]))
            assert user is not None
            from app.models.journey import Journey

            journey = await session.get(Journey, uuid.UUID(journey_id))
            assert journey is not None
            journey.service_version = "missing@2026-1"
            journey.fee_inr = 15
            await session.commit()
        card = await http.get(
            f"/api/v1/journeys/{journey_id}/conversation",
            headers=headers,
        )
        assert card.status_code == 200
        assert card.json()["fee_inr"] is None
        assert "15" not in card.json()["spoken"]
