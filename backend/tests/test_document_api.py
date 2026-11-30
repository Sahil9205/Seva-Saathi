import base64
import uuid
from datetime import UTC, datetime

import httpx

from app.models.user import User
from app.modules.registry.service import register_service_version, verify_service_version

ORIGIN = "https://edistrict.delhigovt.nic.in"
PDF = b"%PDF-1.4\n"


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
            session, service_id="dl-income", version="2026-1", verified_on=today
        )
        await session.commit()


async def _verify(app, http: httpx.AsyncClient, headers: dict[str, str]) -> None:
    me = await http.get("/api/v1/users/me", headers=headers)
    maker = app.state.sessionmaker
    async with maker() as session:
        user = await session.get(User, uuid.UUID(me.json()["user_id"]))
        assert user is not None
        user.identity_verified = True
        user.updated_at = datetime.now(UTC)
        await session.commit()


async def test_upload_keeps_the_hash_and_hides_the_bytes(app) -> None:
    await _seed(app)
    transport = httpx.ASGITransport(app=app)
    encoded = base64.b64encode(PDF).decode()
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        owner = await _register(http, "owner@example.com")
        other = await _register(http, "other@example.com")
        headers = {"Authorization": f"Bearer {owner}"}
        created = await http.post("/api/v1/journeys", json={}, headers=headers)
        journey_id = created.json()["journey_id"]
        denied = await http.post(
            f"/api/v1/journeys/{journey_id}/documents",
            json={"media_type": "application/pdf", "content_base64": encoded},
            headers=headers,
        )
        assert denied.status_code == 403
        await _verify(app, http, headers)
        named = await http.post(
            f"/api/v1/journeys/{journey_id}/documents",
            json={
                "media_type": "application/pdf",
                "content_base64": encoded,
                "subject_name": "Asha",
            },
            headers=headers,
        )
        assert named.status_code == 422
        forged = await http.post(
            f"/api/v1/journeys/{journey_id}/documents",
            json={"media_type": "image/jpeg", "content_base64": encoded},
            headers=headers,
        )
        assert forged.status_code == 422
        assert forged.json()["code"] == "document_rejected"
        uploaded = await http.post(
            f"/api/v1/journeys/{journey_id}/documents",
            json={"media_type": "application/pdf", "content_base64": encoded},
            headers=headers,
        )
        assert uploaded.status_code == 201
        body = uploaded.json()
        assert set(body) == {
            "document_id",
            "media_type",
            "byte_size",
            "content_sha256",
            "subject_matched",
        }
        assert body["subject_matched"] is False
        assert body["byte_size"] == len(PDF)
        assert encoded not in uploaded.text
        assert "%PDF" not in uploaded.text
        hidden = await http.get(
            f"/api/v1/journeys/{journey_id}/documents",
            headers={"Authorization": f"Bearer {other}"},
        )
        assert hidden.status_code == 404
        listed = await http.get(f"/api/v1/journeys/{journey_id}/documents", headers=headers)
        assert listed.status_code == 200
        assert listed.json()["documents"][0]["document_id"] == body["document_id"]
        assert "Asha" not in listed.text
