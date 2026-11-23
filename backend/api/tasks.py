from collections.abc import Sequence

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from backend.api.auth import get_current_user
from backend.api.dependencies import get_session
from backend.api.projects import (
    can_manage_project,
    project_for_access,
    project_for_edit,
)
from backend.api.schemas import MAX_ID, TaskCreate, TaskRead, TaskUpdate
from backend.db.models import Project, ProjectMember, Task, User

router = APIRouter(prefix="/tasks", tags=["Tasks"])


def visible_tasks(actor: User):
    query = select(Task)
    if actor.role == "admin":
        return query
    assigned = Task.assigned_to_id == actor.id
    if actor.role == "manager":
        managed = select(Project.id).where(Project.manager_id == actor.id)
        return query.where(or_(assigned, Task.project_id.in_(managed)))
    return query.where(assigned)


def check_assignee(session: Session, project_id: int, user_id: int | None) -> None:
    if user_id is not None and session.get(ProjectMember, (project_id, user_id)) is None:
        raise HTTPException(422, "The assignee must be a member of the project.")


def task_for_change(session: Session, actor: User, task_id: int) -> tuple[Task, bool]:
    task = find_visible_task(session, actor, task_id)
    project = project_for_access(session, actor, task.project_id, lock=True)

    # Recheck the assignment: removing a user can unassign the task in PostgreSQL.
    task = session.get(Task, task_id, with_for_update=True, populate_existing=True)
    if task is None:
        raise HTTPException(404, "Task not found.")
    can_manage = can_manage_project(actor, project)
    if not can_manage and task.assigned_to_id != actor.id:
        raise HTTPException(404, "Task not found.")
    return task, can_manage


@router.post("", response_model=TaskRead, status_code=201)
def create_task(
    body: TaskCreate,
    session: Session = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> Task:
    project_for_edit(session, actor, body.project_id)
    check_assignee(session, body.project_id, body.assigned_to_id)
    task = Task(**body.model_dump(exclude_unset=True))
    session.add(task)
    session.commit()
    return task


@router.get("", response_model=list[TaskRead])
def list_tasks(
    session: Session = Depends(get_session),
    actor: User = Depends(get_current_user),
    project_id: int | None = Query(default=None, gt=0, le=MAX_ID),
) -> Sequence[Task]:
    query = visible_tasks(actor)
    if project_id is not None:
        project_for_access(session, actor, project_id)
        query = query.where(Task.project_id == project_id)
    return session.scalars(query.order_by(Task.id)).all()


@router.get("/{task_id}", response_model=TaskRead)
def read_task(
    task_id: int = Path(gt=0, le=MAX_ID),
    session: Session = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> Task:
    return find_visible_task(session, actor, task_id)


def find_visible_task(session: Session, actor: User, task_id: int) -> Task:
    task = session.scalar(visible_tasks(actor).where(Task.id == task_id))
    if task is None:
        raise HTTPException(404, "Task not found.")
    return task


@router.patch("/{task_id}", response_model=TaskRead)
def update_task(
    body: TaskUpdate,
    task_id: int = Path(gt=0, le=MAX_ID),
    session: Session = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> Task:
    task, manage = task_for_change(session, actor, task_id)
    changes = body.model_dump(exclude_unset=True)
    if not manage and changes.keys() != {"status"}:
        raise HTTPException(
            403, "You can only change the status of a task assigned to you."
        )
    if "assigned_to_id" in changes:
        check_assignee(session, task.project_id, body.assigned_to_id)
    for field, value in changes.items():
        setattr(task, field, value)
    session.commit()
    return task


@router.delete("/{task_id}", status_code=204)
def delete_task(
    task_id: int = Path(gt=0, le=MAX_ID),
    session: Session = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> None:
    task, manage = task_for_change(session, actor, task_id)
    if not manage:
        raise HTTPException(403, "Project management access required.")
    session.delete(task)
    session.commit()
