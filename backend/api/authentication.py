import hmac
import re
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.api.dependencies import DbSession
from backend.api.schemas import MAX_ID
from backend.api.tokens import TokenSettings, decode_token, password_stamp
from backend.db.models import User

bearer = HTTPBearer(
    bearerFormat="JWT",
    description="Paste the access_token returned by POST /auth/login.",
    auto_error=False,
)


def authentication_failed(
    detail: str = "Invalid or missing access token.",
) -> HTTPException:
    return HTTPException(401, detail, headers={"WWW-Authenticate": "Bearer"})


def get_token_settings(request: Request) -> TokenSettings:
    return request.app.state.token_settings


JwtSettings = Annotated[TokenSettings, Depends(get_token_settings)]


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    session: DbSession,
    settings: JwtSettings,
) -> User:
    if credentials is None or len(credentials.credentials) > 4096:
        raise authentication_failed()
    try:
        claims = decode_token(credentials.credentials, settings)
    except (
        jwt.InvalidTokenError,
        ValueError,
        TypeError,
        RecursionError,
        OverflowError,
    ):
        raise authentication_failed() from None

    subject, stamp = claims["sub"], claims["pwd"]
    if not isinstance(subject, str) or not re.fullmatch(r"[1-9][0-9]{0,18}", subject):
        raise authentication_failed()
    if not isinstance(stamp, str) or not re.fullmatch(r"[a-f0-9]{64}", stamp):
        raise authentication_failed()
    user_id = int(subject)
    user = session.get(User, user_id) if user_id <= MAX_ID else None
    if user is None or not hmac.compare_digest(stamp, password_stamp(user, settings)):
        raise authentication_failed()
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_admin(user: CurrentUser) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Administrator access required.")
    return user


AdminUser = Annotated[User, Depends(require_admin)]
