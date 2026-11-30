"""Password hashing. The stored string never contains the password."""

import hashlib
import hmac
import secrets

from app.security.errors import PolicyDenied


class PasswordHasher:
    def __init__(self, rounds: int = 200_000) -> None:
        if type(rounds) is not int or rounds < 1_000:
            raise PolicyDenied(
                "password_rounds_rejected",
                "Password hashing does not meet the environment policy.",
            )
        self.rounds = rounds

    def hash(self, password: str) -> str:
        validate_password(password)
        salt = secrets.token_bytes(16)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, self.rounds)
        return f"pbkdf2_sha256${self.rounds}${salt.hex()}${digest.hex()}"

    def verify(self, password: str, encoded: str) -> bool:
        try:
            scheme, rounds_text, salt_hex, digest_hex = encoded.split("$")
            if scheme != "pbkdf2_sha256":
                return False
            rounds = int(rounds_text)
            salt = bytes.fromhex(salt_hex)
            expected = bytes.fromhex(digest_hex)
        except (TypeError, ValueError):
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)
        return hmac.compare_digest(digest, expected)

    def dummy_verify(self, password: str) -> None:
        """Spend the same kind of work when the account does not exist."""
        salt = b"seva-saathi-dummy-salt"
        hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, self.rounds)


def validate_password(password: str) -> None:
    if not isinstance(password, str) or password.strip() != password:
        raise PolicyDenied(
            "password_rejected",
            "Use a password between 12 and 128 characters.",
        )
    if not 12 <= len(password) <= 128:
        raise PolicyDenied(
            "password_rejected",
            "Use a password between 12 and 128 characters.",
        )
