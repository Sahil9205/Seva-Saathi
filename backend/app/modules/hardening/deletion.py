"""Name every store a deletion drill has to cover. Counsel still sets retention."""

from app.security.data_protection import REQUIRED_DELETION_STORES, assert_deletion_plan


def deletion_stores() -> frozenset[str]:
    return REQUIRED_DELETION_STORES


def drill_deletion() -> None:
    """Fail if a new store is added to the policy and left out of this list."""
    assert_deletion_plan(deletion_stores())
