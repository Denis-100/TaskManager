import hmac
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from secrets import token_urlsafe

import jwt

from backend.db.models import User
from backend.db.passwords import hash_password

ALGORITHM = "HS256"
ISSUER = "taskmanager"
AUDIENCE = "taskmanager-api"


@dataclass(frozen=True)
class TokenSettings:
    secret: bytes = field(repr=False)
    lifetime: timedelta
    dummy_password_hash: str = field(repr=False)


def load_token_settings() -> TokenSettings:
    secret = os.environ.get("JWT_SECRET", "").encode()
    if len(secret) < 32:
        raise ValueError("Set JWT_SECRET to a random secret of at least 32 bytes.")
    try:
        minutes = int(os.environ.get("JWT_ACCESS_TOKEN_MINUTES", "30"))
    except ValueError:
        minutes = 0
    if not 1 <= minutes <= 1440:
        raise ValueError("JWT_ACCESS_TOKEN_MINUTES must be between 1 and 1440.")
    return TokenSettings(
        secret, timedelta(minutes=minutes), hash_password(token_urlsafe(32))
    )


def password_stamp(user: User, settings: TokenSettings) -> str:
    # A keyed stamp ties a signed token to the current password without exposing its hash.
    message = f"taskmanager:password:{user.id}:{user.password_hash}".encode()
    return hmac.digest(settings.secret, message, "sha256").hex()


def issue_token(user: User, settings: TokenSettings) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": str(user.id),
            "iss": ISSUER,
            "aud": AUDIENCE,
            "iat": now,
            "exp": now + settings.lifetime,
            "pwd": password_stamp(user, settings),
        },
        settings.secret,
        algorithm=ALGORITHM,
    )


def decode_token(encoded: str, settings: TokenSettings) -> dict:
    claims = jwt.decode(
        encoded,
        settings.secret,
        algorithms=[ALGORITHM],
        audience=AUDIENCE,
        issuer=ISSUER,
        options={"require": ["sub", "iss", "aud", "iat", "exp", "pwd"]},
    )
    if (
        type(claims["iat"]) is not int
        or type(claims["exp"]) is not int
        or not 0 < claims["exp"] - claims["iat"] <= settings.lifetime.total_seconds()
    ):
        raise jwt.InvalidTokenError("Invalid token lifetime.")
    return claims
