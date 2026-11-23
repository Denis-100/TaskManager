from collections.abc import Sequence

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import delete, or_, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.api.auth import (
    create_account,
    delete_account,
    get_current_user,
    require_admin,
    unauthorized,
    user_manages_projects,
)
from backend.api.dependencies import get_session
from backend.api.schemas import (
    MAX_ID,
    ClearDatabase,
    PublicUser,
    Role,
    UserCreate,
    UserRead,
    UserUpdate,
)
from backend.db.models import Project, User
from backend.db.passwords import verify_password

router = APIRouter(prefix="/users", tags=["Users"])


@router.post("", response_model=UserRead, status_code=201)
def create_user(
    body: UserCreate,
    session: Session = Depends(get_session),
    admin: User = Depends(require_admin),
) -> User:
    return create_account(body, session)


@router.get("", response_model=list[UserRead])
def list_users(
    session: Session = Depends(get_session), admin: User = Depends(require_admin)
) -> Sequence[User]:
    return session.scalars(select(User).order_by(User.id)).all()


@router.get("/directory", response_model=list[PublicUser])
def user_directory(
    session: Session = Depends(get_session),
    actor: User = Depends(get_current_user),
    q: str = Query(default="", max_length=250),
    role: Role | None = None,
) -> Sequence[User]:
    if actor.role not in {"admin", "manager"}:
        raise HTTPException(403, "User directory access required.")

    if "\x00" in q:
        raise HTTPException(422, "Text must not contain a null character.")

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


@router.post("/clear-database", status_code=204)
def clear_database(
    body: ClearDatabase,
    session: Session = Depends(get_session),
    admin: User = Depends(require_admin),
) -> None:
    admin_id = admin.id
    # Block writes during the purge, including registrations and project edits.
    try:
        session.execute(
            text(
                "LOCK TABLE users, projects, project_members, tasks IN EXCLUSIVE MODE NOWAIT"
            )
        )
    except OperationalError as error:
        if getattr(error.orig, "sqlstate", None) == "55P03":
            raise HTTPException(409, "The database is busy. Try again.") from None
        raise

    current = session.get(User, admin_id, populate_existing=True)
    if current is None:
        raise unauthorized()
    if current.role != "admin":
        raise HTTPException(403, "Administrator access required.")
    if not verify_password(body.password.get_secret_value(), current.password_hash):
        raise HTTPException(403, "Incorrect current password.")

    # Project deletion cascades to its tasks and memberships.
    session.execute(delete(Project))
    session.execute(delete(User).where(User.id != admin_id))
    session.commit()


@router.get("/{user_id}", response_model=UserRead)
def read_user(
    user_id: int = Path(gt=0, le=MAX_ID),
    session: Session = Depends(get_session),
    admin: User = Depends(require_admin),
) -> User:
    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(404, "User not found.")
    return user


@router.patch("/{user_id}", response_model=UserRead)
def update_user(
    body: UserUpdate,
    user_id: int = Path(gt=0, le=MAX_ID),
    session: Session = Depends(get_session),
    admin: User = Depends(require_admin),
) -> User:
    # A role change and a project transfer must check the same user in turn.
    if body.role is None:
        user = session.get(User, user_id)
    else:
        user = session.get(User, user_id, with_for_update=True, populate_existing=True)
    if user is None:
        raise HTTPException(404, "User not found.")

    if body.role is not None:
        if user.role == "admin":
            raise HTTPException(403, "The administrator role is fixed.")
        demoting_manager = user.role == "manager" and body.role == "user"
        if demoting_manager and user_manages_projects(session, user_id):
            raise HTTPException(
                409, "Reassign the user's projects before removing their manager role."
            )
        user.role = body.role

    for field, value in body.model_dump(exclude_unset=True, exclude={"role"}).items():
        setattr(user, field, value)
    session.commit()
    return user


@router.delete("/{user_id}", status_code=204)
def delete_user(
    user_id: int = Path(gt=0, le=MAX_ID),
    session: Session = Depends(get_session),
    admin: User = Depends(require_admin),
) -> None:
    delete_account(session, admin, user_id)
