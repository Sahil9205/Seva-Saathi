"""Security decisions that the rest of the platform must call.

Route handlers and connectors do not grow their own copies of these rules.
"""

from app.security.version import POLICY_VERSION

__all__ = ["POLICY_VERSION"]
