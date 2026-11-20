from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select

from backend.api.dependencies import DbSession, apply_changes, delete_account
from backend.api.schemas import (
    MAX_ID,
    AccessToken,
    Credentials,
    PasswordChange,
    ProfileUpdate,
    UserCreate,
    UserRead,
)
from backend.db.models import User
from backend.db.passwords import hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["Authentication"])
bearer = HTTPBearer(bearerFormat="JWT", auto_error=False)
ALGORITHM = "HS256"


def unauthorized(detail: str = "Invalid or missing access token.") -> HTTPException:
    return HTTPException(401, detail, headers={"WWW-Authenticate": "Bearer"})


def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    session: DbSession,
) -> User:
    if credentials is None:
        raise unauthorized()
    try:
        claims = jwt.decode(
            credentials.credentials,
            request.app.state.jwt_secret,
            algorithms=[ALGORITHM],
            options={"require": ["sub", "exp"]},
        )
        user_id = int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError):
        raise unauthorized() from None

    user = session.get(User, user_id) if 0 < user_id <= MAX_ID else None
    if user is None:
        raise unauthorized()
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_admin(user: CurrentUser) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Administrator access required.")
    return user


AdminUser = Annotated[User, Depends(require_admin)]


@router.post("/register", response_model=UserRead, status_code=201)
def register_user(body: UserCreate, session: DbSession) -> User:
    user = User(
        **body.model_dump(exclude={"password"}),
        password_hash=hash_password(body.password.get_secret_value()),
    )
    session.add(user)
    session.commit()
    return user


@router.post("/login", response_model=AccessToken)
def login(
    body: Credentials, session: DbSession, request: Request, response: Response
) -> AccessToken:
    user = session.scalar(
        select(User).where(func.lower(User.login) == func.lower(body.login))
    )
    if user is None or not verify_password(
        body.password.get_secret_value(), user.password_hash
    ):
        raise unauthorized("Invalid login or password.")

    token = jwt.encode(
        {
            "sub": str(user.id),
            "exp": datetime.now(UTC) + timedelta(minutes=30),
        },
        request.app.state.jwt_secret,
        algorithm=ALGORITHM,
    )
    response.headers["Cache-Control"] = "no-store"
    return AccessToken(access_token=token)


@router.get("/me", response_model=UserRead)
def read_me(user: CurrentUser) -> User:
    return user


@router.patch("/me", response_model=UserRead)
def update_me(body: ProfileUpdate, user: CurrentUser, session: DbSession) -> User:
    apply_changes(user, body)
    session.commit()
    return user


@router.delete("/me", status_code=204)
def delete_me(user: CurrentUser, session: DbSession) -> None:
    delete_account(session, user, user.id)


@router.post("/change-password", status_code=204)
def change_password(
    body: PasswordChange, user: CurrentUser, session: DbSession
) -> None:
    # Lock only the account being changed, so the old password is checked once per update.
    user = session.get(User, user.id, with_for_update=True, populate_existing=True)
    if user is None:
        raise unauthorized()
    old = body.old_password.get_secret_value()
    new = body.new_password.get_secret_value()
    if not verify_password(old, user.password_hash):
        raise HTTPException(403, "Incorrect current password.")
    if old == new:
        raise HTTPException(422, "Choose a different password.")
    user.password_hash = hash_password(new)
    session.commit()
