import pytest

from app.security.errors import PolicyDenied
from app.security.routing import (
    IntegrationChoice,
    OperationCapability,
    assert_mock_registration_allowed,
    select_integration,
)


def _capability(**overrides: bool) -> OperationCapability:
    values = {
        "official_api_supported": False,
        "api_authorized": False,
        "api_healthy": False,
        "browser_permitted_by_policy": False,
        "user_accepted_browser": False,
        "handoff_pinned": False,
    }
    values.update(overrides)
    return OperationCapability(**values)


def test_unhealthy_api_stops_instead_of_opening_a_browser() -> None:
    choice = select_integration(
        _capability(
            official_api_supported=True,
            api_authorized=True,
            api_healthy=False,
            browser_permitted_by_policy=True,
            user_accepted_browser=True,
            handoff_pinned=True,
        )
    )
    assert choice is IntegrationChoice.STOP


def test_browser_is_allowed_only_when_no_official_api_exists() -> None:
    choice = select_integration(
        _capability(browser_permitted_by_policy=True, user_accepted_browser=True)
    )
    assert choice is IntegrationChoice.BROWSER


def test_production_rejects_mock_connector_registration() -> None:
    assert_mock_registration_allowed(environment="local", connector_kind="mock")
    with pytest.raises(PolicyDenied) as denied:
        assert_mock_registration_allowed(environment="production", connector_kind=" Mock ")
    assert denied.value.code == "mock_forbidden"
