from collections.abc import Sequence

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.api.auth import get_current_user
from backend.api.dependencies import apply_changes, get_or_404, get_session
from backend.api.schemas import (
    MAX_ID,
    MemberCreate,
    MemberRead,
    ProjectCreate,
    ProjectRead,
    ProjectUpdate,
)
from backend.db.models import Project, ProjectMember, User

router = APIRouter(prefix="/projects", tags=["Projects"])


def can_manage_project(user: User, project: Project) -> bool:
    return user.role == "admin" or (
        user.role == "manager" and project.manager_id == user.id
    )


def project_for_access(
    session: Session,
    actor: User,
    project_id: int,
    *,
    manage: bool = False,
    lock: bool = False,
) -> Project:
    project = get_or_404(session, Project, project_id, "Project not found.", lock=lock)
    if can_manage_project(actor, project):
        return project
    if session.get(ProjectMember, (project_id, actor.id)) is None:
        raise HTTPException(404, "Project not found.")
    if manage:
        raise HTTPException(403, "Project management access required.")
    return project


def validate_manager(
    session: Session, manager_id: int, *, transfer: bool = False
) -> None:
    # Coordinate with role changes while checking who may lead a project.
    manager = get_or_404(
        session, User, manager_id, "Project manager not found.", lock=True
    )
    if transfer and manager.role != "manager":
        raise HTTPException(422, "The new project manager must have the manager role.")
    if manager.role not in {"admin", "manager"}:
        raise HTTPException(
            422, "The project manager must have a manager or admin role."
        )


@router.post("", response_model=ProjectRead, status_code=201)
def create_project(
    body: ProjectCreate,
    session: Session = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> Project:
    if actor.role != "admin" and (
        actor.role != "manager" or body.manager_id != actor.id
    ):
        raise HTTPException(403, "Managers can only create projects they lead.")
    validate_manager(session, body.manager_id)
    project = Project(**body.model_dump())
    session.add(project)
    session.commit()
    return project


@router.get("", response_model=list[ProjectRead])
def list_projects(
    session: Session = Depends(get_session), actor: User = Depends(get_current_user)
) -> Sequence[Project]:
    query = select(Project)
    if actor.role != "admin":
        memberships = select(ProjectMember.project_id).where(
            ProjectMember.user_id == actor.id
        )
        query = query.where(Project.id.in_(memberships))
    return session.scalars(query.order_by(Project.id)).all()


@router.get("/{project_id}", response_model=ProjectRead)
def read_project(
    project_id: int = Path(gt=0, le=MAX_ID),
    session: Session = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> Project:
    return project_for_access(session, actor, project_id)


@router.patch("/{project_id}", response_model=ProjectRead)
def update_project(
    body: ProjectUpdate,
    project_id: int = Path(gt=0, le=MAX_ID),
    session: Session = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> Project:
    project = project_for_access(session, actor, project_id, manage=True, lock=True)
    changes = body.model_dump(exclude_unset=True)
    if body.manager_id is not None and body.manager_id != project.manager_id:
        validate_manager(session, body.manager_id, transfer=True)
    apply_changes(project, changes)
    session.commit()
    return project


@router.delete("/{project_id}", status_code=204)
def delete_project(
    project_id: int = Path(gt=0, le=MAX_ID),
    session: Session = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> None:
    project = project_for_access(session, actor, project_id, manage=True, lock=True)
    session.delete(project)
    session.commit()


@router.get("/{project_id}/members", response_model=list[MemberRead])
def list_members(
    project_id: int = Path(gt=0, le=MAX_ID),
    session: Session = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> Sequence[ProjectMember]:
    project_for_access(session, actor, project_id)
    query = (
        select(ProjectMember)
        .options(joinedload(ProjectMember.user))
        .where(ProjectMember.project_id == project_id)
        .order_by(ProjectMember.user_id)
    )
    return session.scalars(query).all()


@router.post("/{project_id}/members", response_model=MemberRead, status_code=201)
def add_member(
    body: MemberCreate,
    project_id: int = Path(gt=0, le=MAX_ID),
    session: Session = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> ProjectMember:
    project_for_access(session, actor, project_id, manage=True, lock=True)
    user = get_or_404(session, User, body.user_id, "User not found.")
    member = ProjectMember(project_id=project_id, user=user)
    session.add(member)
    session.commit()
    return member


@router.delete("/{project_id}/members/{user_id}", status_code=204)
def remove_member(
    project_id: int = Path(gt=0, le=MAX_ID),
    user_id: int = Path(gt=0, le=MAX_ID),
    session: Session = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> None:
    project = project_for_access(session, actor, project_id, manage=True, lock=True)
    if user_id == project.manager_id:
        raise HTTPException(409, "The project manager must remain a member.")
    member = get_or_404(
        session, ProjectMember, (project_id, user_id), "Project member not found."
    )
    session.delete(member)
    session.commit()
