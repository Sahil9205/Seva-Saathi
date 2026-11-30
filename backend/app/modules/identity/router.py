"""Thin auth routes. Decisions stay in the identity service."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_token, current_user, get_db
from app.models.user import User
from app.modules.identity.passwords import PasswordHasher
from app.modules.identity.schemas import AuthResponse, LoginRequest, MeResponse, RegisterRequest
from app.modules.identity.service import login, logout, register

router = APIRouter()


def _hasher(request: Request) -> PasswordHasher:
    return request.app.state.password_hasher


@router.post("/api/v1/auth/register", response_model=AuthResponse, status_code=201)
async def register_account(
    body: RegisterRequest,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AuthResponse:
    result = await register(
        session,
        login_id=body.login_id,
        password=body.password,
        hasher=_hasher(request),
    )
    return AuthResponse(
        access_token=result.access_token,
        user_id=result.user.id,
        identity_verified=result.user.identity_verified,
    )


@router.post("/api/v1/auth/login", response_model=AuthResponse)
async def login_account(
    body: LoginRequest,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AuthResponse:
    result = await login(
        session,
        login_id=body.login_id,
        password=body.password,
        hasher=_hasher(request),
    )
    return AuthResponse(
        access_token=result.access_token,
        user_id=result.user.id,
        identity_verified=result.user.identity_verified,
    )


@router.post("/api/v1/auth/logout", status_code=204)
async def logout_account(
    token: Annotated[str, Depends(current_token)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    await logout(session, token)
    return Response(status_code=204)


@router.get("/api/v1/users/me", response_model=MeResponse)
async def me(user: Annotated[User, Depends(current_user)]) -> MeResponse:
    return MeResponse(
        user_id=user.id,
        login_id=user.login_id,
        identity_verified=user.identity_verified,
    )
