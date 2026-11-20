from collections.abc import Sequence

from fastapi import APIRouter
from sqlalchemy import select

from backend.api.dependencies import DbSession, PathId, apply_changes, get_or_404
from backend.api.schemas import (
    MemberCreate,
    MemberRead,
    ProjectCreate,
    ProjectRead,
    ProjectUpdate,
)
from backend.db.models import Project, ProjectMember, User

router = APIRouter(prefix="/projects", tags=["Projects"])


@router.post("", response_model=ProjectRead, status_code=201)
def create_project(body: ProjectCreate, session: DbSession) -> Project:
    get_or_404(session, User, body.manager_id, "Project manager not found.")
    project = Project(**body.model_dump())
    session.add(project)
    session.commit()
    return project


@router.get("", response_model=list[ProjectRead])
def list_projects(session: DbSession) -> Sequence[Project]:
    return session.scalars(select(Project).order_by(Project.id)).all()


@router.get("/{project_id}", response_model=ProjectRead)
def read_project(project_id: PathId, session: DbSession) -> Project:
    return get_or_404(session, Project, project_id, "Project not found.")


@router.patch("/{project_id}", response_model=ProjectRead)
def update_project(
    project_id: PathId, body: ProjectUpdate, session: DbSession
) -> Project:
    project = get_or_404(
        session, Project, project_id, "Project not found.", for_update=True
    )
    if "manager_id" in body:
        get_or_404(session, User, body["manager_id"], "Project manager not found.")
    apply_changes(project, body)
    session.commit()
    return project


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: PathId, session: DbSession) -> None:
    project = get_or_404(
        session, Project, project_id, "Project not found.", for_update=True
    )
    session.delete(project)
    session.commit()


@router.get("/{project_id}/members", response_model=list[MemberRead])
def list_members(project_id: PathId, session: DbSession) -> Sequence[ProjectMember]:
    get_or_404(session, Project, project_id, "Project not found.")
    query = (
        select(ProjectMember)
        .where(ProjectMember.project_id == project_id)
        .order_by(ProjectMember.user_id)
    )
    return session.scalars(query).all()


@router.post("/{project_id}/members", response_model=MemberRead, status_code=201)
def add_member(
    project_id: PathId, body: MemberCreate, session: DbSession
) -> ProjectMember:
    get_or_404(session, Project, project_id, "Project not found.")
    get_or_404(session, User, body.user_id, "User not found.")
    member = ProjectMember(project_id=project_id, user_id=body.user_id)
    session.add(member)
    session.commit()
    return member


@router.delete("/{project_id}/members/{user_id}", status_code=204)
def remove_member(project_id: PathId, user_id: PathId, session: DbSession) -> None:
    get_or_404(session, Project, project_id, "Project not found.")
    get_or_404(session, User, user_id, "User not found.")
    member = get_or_404(
        session,
        ProjectMember,
        (project_id, user_id),
        "Project member not found.",
        for_update=True,
    )
    session.delete(member)
    session.commit()
