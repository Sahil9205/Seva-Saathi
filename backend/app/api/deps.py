"""Request dependencies. The actor is loaded from the session row."""

from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.modules.common.errors import AuthenticationFailed
from app.modules.identity.service import user_from_token


async def get_db(request: Request):
    maker = request.app.state.sessionmaker
    async with maker() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def current_token(authorization: Annotated[str | None, Header()] = None) -> str:
    if authorization is None or not authorization.startswith("Bearer "):
        raise AuthenticationFailed()
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise AuthenticationFailed()
    return token


async def current_user(
    token: Annotated[str, Depends(current_token)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    user = await user_from_token(session, token)
    if user is None:
        raise AuthenticationFailed()
    return user
