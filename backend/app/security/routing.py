"""Operation-level connector choice.

An official API that exists but is unauthorized or unhealthy stops the operation.
It does not fall through to a browser session.
"""

from dataclasses import dataclass
from enum import Enum

from app.security.errors import PolicyDenied


class IntegrationChoice(Enum):
    OFFICIAL_API = "official_api"
    BROWSER = "browser"
    GUIDED_HANDOFF = "guided_handoff"
    STOP = "stop"


@dataclass(frozen=True)
class OperationCapability:
    official_api_supported: bool
    api_authorized: bool
    api_healthy: bool
    browser_permitted_by_policy: bool
    user_accepted_browser: bool
    handoff_pinned: bool


def select_integration(capability: OperationCapability) -> IntegrationChoice:
    if capability.official_api_supported:
        if capability.api_authorized and capability.api_healthy:
            return IntegrationChoice.OFFICIAL_API
        return IntegrationChoice.STOP
    if capability.browser_permitted_by_policy and capability.user_accepted_browser:
        return IntegrationChoice.BROWSER
    if capability.handoff_pinned:
        return IntegrationChoice.GUIDED_HANDOFF
    return IntegrationChoice.STOP


def assert_mock_registration_allowed(*, environment: str, connector_kind: str) -> None:
    if environment == "production" and connector_kind.strip().lower() == "mock":
        raise PolicyDenied(
            "mock_forbidden",
            "Mock connectors cannot be registered in production.",
        )
