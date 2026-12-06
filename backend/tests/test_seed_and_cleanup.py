from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select, update

from backend.db.models import Project, ProjectMember, Task, User
from seed import ACCOUNTS, PASSWORD, demo_email, seed_database


def counts(database):
    with database.connect() as connection:
        return tuple(
            connection.scalar(select(func.count()).select_from(table))
            for table in (User, Project, ProjectMember, Task)
        )


def test_seed_preserves_existing_data_and_is_idempotent(
    client, database, sign_in, admin
):
    admin_id = client.get("/auth/me", headers=admin).json()["id"]
    existing = client.post(
        "/projects",
        json={"name": "Existing project", "manager_id": admin_id},
        headers=admin,
    ).json()
    with database.connect() as connection:
        admin_hash = connection.scalar(
            select(User.password_hash).where(User.id == admin_id)
        )

    assert seed_database(database) is True
    assert counts(database) == (8, 5, 12, 14)
    for login, first_name, last_name, role in ACCOUNTS:
        headers = sign_in(login, PASSWORD)
        profile = client.get("/auth/me", headers=headers).json()
        assert (profile["first_name"], profile["last_name"], profile["role"]) == (
            first_name,
            last_name,
            role,
        )

        assert profile["email"] == demo_email(login)
        assert profile["is_main_admin"] is False

    tasks = client.get("/tasks", headers=admin).json()
    assert {task["status"] for task in tasks} == {"todo", "in_progress", "done"}
    assert {task["priority"] for task in tasks} == {"low", "medium", "high"}
    assert any(task["assigned_to_id"] is None for task in tasks)
    assert any(task["deadline"] is None for task in tasks)
    with database.begin() as connection:
        connection.execute(
            update(User).where(User.login == "demo_anna").values(first_name="Edited")
        )
    assert seed_database(database) is False
    assert counts(database) == (8, 5, 12, 14)
    assert client.get(f"/projects/{existing['id']}", headers=admin).json() == existing
    assert client.get("/tasks", headers=admin).json() == tasks
    with database.connect() as connection:
        assert (
            connection.scalar(select(User.first_name).where(User.login == "demo_anna"))
            == "Edited"
        )
        assert (
            connection.scalar(select(User.password_hash).where(User.id == admin_id))
            == admin_hash
        )


def test_cleanup_permissions_password_and_retained_admin(
    client, database, sign_in, admin
):
    assert seed_database(database)
    path = "/users/clear-database"
    current_password = "Changed-for-cleanup-2026"
    assert (
        client.post(
            "/auth/change-password",
            json={"old_password": "admin", "new_password": current_password},
            headers=admin,
        ).status_code
        == 204
    )
    admin = sign_in("admin", current_password)
    profile = client.get("/auth/me", headers=admin).json()
    member = sign_in("demo_ivan", PASSWORD)
    manager = sign_in("demo_anna", PASSWORD)
    admin_candidate = sign_in("demo_admin", PASSWORD)
    before = counts(database)
    response = client.post(path, json={"password": PASSWORD}, headers=admin_candidate)
    assert response.status_code == 403
    assert (
        response.json()["detail"]
        == "Only the main administrator can clear the database."
    )
    assert profile["is_main_admin"] is True

    assert client.post(path, json={"password": current_password}).status_code == 401
    for headers in (member, manager):
        response = client.post(path, json={"password": PASSWORD}, headers=headers)
        assert response.status_code == 403
        assert response.json()["detail"] == "Administrator access required."
    response = client.post(path, json={"password": "admin"}, headers=admin)
    assert response.status_code == 403
    assert response.json()["detail"] == "Incorrect current password."
    assert counts(database) == before

    response = client.post(path, json={"password": current_password}, headers=admin)
    assert response.status_code == 204
    assert counts(database) == (1, 0, 0, 0)
    assert client.get("/auth/me", headers=admin).json() == profile
    assert (
        client.get("/auth/me", headers=sign_in("admin", current_password)).json()
        == profile
    )
    for headers in (member, manager, admin_candidate):
        assert client.get("/auth/me", headers=headers).status_code == 401
    assert seed_database(database) is True
    assert counts(database) == (8, 4, 11, 14)


