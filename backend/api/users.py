from collections.abc import Sequence

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select, text

from backend.api.auth import register_user
from backend.api.authentication import AdminUser, authentication_failed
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


def lock_admin_changes(session: DbSession, actor: User) -> None:
    # Serialize role changes and deletions across API workers before checking the admin count.
    session.execute(
        text(
            "SELECT pg_advisory_xact_lock(hashtextextended('taskmanager.admin_roles', 0))"
        )
    )
    authenticated_hash = actor.password_hash
    current_actor = session.get(User, actor.id, populate_existing=True)
    if current_actor is None or current_actor.password_hash != authenticated_hash:
        raise authentication_failed()
    if current_actor.role != "admin":
        raise HTTPException(403, "Administrator access required.")


def protect_last_admin(session: DbSession, user: User) -> None:
    if user.role == "admin":
        count = session.scalar(
            select(func.count()).select_from(User).where(User.role == "admin")
        )
        if count == 1:
            raise HTTPException(409, "The last administrator cannot be removed.")


@router.patch("/{user_id}", response_model=UserRead)
def update_user(
    user_id: PathId, body: UserUpdate, session: DbSession, admin: AdminUser
) -> User:
    if "role" in body:
        lock_admin_changes(session, admin)
    user = get_or_404(session, User, user_id, "User not found.", for_update=True)
    if "role" in body and body["role"] != user.role:
        if user.id == admin.id:
            raise HTTPException(403, "You cannot change your own role.")
        protect_last_admin(session, user)
        if body["role"] == "user" and session.scalar(
            select(select(Project.id).where(Project.manager_id == user.id).exists())
        ):
            raise HTTPException(
                409, "Reassign the user's projects before removing their manager role."
            )
    apply_changes(user, body)
    session.commit()
    return user


@router.delete("/{user_id}", status_code=204)
def delete_user(user_id: PathId, session: DbSession, admin: AdminUser) -> None:
    lock_admin_changes(session, admin)
    user = get_or_404(session, User, user_id, "User not found.", for_update=True)
    protect_last_admin(session, user)
    session.delete(user)
    session.commit()
