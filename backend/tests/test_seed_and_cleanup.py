from sqlalchemy import func, select, text, update

from backend.db.models import Project, ProjectMember, Task, User
from seed import ACCOUNTS, PASSWORD, seed_database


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
    assert counts(database) == (6, 3, 7, 6)
    for login, first_name, last_name, role in ACCOUNTS:
        headers = sign_in(login, PASSWORD)
        profile = client.get("/auth/me", headers=headers).json()
        assert (profile["first_name"], profile["last_name"], profile["role"]) == (
            first_name,
            last_name,
            role,
        )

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
    assert counts(database) == (6, 3, 7, 6)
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
    # Verify that the current account is the only administrator retained.
    with database.begin() as connection:
        connection.execute(
            update(User).where(User.login == "demo_max").values(role="admin")
        )
    admin_candidate = sign_in("demo_max", PASSWORD)
    before = counts(database)

    assert client.post(path, json={"password": current_password}).status_code == 401
    for headers in (member, manager):
        response = client.post(path, json={"password": PASSWORD}, headers=headers)
        assert response.status_code == 403
        assert response.json()["detail"] == "Administrator access required."
    response = client.post(path, json={"password": "admin"}, headers=admin)
    assert response.status_code == 403
    assert response.json()["detail"] == "Incorrect current password."
    assert counts(database) == before

    with database.begin() as connection:
        connection.execute(text("LOCK TABLE projects IN ROW EXCLUSIVE MODE"))
        assert (
            client.post(
                path, json={"password": current_password}, headers=admin
            ).status_code
            == 409
        )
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
    assert counts(database) == (6, 2, 6, 6)