def test_demo_projects_and_roles(client, database, sign_in, admin):
    assert seed_database(database)
    anna = sign_in("demo_anna", PASSWORD)
    max_headers = sign_in("demo_max", PASSWORD)
    ivan = sign_in("demo_ivan", PASSWORD)
    demo_admin = sign_in("demo_admin", PASSWORD)
    accounts = client.get("/users", headers=demo_admin).json()
    trial = next(account for account in accounts if account["login"] == "demo_trial")
    role_path = f"/users/{trial['id']}"
    assert (
        client.patch(role_path, json={"role": "admin"}, headers=demo_admin).status_code
        == 403
    )
    assert (
        client.patch(role_path, json={"role": "admin"}, headers=admin).status_code
        == 200
    )
    assert (
        client.patch(role_path, json={"role": "manager"}, headers=admin).status_code
        == 200
    )

    projects = {
        project["name"]: project
        for project in client.get("/projects", headers=admin).json()
    }
    site = projects["Демо: Сайт команды"]
    slides = projects["Демо: Учебная презентация"]
    docs = projects["Демо: Подготовка документации"]
    closed = projects["Демо: Завершённый проект"]
    assert {
        project["id"] for project in client.get("/projects", headers=ivan).json()
    } == {site["id"], slides["id"]}
    assert client.get(f"/projects/{docs['id']}", headers=max_headers).status_code == 404

    my_tasks = client.get(
        "/tasks", params={"assigned_to_me": True}, headers=ivan
    ).json()
    assert {task["title"] for task in my_tasks} == {
        "Обновить контакты",
        "Сверстать главную страницу",
        "Записать пример работы",
    }
    overdue = next(task for task in my_tasks if task["title"] == "Обновить контакты")
    assert overdue["status"] == "todo"
    assert datetime.fromisoformat(overdue["deadline"]) < datetime.now(UTC)
    completed = client.patch(
        f"/tasks/{overdue['id']}", json={"status": "done"}, headers=ivan
    )
    assert completed.status_code == 200
    assert completed.json()["deadline"] == overdue["deadline"]

    for project, members in (
        (site, {"demo_anna", "demo_ivan", "demo_maria"}),
        (slides, {"demo_max", "demo_ivan", "demo_maria", "demo_oleg"}),
        (docs, {"demo_anna", "demo_maria"}),
        (closed, {"demo_max", "demo_oleg"}),
    ):
        result = client.get(f"/projects/{project['id']}/members", headers=admin)
        assert {member["user"]["login"] for member in result.json()} == members

    for project in (docs, closed):
        tasks = client.get(
            "/tasks", params={"project_id": project["id"]}, headers=admin
        ).json()
        assert tasks and all(task["status"] == "done" for task in tasks)
    assert docs["is_completed"] is False and closed["is_completed"] is True
    assert (
        client.patch(
            f"/projects/{site['id']}/completion",
            json={"is_completed": True},
            headers=anna,
        ).status_code
        == 409
    )
    for done in (True, False):
        response = client.patch(
            f"/projects/{docs['id']}/completion",
            json={"is_completed": done},
            headers=anna,
        )
        assert response.status_code == 200 and response.json()["is_completed"] is done

    assert (
        client.post(
            "/tasks",
            json={"title": "Blocked", "project_id": closed["id"]},
            headers=max_headers,
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/projects/{closed['id']}/members",
            json={"user_id": trial["id"]},
            headers=max_headers,
        ).status_code
        == 409
    )
    assert (
        client.patch(
            f"/projects/{closed['id']}/completion",
            json={"is_completed": False},
            headers=max_headers,
        ).status_code
        == 200
    )


@pytest.mark.parametrize(
    "collision",
    [
        {"login": "DEMO_ANNA"},
        {"email": "DEMO_ANNA@example.com"},
    ],
)
def test_seed_skips_entire_set_on_collision(client, database, admin, collision):
    body = {
        "login": "existing",
        "first_name": "Existing",
        "last_name": "User",
        "password": PASSWORD,
    }
    assert (
        client.post("/users", json={**body, **collision}, headers=admin).status_code
        == 201
    )
    assert seed_database(database) is False
    assert counts(database) == (2, 0, 0, 0)
