"""Register, login, and logout. Passwords and raw tokens are not returned twice."""

import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.session_token import SessionToken
from app.models.user import User
from app.modules.audit.writer import append_audit
from app.modules.common.errors import AuthenticationFailed, LoginAlreadyRegistered
from app.modules.identity.passwords import PasswordHasher
from app.security.errors import PolicyDenied

_LOGIN = re.compile(r"^[a-z0-9][a-z0-9@._+-]{2,319}$")
_SESSION_HOURS = 12


@dataclass(frozen=True)
class AuthResult:
    user: User
    access_token: str


def normalize_login(login_id: str) -> str:
    if not isinstance(login_id, str):
        raise PolicyDenied("login_rejected", "That login is not valid.")
    normalized = login_id.strip().casefold()
    if not _LOGIN.fullmatch(normalized):
        raise PolicyDenied("login_rejected", "That login is not valid.")
    return normalized


async def register(
    session: AsyncSession,
    *,
    login_id: str,
    password: str,
    hasher: PasswordHasher,
) -> AuthResult:
    normalized = normalize_login(login_id)
    if normalized in password.casefold():
        raise PolicyDenied(
            "password_rejected",
            "Choose a password that does not contain your login.",
        )
    now = datetime.now(UTC)
    user = User(
        login_id=normalized,
        password_hash=hasher.hash(password),
        identity_verified=False,
        created_at=now,
        updated_at=now,
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise LoginAlreadyRegistered() from exc
    await append_audit(
        session,
        user_id=user.id,
        journey_id=None,
        operation="account_registered",
        details={"outcome": "registered"},
    )
    token = await _start_session(session, user)
    return AuthResult(user=user, access_token=token)


async def login(
    session: AsyncSession,
    *,
    login_id: str,
    password: str,
    hasher: PasswordHasher,
) -> AuthResult:
    try:
        normalized = normalize_login(login_id)
    except PolicyDenied:
        hasher.dummy_verify(password)
        raise AuthenticationFailed() from None
    user = await session.scalar(select(User).where(User.login_id == normalized))
    if user is None:
        hasher.dummy_verify(password)
        raise AuthenticationFailed()
    if not hasher.verify(password, user.password_hash):
        raise AuthenticationFailed()
    token = await _start_session(session, user)
    return AuthResult(user=user, access_token=token)


async def logout(session: AsyncSession, raw_token: str) -> None:
    token_hash = _hash_token(raw_token)
    row = await session.scalar(select(SessionToken).where(SessionToken.token_hash == token_hash))
    if row is not None:
        await session.delete(row)


async def user_from_token(session: AsyncSession, raw_token: str) -> User | None:
    if not raw_token:
        return None
    row = await session.scalar(
        select(SessionToken).where(SessionToken.token_hash == _hash_token(raw_token))
    )
    if row is None:
        return None
    expires = row.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if expires <= datetime.now(UTC):
        await session.delete(row)
        return None
    return await session.get(User, row.user_id)


async def _start_session(session: AsyncSession, user: User) -> str:
    raw = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    session.add(
        SessionToken(
            user_id=user.id,
            token_hash=_hash_token(raw),
            expires_at=now + timedelta(hours=_SESSION_HOURS),
            created_at=now,
        )
    )
    await session.flush()
    return raw


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
