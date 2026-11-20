from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import func, select

from backend.api.authentication import CurrentUser, JwtSettings, authentication_failed
from backend.api.dependencies import DbSession
from backend.api.schemas import (
    AccessToken,
    Credentials,
    PasswordChange,
    UserCreate,
    UserRead,
)
from backend.api.tokens import issue_token
from backend.db.models import User
from backend.db.passwords import hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=UserRead, status_code=201)
def register_user(body: UserCreate, session: DbSession) -> User:
    user = User.for_registration(
        **body.model_dump(exclude={"password"}),
        password_hash=hash_password(body.password.get_secret_value()),
    )
    session.add(user)
    session.commit()
    return user


@router.post("/login", response_model=AccessToken)
def login(
    body: Credentials, session: DbSession, settings: JwtSettings, response: Response
) -> AccessToken:
    user = session.scalar(
        select(User).where(func.lower(User.login) == func.lower(body.login))
    )
    stored_hash = (
        user.password_hash if user is not None else settings.dummy_password_hash
    )
    if (
        not verify_password(body.password.get_secret_value(), stored_hash)
        or user is None
    ):
        raise authentication_failed("Invalid login or password.")
    response.headers["Cache-Control"] = "no-store"
    return AccessToken(access_token=issue_token(user, settings))


@router.get("/me", response_model=UserRead)
def read_me(user: CurrentUser) -> User:
    return user


@router.post("/change-password", status_code=204)
def change_password(
    body: PasswordChange, user: CurrentUser, session: DbSession
) -> None:
    # Reload under a row lock so simultaneous requests cannot reuse the old password.
    authenticated_hash = user.password_hash
    locked_user = session.get(
        User, user.id, with_for_update=True, populate_existing=True
    )
    if locked_user is None or locked_user.password_hash != authenticated_hash:
        raise authentication_failed()
    old, new = (
        body.old_password.get_secret_value(),
        body.new_password.get_secret_value(),
    )
    if not verify_password(old, locked_user.password_hash):
        raise HTTPException(403, "Incorrect current password.")
    if old == new:
        raise HTTPException(
            422, "The new password must differ from the current password."
        )
    locked_user.password_hash = hash_password(new)
    session.commit()
