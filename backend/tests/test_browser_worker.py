import os
import sqlite3
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

import httpx

from app.models.browser_session import BrowserSession
from app.models.user import User
from app.modules.browser_worker.profiles import assert_fetch_allowed
from app.modules.browser_worker.service import open_browser_session
from app.modules.identity.passwords import PasswordHasher
from app.modules.identity.service import register
from app.modules.journeys.service import create_draft
from app.modules.registry.service import register_service_version, verify_service_version
from app.security.errors import PolicyDenied

ORIGIN = "https://edistrict.delhigovt.nic.in"


async def _register(http: httpx.AsyncClient, login: str) -> str:
    response = await http.post(
        "/api/v1/auth/register",
        json={"login_id": login, "password": "a-long-password"},
    )
    assert response.status_code == 201
    return response.json()["access_token"]


async def _seed(app, *, kind: str, connector_id: str) -> None:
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
            connector_id=connector_id,
            connector_kind=kind,
            destination_origin=ORIGIN,
        )
        await verify_service_version(
            session,
            service_id="dl-income",
            version="2026-1",
            verified_on=today,
        )
        await session.commit()


async def _draft(http: httpx.AsyncClient, headers: dict[str, str]) -> str:
    created = await http.post("/api/v1/journeys", json={}, headers=headers)
    journey_id = created.json()["journey_id"]
    selected = await http.post(
        f"/api/v1/journeys/{journey_id}/service",
        json={"service_id": "dl-income", "version": "2026-1"},
        headers=headers,
    )
    assert selected.status_code == 200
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


async def _verify(app, http: httpx.AsyncClient, headers: dict[str, str]) -> None:
    me = await http.get("/api/v1/users/me", headers=headers)
    async with app.state.sessionmaker() as session:
        user = await session.get(User, uuid.UUID(me.json()["user_id"]))
        assert user is not None
        user.identity_verified = True
        user.updated_at = datetime.now(UTC)
        await session.commit()


async def test_browser_session_clears_navigation_and_rejects_scripts(app) -> None:
    await _seed(app, kind="browser", connector_id="delhi-browser")
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        token = await _register(http, "owner@example.com")
        headers = {"Authorization": f"Bearer {token}"}
        journey_id = await _draft(http, headers)
        await _verify(app, http, headers)
        accepted = await http.post(
            f"/api/v1/journeys/{journey_id}/browser-acceptance",
            json={},
            headers=headers,
        )
        assert accepted.status_code == 200
        opened = await http.post(
            f"/api/v1/journeys/{journey_id}/browser-sessions",
            json={},
            headers=headers,
        )
        assert opened.status_code == 201
        body = opened.json()
        assert body["origin"] == ORIGIN
        assert body["closed"] is False
        session_id = body["browser_session_id"]
        moved = await http.post(
            f"/api/v1/browser-sessions/{session_id}/actions",
            json={"action": "navigate", "target_url": ORIGIN},
            headers=headers,
        )
        assert moved.status_code == 200
        assert moved.json() == {"action": "navigate", "requires_redaction": False}
        looked = await http.post(
            f"/api/v1/browser-sessions/{session_id}/actions",
            json={"action": "inspect_page"},
            headers=headers,
        )
        assert looked.status_code == 200
        assert looked.json()["requires_redaction"] is True
        foreign = await http.post(
            f"/api/v1/browser-sessions/{session_id}/actions",
            json={"action": "navigate", "target_url": "https://evil.example"},
            headers=headers,
        )
        assert foreign.status_code == 422
        assert foreign.json()["code"] == "origin_not_pinned"
        script = await http.post(
            f"/api/v1/browser-sessions/{session_id}/actions",
            json={"action": "evaluate_script", "target_url": ORIGIN},
            headers=headers,
        )
        assert script.status_code == 422
        cookies = await http.post(
            f"/api/v1/browser-sessions/{session_id}/actions",
            json={"action": "navigate", "target_url": ORIGIN, "cookie": "secret"},
            headers=headers,
        )
        assert cookies.status_code == 422
        upload = await http.post(
            f"/api/v1/browser-sessions/{session_id}/actions",
            json={"action": "upload_document"},
            headers=headers,
        )
        assert upload.status_code == 403
        assert upload.json()["code"] == "consent_required"
        other = await _register(http, "other@example.com")
        hidden = await http.post(
            f"/api/v1/browser-sessions/{session_id}/actions",
            json={"action": "navigate", "target_url": ORIGIN},
            headers={"Authorization": f"Bearer {other}"},
        )
        assert hidden.status_code == 404
        closed = await http.post(
            f"/api/v1/browser-sessions/{session_id}/close",
            json={},
            headers=headers,
        )
        assert closed.status_code == 200
        assert closed.json()["closed"] is True
        after = await http.post(
            f"/api/v1/browser-sessions/{session_id}/actions",
            json={"action": "navigate", "target_url": ORIGIN},
            headers=headers,
        )
        assert after.status_code == 409
        assert after.json()["code"] == "browser_session_invalid"


