"""Map internal denials to responses that do not describe another person's data."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.modules.common.errors import (
    AuthenticationFailed,
    LoginAlreadyRegistered,
    ResourceNotFound,
    ServiceVersionAlreadyRegistered,
)
from app.security.errors import PolicyDenied

_STATUS = {
    "password_rejected": 422,
    "login_rejected": 422,
    "verified_sign_in_required": 403,
    "payment_not_collected": 403,
    "consent_invalid": 409,
    "consent_not_usable": 409,
    "consent_payload_mismatch": 409,
    "consent_immutable": 409,
    "origin_not_pinned": 422,
    "url_rejected": 422,
    "service_rejected": 422,
    "service_unverified": 409,
    "service_stale": 409,
    "service_age_invalid": 409,
    "service_immutable": 409,
    "mock_not_verifiable": 403,
    "server_owned_field": 422,
    "client_payload_rejected": 422,
    "payment_instrument_rejected": 422,
    "clarification_required": 422,
    "documents_invalid": 422,
    "document_rejected": 422,
    "document_subject_mismatch": 409,
    "document_immutable": 409,
    "application_incomplete": 409,
    "application_locked": 409,
    "journey_state_invalid": 409,
    "idempotency_conflict": 409,
    "idempotency_invalid": 409,
    "verify_before_retry": 409,
    "submit_already_started": 409,
    "integration_stopped": 403,
    "handoff_not_automated": 403,
    "browser_not_permitted": 403,
    "submission_not_official": 403,
    "submission_unverified": 403,
    "language_unsupported": 422,
    "live_service_closed": 403,
    "job_state_invalid": 409,
    "job_signature_invalid": 403,
    "browser_session_invalid": 409,
    "browser_profile_rejected": 409,
    "browser_action_rejected": 422,
    "consent_required": 403,
}


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(PolicyDenied)
    async def policy_denied(_request: Request, exc: PolicyDenied) -> JSONResponse:
        if exc.code == "not_owner":
            return JSONResponse(
                status_code=404,
                content={"code": "not_found", "message": "That record was not found."},
            )
        return JSONResponse(
            status_code=_STATUS.get(exc.code, 403),
            content={"code": exc.code, "message": exc.message},
        )

    @app.exception_handler(AuthenticationFailed)
    async def unauthenticated(_request: Request, exc: AuthenticationFailed) -> JSONResponse:
        return JSONResponse(status_code=401, content={"code": exc.code, "message": exc.message})

    @app.exception_handler(LoginAlreadyRegistered)
    async def duplicate(_request: Request, exc: LoginAlreadyRegistered) -> JSONResponse:
        return JSONResponse(status_code=409, content={"code": exc.code, "message": exc.message})

    @app.exception_handler(ResourceNotFound)
    async def missing(_request: Request, exc: ResourceNotFound) -> JSONResponse:
        return JSONResponse(status_code=404, content={"code": exc.code, "message": exc.message})

    @app.exception_handler(ServiceVersionAlreadyRegistered)
    async def duplicate_service(
        _request: Request, exc: ServiceVersionAlreadyRegistered
    ) -> JSONResponse:
        return JSONResponse(status_code=409, content={"code": exc.code, "message": exc.message})
