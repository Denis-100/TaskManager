from datetime import UTC, datetime, timedelta

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from backend.api.dependencies import get_session
from backend.api.schemas import (
    MAX_ID,
    AccessToken,
    Credentials,
    PasswordChange,
    ProfileUpdate,
    UserCreate,
    UserRead,
)
from backend.db.models import Project, User
from backend.db.passwords import hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["Authentication"])
bearer = HTTPBearer(bearerFormat="JWT", auto_error=False)
ALGORITHM = "HS256"


def unauthorized(detail: str = "Invalid or missing access token.") -> HTTPException:
    return HTTPException(401, detail, headers={"WWW-Authenticate": "Bearer"})


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: Session = Depends(get_session),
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

    if not 0 < user_id <= MAX_ID:
        raise unauthorized()
    user = session.get(User, user_id)
    if user is None:
        raise unauthorized()
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Administrator access required.")
    return user


def create_account(body: UserCreate, session: Session) -> User:
    user = User(
        login=body.login,
        first_name=body.first_name,
        last_name=body.last_name,
        email=body.email,
        password_hash=hash_password(body.password.get_secret_value()),
    )
    session.add(user)
    session.commit()
    return user


@router.post("/register", response_model=UserRead, status_code=201)
def register_user(body: UserCreate, session: Session = Depends(get_session)) -> User:
    return create_account(body, session)


@router.post("/login", response_model=AccessToken)
def login(
    body: Credentials,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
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
def read_me(user: User = Depends(get_current_user)) -> User:
    return user


@router.patch("/me", response_model=UserRead)
def update_me(
    body: ProfileUpdate,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> User:
    if body.first_name is not None:
        user.first_name = body.first_name
    if body.last_name is not None:
        user.last_name = body.last_name
    if "email" in body.model_fields_set:
        user.email = body.email
    session.commit()
    return user


def user_manages_projects(session: Session, user_id: int) -> bool:
    project_id = session.scalar(
        select(Project.id).where(Project.manager_id == user_id).limit(1)
    )
    return project_id is not None


def delete_account(session: Session, actor: User, user_id: int) -> None:
    # Serialize account deletion so concurrent requests cannot remove both admins.
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext('taskmanager.delete_account'))")
    )
    current_actor = session.get(User, actor.id, populate_existing=True)
    if current_actor is None:
        raise unauthorized()
    if user_id != actor.id and current_actor.role != "admin":
        raise HTTPException(403, "Administrator access required.")

    user = session.get(User, user_id, with_for_update=True, populate_existing=True)
    if user is None:
        raise HTTPException(404, "User not found.")
    if user.role == "admin":
        admins = session.scalar(
            select(func.count()).select_from(User).where(User.role == "admin")
        )
        if admins <= 1:
            raise HTTPException(403, "The last administrator cannot be deleted.")
    if user_manages_projects(session, user_id):
        raise HTTPException(
            409, "Reassign the user's projects before deleting the user."
        )

    session.delete(user)
    session.commit()


@router.delete("/me", status_code=204)
def delete_me(
    user: User = Depends(get_current_user), session: Session = Depends(get_session)
) -> None:
    delete_account(session, user, user.id)


@router.post("/change-password", status_code=204)
def change_password(
    body: PasswordChange,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> None:
    # Lock only the account being changed, so the old password is checked once per update.
    user = session.get(User, user.id, with_for_update=True, populate_existing=True)
    if user is None:
        raise unauthorized()
    old_password = body.old_password.get_secret_value()
    new_password = body.new_password.get_secret_value()
    if not verify_password(old_password, user.password_hash):
        raise HTTPException(403, "Incorrect current password.")
    if old_password == new_password:
        raise HTTPException(422, "Choose a different password.")
    user.password_hash = hash_password(new_password)
    session.commit()
