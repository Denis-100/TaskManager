from fastapi import HTTPException
from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from backend.api.dependencies import get_or_404
from backend.db.models import Project, ProjectMember, User


def visible_project_ids(user: User) -> Select:
    projects = select(Project.id)
    if user.role == "admin":
        return projects
    memberships = select(ProjectMember.project_id).where(
        ProjectMember.user_id == user.id
    )
    access = Project.id.in_(memberships)
    if user.role == "manager":
        access = or_(access, Project.manager_id == user.id)
    return projects.where(access)


def can_manage_project(user: User, project: Project) -> bool:
    return user.role == "admin" or (
        user.role == "manager" and project.manager_id == user.id
    )


def project_for_access(
    session: Session,
    user: User,
    project_id: int,
    *,
    manage: bool = False,
    lock: bool = False,
) -> Project:
    project = get_or_404(
        session, Project, project_id, "Project not found.", for_update=lock
    )
    if not can_manage_project(user, project):
        if session.get(ProjectMember, (project_id, user.id)) is None:
            raise HTTPException(404, "Project not found.")
        if manage:
            raise HTTPException(403, "Project management access required.")
    return project


def validate_project_manager(session: Session, manager_id: int) -> None:
    # A shared row lock keeps the role valid until the project write commits.
    manager = session.get(
        User, manager_id, with_for_update={"read": True}, populate_existing=True
    )
    if manager is None:
        raise HTTPException(404, "Project manager not found.")
    if manager.role not in {"admin", "manager"}:
        raise HTTPException(
            422, "The project manager must have a manager or admin role."
        )
