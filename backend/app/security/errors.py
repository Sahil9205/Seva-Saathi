"""Stable denial codes for security policy.

Messages are fixed sentences. They must not echo citizen data, secrets, or URLs.
"""


class PolicyDenied(Exception):
    def __init__(self, code: str, message: str, details: tuple[str, ...] = ()) -> None:
        self.code = code
        self.message = message
        self.details = details
        super().__init__(f"{code}: {message}")
