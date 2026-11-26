from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from backend.api.auth import get_current_user
from backend.api.dependencies import get_session
from backend.api.projects import (
    can_manage_project,
    project_for_access,
    project_for_edit,
    project_for_update,
    require_active_project,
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


def check_deadline(deadline: datetime | None, minimum: int) -> None:
    if deadline is None:
        return
    minutes_left = (deadline - datetime.now(UTC)) // timedelta(minutes=1)
    if minutes_left < minimum:
        detail = (
            f"Дедлайн должен быть минимум через {minimum} мин. от текущего времени"
            if minimum
            else "Дедлайн не может быть в прошлом"
        )
        raise HTTPException(422, detail)


def check_assignee(session: Session, project_id: int, user_id: int | None) -> None:
    if user_id is None:
        return
    member = session.get(ProjectMember, (project_id, user_id))
    if member is None:
        raise HTTPException(422, "The assignee must be a member of the project.")


def task_for_update(session: Session, actor: User, task_id: int) -> tuple[Task, bool]:
    task = find_visible_task(session, actor, task_id)
    project = project_for_update(session, actor, task.project_id)

    # Reload the task after locking the project. Its assignee may have changed.
    task = session.get(Task, task_id, with_for_update=True, populate_existing=True)
    if task is None:
        raise HTTPException(404, "Task not found.")
    can_manage = can_manage_project(actor, project)
    if not can_manage and task.assigned_to_id != actor.id:
        raise HTTPException(404, "Task not found.")
    require_active_project(project)
    return task, can_manage


@router.post("", response_model=TaskRead, status_code=201)
def create_task(
    request: Request,
    body: TaskCreate,
    session: Session = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> Task:
    require_active_project(project_for_edit(session, actor, body.project_id))
    check_assignee(session, body.project_id, body.assigned_to_id)
    check_deadline(body.deadline, request.app.state.min_deadline_minutes)
    task = Task(
        project_id=body.project_id,
        title=body.title,
        description=body.description,
        assigned_to_id=body.assigned_to_id,
        status=body.status,
        priority=body.priority,
        deadline=body.deadline,
    )
    session.add(task)
    session.commit()
    return task


@router.get("", response_model=list[TaskRead])
def list_tasks(
    session: Session = Depends(get_session),
    actor: User = Depends(get_current_user),
    project_id: int | None = Query(default=None, gt=0, le=MAX_ID),
    assigned_to_me: bool = False,
) -> Sequence[Task]:
    query = visible_tasks(actor)
    if assigned_to_me:
        query = query.where(Task.assigned_to_id == actor.id)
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
    request: Request,
    body: TaskUpdate,
    task_id: int = Path(gt=0, le=MAX_ID),
    session: Session = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> Task:
    task, can_manage = task_for_update(session, actor, task_id)
    sent_fields = body.model_fields_set
    if not can_manage and sent_fields != {"status"}:
        raise HTTPException(
            403, "You can only change the status of a task assigned to you."
        )
    if "deadline" in sent_fields and body.deadline != task.deadline:
        check_deadline(body.deadline, request.app.state.min_deadline_minutes)
        task.deadline = body.deadline
    if body.title is not None:
        task.title = body.title
    if "description" in sent_fields:
        task.description = body.description
    if "assigned_to_id" in sent_fields:
        check_assignee(session, task.project_id, body.assigned_to_id)
        task.assigned_to_id = body.assigned_to_id
    if body.status is not None:
        task.status = body.status
    if body.priority is not None:
        task.priority = body.priority

    session.commit()
    return task


@router.delete("/{task_id}", status_code=204)
def delete_task(
    task_id: int = Path(gt=0, le=MAX_ID),
    session: Session = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> None:
    task, can_manage = task_for_update(session, actor, task_id)
    if not can_manage:
        raise HTTPException(403, "Project management access required.")
    session.delete(task)
    session.commit()
