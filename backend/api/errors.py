import logging

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)

CONSTRAINT_ERRORS = {
    "uq_users_login_ci": (409, "This login is already in use."),
    "uq_users_email_ci": (409, "This email is already in use."),
    "project_members_pkey": (409, "The user is already a member of this project."),
    "fk_projects_manager_membership": (
        409,
        "The project manager must remain a member.",
    ),
    "fk_project_members_project": (404, "Project not found."),
    "fk_project_members_user": (404, "User not found."),
    "fk_tasks_project": (404, "Project not found."),
    "fk_tasks_assignee_membership": (
        422,
        "The assignee must be a member of the project.",
    ),
}


async def request_validation_error(
    request: Request, error: RequestValidationError
) -> JSONResponse:
    # The default handler echoes input values, which can contain a password.
    detail = [
        {key: item[key] for key in ("loc", "msg", "type")} for item in error.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": detail})


async def database_error(request: Request, error: SQLAlchemyError) -> JSONResponse:
    original = getattr(error, "orig", None)
    code = getattr(original, "sqlstate", None)
    name = getattr(getattr(original, "diag", None), "constraint_name", None)

    if code == "23503" and name == "fk_projects_manager":
        if request.method == "DELETE":
            status, detail = (
                409,
                "Reassign the user's projects before deleting the user.",
            )
        else:
            status, detail = 404, "Project manager not found."
    elif name in CONSTRAINT_ERRORS:
        status, detail = CONSTRAINT_ERRORS[name]
    elif code in ("40001", "40P01"):
        status, detail = 409, "The data changed concurrently. Retry the request."
    elif code == "23505":
        status, detail = 409, "A record with these values already exists."
    elif code in ("23502", "23514"):
        status, detail = 422, "The supplied values violate a database constraint."
    else:
        logger.error(
            "Database request failed (%s, SQLSTATE %s).", type(error).__name__, code
        )
        status, detail = 500, "Database operation failed."

    return JSONResponse(status_code=status, content={"detail": detail})
