"""One empty profile directory per session. The directory is not a browser.

Nothing here launches Playwright or opens a socket. Cookie files are never read.
"""

import shutil
import tempfile
import uuid
from collections.abc import Sequence
from pathlib import Path

from app.security.errors import PolicyDenied
from app.security.origins import assert_pinned_https_origin, assert_resolved_addresses_public

_SECRET_NAMES = frozenset(
    {
        "cookies",
        "cookies.db",
        "storage_state.json",
        "login data",
        "web data",
        "session_cookie",
    }
)


def default_profile_root() -> Path:
    return Path(tempfile.gettempdir()) / "seva-browser-profiles"


def profile_directory(root: Path, session_id: uuid.UUID) -> Path:
    if type(session_id) is not uuid.UUID:
        raise PolicyDenied("browser_session_invalid", "That browser session cannot be used.")
    root_resolved = root.resolve()
    path = root_resolved / str(session_id)
    if path.parent != root_resolved:
        raise PolicyDenied("browser_session_invalid", "That browser session cannot be used.")
    return path


def create_profile(root: Path, session_id: uuid.UUID) -> Path:
    path = profile_directory(root, session_id)
    if path.exists():
        raise PolicyDenied("browser_profile_rejected", "This browser profile cannot be used.")
    path.mkdir(parents=True, exist_ok=False)
    assert_profile_clean(path)
    return path


def assert_profile_clean(path: Path) -> None:
    """Refuse the session when a cookie-like file appears. Do not read the file."""
    if not path.is_dir():
        raise PolicyDenied("browser_session_invalid", "That browser session cannot be used.")
    for child in path.rglob("*"):
        if child.name.casefold() in _SECRET_NAMES:
            raise PolicyDenied("browser_profile_rejected", "This browser profile cannot be used.")


def delete_profile(root: Path, session_id: uuid.UUID) -> None:
    path = profile_directory(root, session_id)
    if path.exists():
        shutil.rmtree(path)


def assert_fetch_allowed(
    *,
    target_url: str,
    pinned_origins: Sequence[str],
    resolved_addresses: Sequence[str],
) -> str:
    """Check the pin and the resolved addresses. This function does not connect."""
    origin = assert_pinned_https_origin(target_url, pinned_origins)
    assert_resolved_addresses_public(resolved_addresses)
    return origin
