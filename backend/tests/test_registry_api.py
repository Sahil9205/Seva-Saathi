from datetime import UTC, datetime, timedelta

import httpx

from app.modules.registry.service import register_service_version, verify_service_version

ORIGIN = "https://edistrict.delhigovt.nic.in"


async def _register(http: httpx.AsyncClient, login: str) -> str:
    response = await http.post(
        "/api/v1/auth/register",
        json={"login_id": login, "password": "a-long-password"},
    )
    assert response.status_code == 201
    return response.json()["access_token"]


async def _seed(app, **overrides: object) -> None:
    today = datetime.now(UTC).date()
    values: dict = {
        "environment": "local",
        "service_id": "dl-income",
        "version": "2026-1",
        "display_name": "Income certificate",
        "jurisdiction": "Delhi",
        "source_ref": "delhi-revenue-circular-2024",
        "fee_inr": 15,
        "max_age_days": 30,
        "connector_id": "delhi-api",
        "connector_kind": "official_api",
        "destination_origin": ORIGIN,
    }
    values.update(overrides)
    verify = bool(values.pop("verify", True))
    stale = bool(values.pop("stale", False))
    maker = app.state.sessionmaker
    async with maker() as session:
        await register_service_version(session, **values)
        if verify:
            verified_on = today - timedelta(days=2) if stale else today
            await verify_service_version(
                session,
                service_id=str(values["service_id"]),
                version=str(values["version"]),
                verified_on=verified_on,
            )
        await session.commit()


async def test_catalogue_lists_only_a_current_verified_fee(app) -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        empty = await http.get("/api/v1/services")
        assert empty.status_code == 200
        assert empty.json() == {"services": []}
        await _seed(app, verify=False)
        hidden = await http.get("/api/v1/services")
        assert hidden.json()["services"] == []
        await _seed(app, version="2026-2", fee_inr=40, max_age_days=1, stale=True)
        await _seed(app, version="2026-3", fee_inr=15)
        listed = await http.get("/api/v1/services")
        assert listed.status_code == 200
        services = listed.json()["services"]
        assert [item["version"] for item in services] == ["2026-3"]
        assert set(services[0]) == {
            "service_id",
            "version",
            "display_name",
            "jurisdiction",
            "verification_status",
            "submittable",
            "fee_inr",
        }
        assert services[0]["fee_inr"] == 15
        assert "delhi-revenue-circular-2024" not in listed.text
        assert "delhi-api" not in listed.text
        assert ORIGIN not in listed.text


async def test_selection_uses_the_registry_fee_and_rejects_a_client_fee(app) -> None:
    await _seed(app)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        owner = await _register(http, "owner@example.com")
        other = await _register(http, "other@example.com")
        headers = {"Authorization": f"Bearer {owner}"}
        created = await http.post("/api/v1/journeys", json={}, headers=headers)
        journey_id = created.json()["journey_id"]
        priced = await http.post(
            f"/api/v1/journeys/{journey_id}/service",
            json={"service_id": "dl-income", "version": "2026-1", "fee_inr": 1},
            headers=headers,
        )
        assert priced.status_code == 422
        chosen = await http.post(
            f"/api/v1/journeys/{journey_id}/service",
            json={"service_id": "dl-income", "version": "2026-1"},
            headers=headers,
        )
        assert chosen.status_code == 200
        assert chosen.json()["fee_inr"] == 15
        assert chosen.json()["connector_id"] == "delhi-api"
        hidden = await http.post(
            f"/api/v1/journeys/{journey_id}/service",
            json={"service_id": "dl-income", "version": "2026-1"},
            headers={"Authorization": f"Bearer {other}"},
        )
        assert hidden.status_code == 404
        await _seed(app, version="2026-old", max_age_days=1, stale=True)
        stale = await http.post(
            f"/api/v1/journeys/{journey_id}/service",
            json={"service_id": "dl-income", "version": "2026-old"},
            headers=headers,
        )
        assert stale.status_code == 409
        assert stale.json()["code"] == "service_stale"
        assert (await http.get(f"/api/v1/journeys/{journey_id}", headers=headers)).json()[
            "fee_inr"
        ] == 15
