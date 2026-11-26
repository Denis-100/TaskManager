from collections.abc import Sequence

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy import select, update
from sqlalchemy.orm import Session, joinedload

from backend.api.auth import get_current_user
from backend.api.dependencies import get_session
from backend.api.schemas import (
    MAX_ID,
    MemberCreate,
    MemberRead,
    ProjectCompletion,
    ProjectCreate,
    ProjectRead,
    ProjectUpdate,
)
from backend.db.models import Project, ProjectMember, Task, User

router = APIRouter(prefix="/projects", tags=["Projects"])


def can_manage_project(user: User, project: Project) -> bool:
    return user.role == "admin" or (
        user.role == "manager" and project.manager_id == user.id
    )


def check_project_access(session: Session, actor: User, project: Project) -> None:
    if can_manage_project(actor, project):
        return
    if session.get(ProjectMember, (project.id, actor.id)) is None:
        raise HTTPException(404, "Project not found.")


def project_for_access(session: Session, actor: User, project_id: int) -> Project:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Project not found.")
    check_project_access(session, actor, project)
    return project


def project_for_update(session: Session, actor: User, project_id: int) -> Project:
    # Writes to the same project wait until this transaction ends.
    project = session.get(Project, project_id, with_for_update=True)
    if project is None:
        raise HTTPException(404, "Project not found.")
    check_project_access(session, actor, project)
    return project


def project_for_edit(session: Session, actor: User, project_id: int) -> Project:
    project = project_for_update(session, actor, project_id)
    if not can_manage_project(actor, project):
        raise HTTPException(403, "Project management access required.")
    return project


def require_active_project(project: Project) -> None:
    if project.is_completed:
        raise HTTPException(409, "Проект завершён. Сначала откройте его повторно.")


def get_project_manager(session: Session, manager_id: int) -> User:
    # This lock also stops a simultaneous role change until the project is saved.
    manager = session.get(
        User, manager_id, with_for_update=True, populate_existing=True
    )
    if manager is None:
        raise HTTPException(404, "Project manager not found.")
    return manager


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
    manager = get_project_manager(session, body.manager_id)
    if manager.role not in {"admin", "manager"}:
        raise HTTPException(422, "The project manager must have a manager or admin role.")
    project = Project(
        name=body.name,
        description=body.description,
        manager_id=manager.id,
    )
    session.add(project)
    session.flush()  # PostgreSQL assigns the project ID here.
    # Databases created by the design branch add the manager through a trigger.
    if session.get(ProjectMember, (project.id, manager.id)) is None:
        session.add(ProjectMember(project_id=project.id, user_id=manager.id))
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
    project = project_for_edit(session, actor, project_id)
    if body.manager_id is not None and body.manager_id != project.manager_id:
        require_active_project(project)
        manager = get_project_manager(session, body.manager_id)
        if manager.role != "manager":
            raise HTTPException(422, "The new project manager must have the manager role.")
        project.manager_id = manager.id
        if session.get(ProjectMember, (project.id, manager.id)) is None:
            session.add(ProjectMember(project_id=project.id, user_id=manager.id))
    if body.name is not None:
        project.name = body.name
    if "description" in body.model_fields_set:
        project.description = body.description
    session.commit()
    return project


@router.patch("/{project_id}/completion", response_model=ProjectRead)
def set_project_completion(
    body: ProjectCompletion,
    project_id: int = Path(gt=0, le=MAX_ID),
    session: Session = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> Project:
    project = project_for_edit(session, actor, project_id)
    if body.is_completed and session.scalar(
        select(Task.id).where(Task.project_id == project_id, Task.status != "done").limit(1)
    ) is not None:
        raise HTTPException(409, "В проекте есть незавершённые задачи. Сначала завершите их.")
    project.is_completed = body.is_completed
    session.commit()
    return project


@router.delete("/{project_id}", status_code=204)
def delete_project(
    project_id: int = Path(gt=0, le=MAX_ID),
    session: Session = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> None:
    project = project_for_edit(session, actor, project_id)
    require_active_project(project)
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
    require_active_project(project_for_edit(session, actor, project_id))
    user = session.get(User, body.user_id)
    if user is None:
        raise HTTPException(404, "User not found.")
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
    project = project_for_edit(session, actor, project_id)
    require_active_project(project)
    if user_id == project.manager_id:
        raise HTTPException(409, "The project manager must remain a member.")
    member = session.get(ProjectMember, (project_id, user_id))
    if member is None:
        raise HTTPException(404, "Project member not found.")
    session.execute(
        update(Task)
        .where(Task.project_id == project_id, Task.assigned_to_id == user_id)
        .values(assigned_to_id=None)
    )
    session.delete(member)
    session.commit()
