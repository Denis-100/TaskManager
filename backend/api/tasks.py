from collections.abc import Sequence

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from backend.api.auth import get_current_user
from backend.api.dependencies import apply_changes, get_or_404, get_session
from backend.api.projects import can_manage_project, project_for_access
from backend.api.schemas import MAX_ID, TaskCreate, TaskRead, TaskUpdate
from backend.db.models import Project, Task, User

router = APIRouter(prefix="/tasks", tags=["Tasks"])


def visible_tasks(actor: User) -> Select:
    query = select(Task)
    if actor.role == "admin":
        return query
    assigned = Task.assigned_to_id == actor.id
    if actor.role == "manager":
        managed = select(Project.id).where(Project.manager_id == actor.id)
        return query.where(or_(assigned, Task.project_id.in_(managed)))
    return query.where(assigned)


def task_for_change(session: Session, actor: User, task_id: int) -> tuple[Task, bool]:
    task = find_visible_task(session, actor, task_id)
    # Keep the same lock order as membership changes: project, then task.
    project = project_for_access(session, actor, task.project_id, lock=True)
    task = get_or_404(session, Task, task_id, "Task not found.", lock=True)
    manage = can_manage_project(actor, project)
    if not manage and task.assigned_to_id != actor.id:
        raise HTTPException(404, "Task not found.")
    return task, manage


@router.post("", response_model=TaskRead, status_code=201)
def create_task(
    body: TaskCreate,
    session: Session = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> Task:
    project_for_access(session, actor, body.project_id, manage=True, lock=True)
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
    apply_changes(task, changes)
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
