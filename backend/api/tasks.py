from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from backend.api.dependencies import DbSession, PathId, apply_changes, get_or_404
from backend.api.schemas import MAX_ID, TaskCreate, TaskRead, TaskUpdate
from backend.db.models import Project, Task, User

router = APIRouter(prefix="/tasks", tags=["Tasks"])


@router.post("", response_model=TaskRead, status_code=201)
def create_task(body: TaskCreate, session: DbSession) -> Task:
    get_or_404(session, Project, body.project_id, "Project not found.")
    if body.assigned_to_id is not None:
        get_or_404(session, User, body.assigned_to_id, "Assignee not found.")
    task = Task(**body.model_dump(exclude_unset=True))
    session.add(task)
    session.commit()
    return task


@router.get("", response_model=list[TaskRead])
def list_tasks(
    session: DbSession,
    project_id: Annotated[int | None, Query(gt=0, le=MAX_ID)] = None,
) -> Sequence[Task]:
    query = select(Task).order_by(Task.id)
    if project_id is not None:
        get_or_404(session, Project, project_id, "Project not found.")
        query = query.where(Task.project_id == project_id)
    return session.scalars(query).all()


@router.get("/{task_id}", response_model=TaskRead)
def read_task(task_id: PathId, session: DbSession) -> Task:
    return get_or_404(session, Task, task_id, "Task not found.")


@router.patch("/{task_id}", response_model=TaskRead)
def update_task(task_id: PathId, body: TaskUpdate, session: DbSession) -> Task:
    task = get_or_404(session, Task, task_id, "Task not found.", for_update=True)
    if "project_id" in body:
        get_or_404(session, Project, body["project_id"], "Project not found.")
    assignee_id = body.get("assigned_to_id")
    if assignee_id is not None:
        get_or_404(session, User, assignee_id, "Assignee not found.")
    apply_changes(task, body)
    session.commit()
    return task


@router.delete("/{task_id}", status_code=204)
def delete_task(task_id: PathId, session: DbSession) -> None:
    task = get_or_404(session, Task, task_id, "Task not found.", for_update=True)
    session.delete(task)
    session.commit()
