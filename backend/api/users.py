from collections.abc import Sequence

from fastapi import APIRouter
from sqlalchemy import select

from backend.api.dependencies import DbSession, PathId, apply_changes, get_or_404
from backend.api.schemas import UserCreate, UserRead, UserUpdate
from backend.db.models import User
from backend.db.passwords import hash_password

router = APIRouter(prefix="/users", tags=["Users"])


@router.post("", response_model=UserRead, status_code=201)
def create_user(body: UserCreate, session: DbSession) -> User:
    user = User.for_registration(
        **body.model_dump(exclude={"password"}),
        password_hash=hash_password(body.password.get_secret_value()),
    )
    session.add(user)
    session.commit()
    return user


@router.get("", response_model=list[UserRead])
def list_users(session: DbSession) -> Sequence[User]:
    return session.scalars(select(User).order_by(User.id)).all()


@router.get("/{user_id}", response_model=UserRead)
def read_user(user_id: PathId, session: DbSession) -> User:
    return get_or_404(session, User, user_id, "User not found.")


@router.patch("/{user_id}", response_model=UserRead)
def update_user(user_id: PathId, body: UserUpdate, session: DbSession) -> User:
    user = get_or_404(session, User, user_id, "User not found.", for_update=True)
    apply_changes(user, body)
    session.commit()
    return user


@router.delete("/{user_id}", status_code=204)
def delete_user(user_id: PathId, session: DbSession) -> None:
    user = get_or_404(session, User, user_id, "User not found.", for_update=True)
    session.delete(user)
    session.commit()
