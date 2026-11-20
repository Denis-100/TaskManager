from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from backend.api.access import (
    can_manage_project,
    project_for_access,
    visible_project_ids,
)
from backend.api.authentication import CurrentUser
from backend.api.dependencies import DbSession, PathId, apply_changes, get_or_404
from backend.api.schemas import MAX_ID, TaskCreate, TaskRead, TaskUpdate
from backend.db.models import Project, Task, User

router = APIRouter(prefix="/tasks", tags=["Tasks"])


@router.post("", response_model=TaskRead, status_code=201)
def create_task(body: TaskCreate, session: DbSession, actor: CurrentUser) -> Task:
    project_for_access(session, actor, body.project_id, manage=True, lock=True)
    if body.assigned_to_id is not None:
        get_or_404(session, User, body.assigned_to_id, "Assignee not found.")
    task = Task(**body.model_dump(exclude_unset=True))
    session.add(task)
    session.commit()
    return task


@router.get("", response_model=list[TaskRead])
def list_tasks(
    session: DbSession,
    actor: CurrentUser,
    project_id: Annotated[int | None, Query(gt=0, le=MAX_ID)] = None,
) -> Sequence[Task]:
    query = (
        select(Task)
        .where(Task.project_id.in_(visible_project_ids(actor)))
        .order_by(Task.id)
    )
    if project_id is not None:
        project_for_access(session, actor, project_id)
        query = query.where(Task.project_id == project_id)
    return session.scalars(query).all()


def task_for_access(session: DbSession, actor: User, task_id: int) -> Task:
    task = session.scalar(
        select(Task).where(
            Task.id == task_id, Task.project_id.in_(visible_project_ids(actor))
        )
    )
    if task is None:
        raise HTTPException(404, "Task not found.")
    return task


def lock_task_and_project(
    session: DbSession, actor: User, task_id: int
) -> tuple[Task, Project]:
    task = task_for_access(session, actor, task_id)
    # Use the same lock order as member changes and project deletion.
    project = project_for_access(session, actor, task.project_id, lock=True)
    task = get_or_404(session, Task, task_id, "Task not found.", for_update=True)
    if task.project_id != project.id:
        raise HTTPException(409, "The task changed projects. Retry the request.")
    return task, project


@router.get("/{task_id}", response_model=TaskRead)
def read_task(task_id: PathId, session: DbSession, actor: CurrentUser) -> Task:
    return task_for_access(session, actor, task_id)


@router.patch("/{task_id}", response_model=TaskRead)
def update_task(
    task_id: PathId, body: TaskUpdate, session: DbSession, actor: CurrentUser
) -> Task:
    task, project = lock_task_and_project(session, actor, task_id)
    if not can_manage_project(actor, project):
        if task.assigned_to_id != actor.id or set(body) != {"status"}:
            raise HTTPException(
                403, "You can only change the status of a task assigned to you."
            )
    if "project_id" in body and body["project_id"] != task.project_id:
        project_for_access(session, actor, body["project_id"], manage=True, lock=True)
    assignee_id = body.get("assigned_to_id")
    if assignee_id is not None:
        get_or_404(session, User, assignee_id, "Assignee not found.")
    apply_changes(task, body)
    session.commit()
    return task


@router.delete("/{task_id}", status_code=204)
def delete_task(task_id: PathId, session: DbSession, actor: CurrentUser) -> None:
    task, project = lock_task_and_project(session, actor, task_id)
    if not can_manage_project(actor, project):
        raise HTTPException(403, "Project management access required.")
    session.delete(task)
    session.commit()
