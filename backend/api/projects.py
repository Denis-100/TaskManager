from collections.abc import Sequence

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from backend.api.access import (
    project_for_access,
    validate_project_manager,
    visible_project_ids,
)
from backend.api.authentication import CurrentUser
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
def create_project(
    body: ProjectCreate, session: DbSession, actor: CurrentUser
) -> Project:
    if actor.role != "admin" and (
        actor.role != "manager" or body.manager_id != actor.id
    ):
        raise HTTPException(403, "Managers can only create projects they lead.")
    validate_project_manager(session, body.manager_id)
    project = Project(**body.model_dump())
    session.add(project)
    session.commit()
    return project


@router.get("", response_model=list[ProjectRead])
def list_projects(session: DbSession, actor: CurrentUser) -> Sequence[Project]:
    query = select(Project).where(Project.id.in_(visible_project_ids(actor)))
    return session.scalars(query.order_by(Project.id)).all()


@router.get("/{project_id}", response_model=ProjectRead)
def read_project(project_id: PathId, session: DbSession, actor: CurrentUser) -> Project:
    return project_for_access(session, actor, project_id)


@router.patch("/{project_id}", response_model=ProjectRead)
def update_project(
    project_id: PathId, body: ProjectUpdate, session: DbSession, actor: CurrentUser
) -> Project:
    project = project_for_access(session, actor, project_id, manage=True, lock=True)
    if "manager_id" in body and body["manager_id"] != project.manager_id:
        if actor.role != "admin":
            raise HTTPException(
                403, "Only an administrator can reassign the project manager."
            )
        validate_project_manager(session, body["manager_id"])
    apply_changes(project, body)
    session.commit()
    return project


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: PathId, session: DbSession, actor: CurrentUser) -> None:
    project = project_for_access(session, actor, project_id, manage=True, lock=True)
    session.delete(project)
    session.commit()


@router.get("/{project_id}/members", response_model=list[MemberRead])
def list_members(
    project_id: PathId, session: DbSession, actor: CurrentUser
) -> Sequence[ProjectMember]:
    project_for_access(session, actor, project_id, manage=True)
    query = (
        select(ProjectMember)
        .where(ProjectMember.project_id == project_id)
        .order_by(ProjectMember.user_id)
    )
    return session.scalars(query).all()


@router.post("/{project_id}/members", response_model=MemberRead, status_code=201)
def add_member(
    project_id: PathId, body: MemberCreate, session: DbSession, actor: CurrentUser
) -> ProjectMember:
    project_for_access(session, actor, project_id, manage=True, lock=True)
    get_or_404(session, User, body.user_id, "User not found.")
    member = ProjectMember(project_id=project_id, user_id=body.user_id)
    session.add(member)
    session.commit()
    return member


@router.delete("/{project_id}/members/{user_id}", status_code=204)
def remove_member(
    project_id: PathId, user_id: PathId, session: DbSession, actor: CurrentUser
) -> None:
    project_for_access(session, actor, project_id, manage=True, lock=True)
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
