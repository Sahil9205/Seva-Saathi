"""Build the policy actor from the database row, never from a client flag."""

from app.models.user import User
from app.security.access import Actor


def actor_from_user(user: User) -> Actor:
    return Actor(
        user_id=str(user.id),
        is_guest=False,
        is_authenticated=True,
        identity_verified=bool(user.identity_verified),
    )
