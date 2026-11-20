from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import or_, select

from backend.api.auth import AdminUser, CurrentUser, register_user
from backend.api.dependencies import (
    DbSession,
    PathId,
    apply_changes,
    delete_account,
    get_or_404,
)
from backend.api.schemas import PublicUser, Role, Text, UserCreate, UserRead, UserUpdate
from backend.db.models import Project, User

router = APIRouter(prefix="/users", tags=["Users"])


@router.post("", response_model=UserRead, status_code=201)
def create_user(body: UserCreate, session: DbSession, admin: AdminUser) -> User:
    return register_user(body, session)


@router.get("", response_model=list[UserRead])
def list_users(session: DbSession, admin: AdminUser) -> Sequence[User]:
    return session.scalars(select(User).order_by(User.id)).all()


@router.get("/directory", response_model=list[PublicUser])
def user_directory(
    session: DbSession,
    actor: CurrentUser,
    q: Annotated[Text, Query(max_length=250)] = "",
    role: Role | None = None,
) -> Sequence[User]:
    if actor.role not in {"admin", "manager"}:
        raise HTTPException(403, "User directory access required.")

    users = select(User)
    for term in q.split():
        users = users.where(
            or_(
                User.first_name.icontains(term, autoescape=True),
                User.last_name.icontains(term, autoescape=True),
                User.login.icontains(term, autoescape=True),
            )
        )
    if role is not None:
        users = users.where(User.role == role)
    return session.scalars(
        users.order_by(User.last_name, User.first_name, User.id)
    ).all()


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
    delete_account(session, admin, user_id)
