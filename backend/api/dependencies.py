from collections.abc import Iterator, Mapping
from typing import Annotated, TypeVar

from fastapi import Depends, HTTPException, Path, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.api.schemas import MAX_ID
from backend.db.models import Base, Project, User

Model = TypeVar("Model", bound=Base)


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


DbSession = Annotated[Session, Depends(get_session)]
PathId = Annotated[int, Path(gt=0, le=MAX_ID)]


def get_or_404(
    session: Session,
    model: type[Model],
    identity: int | tuple[int, int],
    detail: str,
    *,
    lock: bool = False,
) -> Model:
    record = session.get(model, identity, with_for_update=lock, populate_existing=lock)
    if record is None:
        raise HTTPException(404, detail)
    return record


def apply_changes(record: Base, changes: Mapping[str, object]) -> None:
    for field, value in changes.items():
        setattr(record, field, value)


def delete_account(session: Session, actor: User, user_id: int) -> None:
    # Serialize account deletion so concurrent requests cannot remove both admins.
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext('taskmanager.delete_account'))")
    )
    current_actor = session.get(User, actor.id, populate_existing=True)
    if current_actor is None:
        raise HTTPException(
            401,
            "Invalid or missing access token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if user_id != actor.id and current_actor.role != "admin":
        raise HTTPException(403, "Administrator access required.")

    user = get_or_404(session, User, user_id, "User not found.", lock=True)
    if user.role == "admin":
        admins = session.scalar(
            select(func.count()).select_from(User).where(User.role == "admin")
        )
        if admins <= 1:
            raise HTTPException(403, "The last administrator cannot be deleted.")
    if (
        session.scalar(select(Project.id).where(Project.manager_id == user_id).limit(1))
        is not None
    ):
        raise HTTPException(
            409, "Reassign the user's projects before deleting the user."
        )

    session.delete(user)
    session.commit()


async def validation_error(
    _request: Request, error: RequestValidationError
) -> JSONResponse:
    # Exclude input values because validation errors may contain passwords.
    detail = [
        {key: item[key] for key in ("loc", "msg", "type")} for item in error.errors()
    ]
    return JSONResponse({"detail": detail}, status_code=422)


async def integrity_error(_request: Request, error: IntegrityError) -> JSONResponse:
    name = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
    if name == "fk_tasks_assignee_membership":
        return JSONResponse(
            {"detail": "The assignee must be a member of the project."}, status_code=422
        )
    messages = {
        "uq_users_login_ci": "This login is already in use.",
        "uq_users_email_ci": "This email is already in use.",
        "project_members_pkey": "The user is already a member of this project.",
        "fk_projects_manager": "Reassign the user's projects before deleting the user.",
        "fk_projects_manager_membership": "The project manager must remain a member.",
    }
    return JSONResponse(
        {"detail": messages.get(name, "The operation conflicts with existing data.")},
        status_code=409,
    )
