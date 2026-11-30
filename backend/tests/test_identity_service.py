import pytest
from sqlalchemy import select

from app.models.audit import AuditEvent
from app.models.session_token import SessionToken
from app.modules.common.errors import AuthenticationFailed, LoginAlreadyRegistered
from app.modules.identity.passwords import PasswordHasher
from app.modules.identity.service import login, logout, register, user_from_token
from app.security.errors import PolicyDenied

HASHER = PasswordHasher(rounds=1_000)


async def test_register_creates_an_unverified_account(db_session) -> None:
    result = await register(
        db_session,
        login_id="Sahil@Example.com",
        password="a-long-password",
        hasher=HASHER,
    )
    assert result.user.identity_verified is False
    assert result.user.login_id == "sahil@example.com"
    assert result.access_token not in result.user.password_hash
    stored = await db_session.scalar(select(SessionToken))
    assert stored is not None
    assert stored.token_hash != result.access_token
    audit = await db_session.scalar(select(AuditEvent))
    assert audit is not None
    assert "password" not in audit.details
    found = await user_from_token(db_session, result.access_token)
    assert found is not None
    assert found.id == result.user.id


async def test_duplicate_login_and_bad_password_are_rejected(db_session) -> None:
    with pytest.raises(PolicyDenied):
        await register(
            db_session,
            login_id="sahil@example.com",
            password="sahil@example.com-extra",
            hasher=HASHER,
        )
    await register(
        db_session,
        login_id="sahil@example.com",
        password="a-long-password",
        hasher=HASHER,
    )
    await db_session.commit()
    with pytest.raises(LoginAlreadyRegistered):
        await register(
            db_session,
            login_id="sahil@example.com",
            password="another-long-password",
            hasher=HASHER,
        )
    with pytest.raises(AuthenticationFailed):
        await login(
            db_session,
            login_id="missing@example.com",
            password="a-long-password",
            hasher=HASHER,
        )
    with pytest.raises(AuthenticationFailed):
        await login(
            db_session,
            login_id="sahil@example.com",
            password="wrong-long-password",
            hasher=HASHER,
        )


async def test_logout_revokes_the_token(db_session) -> None:
    result = await register(
        db_session,
        login_id="sahil@example.com",
        password="a-long-password",
        hasher=HASHER,
    )
    await logout(db_session, result.access_token)
    assert await user_from_token(db_session, result.access_token) is None
