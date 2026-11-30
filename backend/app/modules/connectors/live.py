"""A live government call stays closed until every review flag is true.

Nothing in the HTTP API can set these flags. The built-in runner is not live.
"""

from app.security.errors import PolicyDenied


def assert_live_call_allowed(
    *,
    official_docs_checked: bool,
    access_checked: bool,
    terms_checked: bool,
    counsel_reviewed: bool,
) -> None:
    cleared = (
        official_docs_checked is True
        and access_checked is True
        and terms_checked is True
        and counsel_reviewed is True
    )
    if not cleared:
        raise PolicyDenied(
            "live_service_closed",
            "This service is not cleared for a live government call.",
        )