async def test_an_official_api_service_cannot_open_a_browser_session(app) -> None:
    await _seed(app, kind="official_api", connector_id="delhi-api")
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        token = await _register(http, "owner@example.com")
        headers = {"Authorization": f"Bearer {token}"}
        journey_id = await _draft(http, headers)
        await _verify(app, http, headers)
        refused = await http.post(
            f"/api/v1/journeys/{journey_id}/browser-acceptance",
            json={},
            headers=headers,
        )
        assert refused.status_code == 403
        assert refused.json()["code"] == "browser_not_permitted"
        async with app.state.sessionmaker() as session:
            from app.models.journey import Journey

            journey = await session.get(Journey, uuid.UUID(journey_id))
            assert journey is not None
            journey.browser_accepted = True
            await session.commit()
            user = await session.get(User, journey.user_id)
            assert user is not None
            try:
                await open_browser_session(session, user=user, journey_id=journey.id)
                raise AssertionError("official api opened a browser session")
            except PolicyDenied as exc:
                assert exc.code == "browser_not_permitted"


async def test_browser_session_rows_have_no_cookie_column(tmp_path: Path) -> None:
    database = tmp_path / "browser.db"
    url = f"sqlite+aiosqlite:///{database.as_posix()}"
    backend = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["DATABASE_URL"] = url
    completed = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    connection = sqlite3.connect(database)
    columns = {row[1] for row in connection.execute("PRAGMA table_info(browser_sessions)")}
    connection.close()
    assert {"user_id", "journey_id", "origin", "closed"} <= columns
    assert "cookie" not in columns
    assert "cookies" not in columns
    assert "storage_state" not in columns


async def test_a_closed_session_cannot_be_reopened(db_session) -> None:
    result = await register(
        db_session,
        login_id="owner@example.com",
        password="a-long-password",
        hasher=PasswordHasher(rounds=1_000),
    )
    user = await db_session.get(User, result.user.id)
    assert user is not None
    journey = await create_draft(db_session, user)
    profile = BrowserSession(
        user_id=user.id,
        journey_id=journey.id,
        origin=ORIGIN,
        closed=True,
        created_at=datetime.now(UTC),
    )
    db_session.add(profile)
    await db_session.flush()
    profile.closed = False
    try:
        await db_session.flush()
        raise AssertionError("a closed browser session was reopened")
    except PolicyDenied as exc:
        assert exc.code == "browser_session_invalid"


async def test_one_profile_is_deleted_and_a_cookie_file_is_not_read(app, tmp_path: Path) -> None:
    app.state.browser_profile_root = tmp_path
    await _seed(app, kind="browser", connector_id="delhi-browser")
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        token = await _register(http, "owner@example.com")
        headers = {"Authorization": f"Bearer {token}"}
        journey_id = await _draft(http, headers)
        await _verify(app, http, headers)
        await http.post(
            f"/api/v1/journeys/{journey_id}/browser-acceptance",
            json={},
            headers=headers,
        )
        opened = await http.post(
            f"/api/v1/journeys/{journey_id}/browser-sessions",
            json={},
            headers=headers,
        )
        assert opened.status_code == 201
        session_id = opened.json()["browser_session_id"]
        folder = tmp_path / session_id
        assert folder.is_dir()
        assert list(folder.iterdir()) == []
        assert "cookie" not in opened.text.casefold()
        second = await http.post(
            f"/api/v1/journeys/{journey_id}/browser-sessions",
            json={},
            headers=headers,
        )
        assert second.status_code == 409
        assert second.json()["code"] == "browser_session_invalid"
        (folder / "Cookies").write_text("session=super-secret", encoding="utf-8")
        blocked = await http.post(
            f"/api/v1/browser-sessions/{session_id}/actions",
            json={"action": "navigate", "target_url": ORIGIN},
            headers=headers,
        )
        assert blocked.status_code == 409
        assert blocked.json()["code"] == "browser_profile_rejected"
        assert "super-secret" not in blocked.text
        closed = await http.post(
            f"/api/v1/browser-sessions/{session_id}/close",
            json={},
            headers=headers,
        )
        assert closed.status_code == 200
        assert closed.json()["closed"] is True
        assert "super-secret" not in closed.text
        assert not folder.exists()


def test_a_pinned_fetch_checks_addresses_and_does_not_connect() -> None:
    origin = assert_fetch_allowed(
        target_url=ORIGIN,
        pinned_origins=(ORIGIN,),
        resolved_addresses=("1.1.1.1",),
    )
    assert origin == ORIGIN
    try:
        assert_fetch_allowed(
            target_url=ORIGIN,
            pinned_origins=(ORIGIN,),
            resolved_addresses=("127.0.0.1",),
        )
        raise AssertionError("a loopback address was accepted")
    except PolicyDenied as exc:
        assert exc.code == "url_host_rejected"
