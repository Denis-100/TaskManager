from collections.abc import Iterator

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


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
    messages = {
        "uq_users_login_ci": "This login is already in use.",
        "uq_users_email_ci": "This email is already in use.",
        "project_members_pkey": "The user is already a member of this project.",
        "fk_projects_manager": "Reassign the user's projects before deleting the user.",
    }
    return JSONResponse(
        {"detail": messages.get(name, "The operation conflicts with existing data.")},
        status_code=409,
    )
