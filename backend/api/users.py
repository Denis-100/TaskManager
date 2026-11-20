from collections.abc import Sequence

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from backend.api.auth import AdminUser, register_user
from backend.api.dependencies import DbSession, PathId, apply_changes, get_or_404
from backend.api.schemas import UserCreate, UserRead, UserUpdate
from backend.db.models import Project, User

router = APIRouter(prefix="/users", tags=["Users"])


@router.post("", response_model=UserRead, status_code=201)
def create_user(body: UserCreate, session: DbSession, admin: AdminUser) -> User:
    return register_user(body, session)


@router.get("", response_model=list[UserRead])
def list_users(session: DbSession, admin: AdminUser) -> Sequence[User]:
    return session.scalars(select(User).order_by(User.id)).all()


@router.get("/{user_id}", response_model=UserRead)
def read_user(user_id: PathId, session: DbSession, admin: AdminUser) -> User:
    return get_or_404(session, User, user_id, "User not found.")


@router.patch("/{user_id}", response_model=UserRead)
def update_user(
    user_id: PathId, body: UserUpdate, session: DbSession, admin: AdminUser
) -> User:
    user = get_or_404(session, User, user_id, "User not found.", lock="role" in body)
    if "role" in body:
        if user.role == "admin":
            raise HTTPException(403, "The administrator role is fixed.")
        if (
            body["role"] == "user"
            and user.role == "manager"
            and session.scalar(
                select(Project.id).where(Project.manager_id == user_id).limit(1)
            )
            is not None
        ):
            raise HTTPException(
                409, "Reassign the user's projects before removing their manager role."
            )
    apply_changes(user, body)
    session.commit()
    return user


@router.delete("/{user_id}", status_code=204)
def delete_user(user_id: PathId, session: DbSession, admin: AdminUser) -> None:
    user = get_or_404(session, User, user_id, "User not found.")
    if user.role == "admin":
        raise HTTPException(403, "An administrator account cannot be deleted here.")
    session.delete(user)
    session.commit()
