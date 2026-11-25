from datetime import UTC, datetime, timedelta, timezone

import jwt
from sqlalchemy import select, update

from backend.api import tasks as task_api
from backend.db.models import Task, User

PASSWORD = "Example-password-2026"


def account(login):
    return {
        "login": login,
        "first_name": "Test",
        "last_name": "User",
        "password": PASSWORD,
    }


def register(client, login):
    response = client.post("/auth/register", json=account(login))
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_registration_login_and_password_change(client, sign_in, database):
    user_id = register(client, "alice")
    headers = sign_in("ALICE", PASSWORD)
    profile = client.get("/auth/me", headers=headers).json()
    assert profile["id"] == user_id
    assert profile["role"] == "user"
    assert "password_hash" not in profile

    with database.connect() as connection:
        stored_hash = connection.scalar(
            select(User.password_hash).where(User.id == user_id)
        )
        assert stored_hash.startswith("$argon2id$")

    change = {"old_password": "wrong", "new_password": "New-password-2026"}
    assert (
        client.post("/auth/change-password", headers=headers, json=change).status_code
        == 403
    )
    change["old_password"] = PASSWORD
    assert (
        client.post("/auth/change-password", headers=headers, json=change).status_code
        == 204
    )
    assert (
        client.post(
            "/auth/login", json={"login": "alice", "password": PASSWORD}
        ).status_code
        == 401
    )
    assert (
        client.get(
            "/auth/me", headers=sign_in("alice", change["new_password"])
        ).status_code
        == 200
    )


def test_bearer_token_is_required_signed_and_time_limited(client, jwt_secret, admin):
    assert client.get("/auth/me").status_code == 401
    user_id = client.get("/auth/me", headers=admin).json()["id"]
    now = datetime.now(UTC)
    subject = {"sub": str(user_id)}
    invalid_tokens = [
        jwt.encode(subject, jwt_secret, algorithm="HS256"),
        jwt.encode(
            {**subject, "exp": now - timedelta(minutes=1)},
            jwt_secret,
            algorithm="HS256",
        ),
        jwt.encode(
            {**subject, "exp": now + timedelta(minutes=1)},
            "another-key-for-this-test-only-0000",
            algorithm="HS256",
        ),
    ]
    for token in invalid_tokens:
        response = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"


def test_user_crud_and_validation(client, admin):
    invalid = client.post("/auth/register", json={**account("alice"), "role": "admin"})
    assert invalid.status_code == 422
    invalid = client.post(
        "/auth/register", json={**account("alice"), "password": "test-short"}
    )
    assert invalid.status_code == 422
    assert "test-short" not in invalid.text

    created = client.post("/users", json=account("alice"), headers=admin)
    assert created.status_code == 201
    user = created.json()
    path = f"/users/{user['id']}"
    assert (
        client.post("/users", json=account("ALICE"), headers=admin).status_code == 409
    )
    assert client.get(path, headers=admin).json() == user
    updated = client.patch(
        path, json={"role": "manager", "first_name": "Alice"}, headers=admin
    )
    assert updated.json()["role"] == "manager"
    assert updated.json()["first_name"] == "Alice"
    assert (
        client.patch(path, json={"role": "admin"}, headers=admin).json()["role"]
        == "admin"
    )
    assert client.delete(path, headers=admin).status_code == 204
    assert client.get(path, headers=admin).status_code == 404

    admin_id = client.get("/auth/me", headers=admin).json()["id"]
    assert client.delete(f"/users/{admin_id}", headers=admin).status_code == 403


def test_project_members_tasks_and_roles(client, sign_in, admin):
    lead_id = register(client, "lead")
    member_id = register(client, "member")
    outsider_id = register(client, "outsider")
    lead = sign_in("lead", PASSWORD)
    member = sign_in("member", PASSWORD)
    outsider = sign_in("outsider", PASSWORD)
    lead_path = f"/users/{lead_id}"
    project_data = {"name": "Demo project", "manager_id": lead_id}
    assert client.post("/projects", json=project_data, headers=lead).status_code == 403

    assert (
        client.patch(lead_path, json={"role": "manager"}, headers=admin).status_code
        == 200
    )
    assert client.get("/auth/me", headers=lead).json()["role"] == "manager"
    assert client.get("/users", headers=lead).status_code == 403

    project = client.post("/projects", json=project_data, headers=lead)
    assert project.status_code == 201
    project_id = project.json()["id"]
    project_path = f"/projects/{project_id}"
    members = f"{project_path}/members"
    assert (
        client.patch(project_path, json={"name": "Updated"}, headers=lead).json()[
            "name"
        ]
        == "Updated"
    )
    assert client.get(project_path, headers=outsider).status_code == 404
    assert client.get(members, headers=lead).json()[0]["user_id"] == lead_id
    assert (
        client.post(members, json={"user_id": member_id}, headers=lead).status_code
        == 201
    )
    assert (
        client.post(members, json={"user_id": member_id}, headers=lead).status_code
        == 409
    )
    assert client.delete(f"{members}/{lead_id}", headers=lead).status_code == 409
    assert (
        client.patch(project_path, json={"name": "Denied"}, headers=member).status_code
        == 403
    )
    assert [row["id"] for row in client.get("/projects", headers=member).json()] == [
        project_id
    ]

    task_data = {
        "project_id": project_id,
        "title": "First task",
        "description": "Original description",
    }
    invalid = client.post(
        "/tasks", json={**task_data, "assigned_to_id": outsider_id}, headers=lead
    )
    assert invalid.status_code == 422
    assigned = client.post(
        "/tasks", json={**task_data, "assigned_to_id": member_id}, headers=lead
    )
    unassigned = client.post(
        "/tasks", json={**task_data, "title": "Unassigned"}, headers=lead
    )
    assert assigned.status_code == unassigned.status_code == 201
    task_id = assigned.json()["id"]
    response = client.patch(
        f"/tasks/{task_id}", json={"assigned_to_id": outsider_id}, headers=lead
    )
    assert response.status_code == 422
    task_path = f"/tasks/{task_id}"
    unassigned_path = f"/tasks/{unassigned.json()['id']}"

    assert client.get(task_path, headers=outsider).status_code == 404
    assert client.get(unassigned_path, headers=member).status_code == 404
    assert [row["id"] for row in client.get("/tasks", headers=member).json()] == [
        task_id
    ]
    assert (
        client.patch(task_path, json={"title": "Denied"}, headers=member).status_code
        == 403
    )
    assert (
        client.patch(task_path, json={"status": "done"}, headers=member).json()[
            "status"
        ]
        == "done"
    )
    assert client.delete(task_path, headers=member).status_code == 403
    response = client.patch(task_path, json={"priority": "high"}, headers=lead)
    assert response.status_code == 200
    updated = response.json()
    assert updated["priority"] == "high"
    assert updated["description"] == "Original description"
    assert updated["assigned_to_id"] == member_id

    response = client.patch(task_path, json={"description": None}, headers=lead)
    assert response.status_code == 200
    assert response.json()["description"] is None

    assert client.delete(f"{members}/{member_id}", headers=lead).status_code == 204
    assert client.get(task_path, headers=lead).json()["assigned_to_id"] is None
    assert client.get(project_path, headers=member).status_code == 404
    assert client.delete(task_path, headers=lead).status_code == 204
    assert (
        client.patch(lead_path, json={"role": "user"}, headers=admin).status_code == 409
    )
    assert client.delete(project_path, headers=lead).status_code == 204
    assert client.get(unassigned_path, headers=lead).status_code == 404
    assert (
        client.patch(lead_path, json={"role": "user"}, headers=admin).status_code == 200
    )


def test_admin_can_reassign_project_manager(client, sign_in, admin):
    first = register(client, "first")
    second = register(client, "second")
    for user_id in (first, second):
        assert (
            client.patch(
                f"/users/{user_id}", json={"role": "manager"}, headers=admin
            ).status_code
            == 200
        )
    project = client.post(
        "/projects", json={"name": "Demo", "manager_id": first}, headers=admin
    )
    assert project.status_code == 201
    path = f"/projects/{project.json()['id']}"

    first_headers = sign_in("first", PASSWORD)
    response = client.patch(path, json={"manager_id": second}, headers=admin)
    assert response.status_code == 200
    assert response.json()["manager_id"] == second
    assert (
        client.patch(path, json={"name": "Denied"}, headers=first_headers).status_code
        == 403
    )
    second_headers = sign_in("second", PASSWORD)
    assert (
        client.patch(path, json={"name": "Updated"}, headers=second_headers).status_code
        == 200
    )


def test_browser_entry_points_and_swagger(client):
    assert "TaskManager" in client.get("/").text
    assert "function api(" in client.get("/static/app.js").text
    assert client.get("/static/style.css").status_code == 200
    assert "Swagger UI" in client.get("/docs").text
    schema = client.get("/openapi.json").json()
    assert schema["components"]["securitySchemes"]["HTTPBearer"]["scheme"] == "bearer"


def test_directory_and_member_visibility(client, sign_in, admin):
    lead_id = register(client, "lead")
    assert (
        client.patch(
            f"/users/{lead_id}", json={"role": "manager"}, headers=admin
        ).status_code
        == 200
    )
    user = client.post(
        "/auth/register",
        json={
            **account("ivan"),
            "first_name": "Иван",
            "last_name": "Петров",
            "email": "ivan@example.test",
        },
    ).json()
    lead = sign_in("lead", PASSWORD)
    member = sign_in("ivan", PASSWORD)
    assert client.get("/users/directory", headers=member).status_code == 403
    assert client.get("/users", headers=lead).status_code == 403
    expected = {
        key: value
        for key, value in user.items()
        if key not in {"email", "is_main_admin"}
    }
    for query in ("Иван", "петров", "IVAN", "Петров Иван", "Иван ivan"):
        assert client.get(
            "/users/directory", params={"q": query, "role": "user"}, headers=lead
        ).json() == [expected]
    assert (
        client.get(
            "/users/directory", params={"q": "ivan", "role": "manager"}, headers=lead
        ).json()
        == []
    )
    assert client.get("/users/directory", params={"q": "%"}, headers=lead).json() == []
    assert (
        client.get("/users/directory", params={"q": "\x00"}, headers=lead).status_code
        == 422
    )

    project_id = client.post(
        "/projects", json={"name": "Team", "manager_id": lead_id}, headers=lead
    ).json()["id"]
    path = f"/projects/{project_id}/members"
    assert client.get(path, headers=member).status_code == 404
    response = client.post(path, json={"user_id": user["id"]}, headers=lead)
    assert response.status_code == 201
    assert response.json()["user"] == expected
    assert [
        row["user"]
        for row in client.get(path, headers=member).json()
        if row["user_id"] == user["id"]
    ] == [expected]
    assert client.delete(f"{path}/{lead_id}", headers=member).status_code == 403
    assert client.delete(f"{path}/{user['id']}", headers=lead).status_code == 204
    assert client.get(path, headers=member).status_code == 404


def test_profile_and_account_deletion(client, sign_in, admin):
    user_id = register(client, "ivan")
    headers = sign_in("ivan", PASSWORD)
    profile = {
        "first_name": "Иван",
        "last_name": "Петров",
        "email": "ivan@example.test",
    }
    response = client.patch("/auth/me", json=profile, headers=headers)
    assert response.status_code == 200
    assert response.json() == {
        **profile,
        "id": user_id,
        "login": "ivan",
        "role": "user",
        "is_main_admin": False,
    }
    assert (
        client.patch("/auth/me", json={"role": "admin"}, headers=headers).status_code
        == 422
    )
    assert (
        client.patch("/auth/me", json={"login": "other"}, headers=headers).status_code
        == 422
    )
    assert (
        client.patch(
            "/auth/me", json={"email": "IVAN@example.test"}, headers=admin
        ).status_code
        == 409
    )
    assert (
        client.patch("/auth/me", json={"email": None}, headers=headers).json()["email"]
        is None
    )
    assert (
        client.patch(
            "/auth/me", json={"first_name": "   "}, headers=headers
        ).status_code
        == 422
    )
    assert client.delete("/auth/me", headers=admin).status_code == 403

    admin_id = client.get("/auth/me", headers=admin).json()["id"]
    project_id = client.post(
        "/projects", json={"name": "Team", "manager_id": admin_id}, headers=admin
    ).json()["id"]
    assert (
        client.post(
            f"/projects/{project_id}/members", json={"user_id": user_id}, headers=admin
        ).status_code
        == 201
    )
    task_id = client.post(
        "/tasks",
        json={"project_id": project_id, "title": "Keep", "assigned_to_id": user_id},
        headers=admin,
    ).json()["id"]
    assert client.delete("/auth/me", headers=headers).status_code == 204
    assert client.get("/auth/me", headers=headers).status_code == 401
    assert client.get(f"/users/{user_id}", headers=admin).status_code == 404
    assert (
        client.get(f"/tasks/{task_id}", headers=admin).json()["assigned_to_id"] is None
    )


def test_other_admin_can_be_deleted(client, sign_in, admin):
    other_id = register(client, "backup")
    response = client.patch(f"/users/{other_id}", json={"role": "admin"}, headers=admin)
    assert response.status_code == 200

    other = sign_in("backup", PASSWORD)
    assert client.delete(f"/users/{other_id}", headers=admin).status_code == 204
    assert client.get("/auth/me", headers=other).status_code == 401
    assert client.delete("/auth/me", headers=admin).status_code == 403


def test_manager_transfer_keeps_data_and_allows_account_deletion(
    client, sign_in, admin
):
    first, second, unrelated, member = [
        register(client, name) for name in ("first", "second", "other", "member")
    ]
    for manager in (first, second, unrelated):
        assert (
            client.patch(
                f"/users/{manager}", json={"role": "manager"}, headers=admin
            ).status_code
            == 200
        )
    lead, successor, outsider, participant = [
        sign_in(name, PASSWORD) for name in ("first", "second", "other", "member")
    ]
    project = client.post(
        "/projects",
        json={"name": "Team", "description": "Keep", "manager_id": first},
        headers=lead,
    ).json()
    path = f"/projects/{project['id']}"
    members = f"{path}/members"
    assert (
        client.post(members, json={"user_id": member}, headers=lead).status_code == 201
    )
    task = client.post(
        "/tasks",
        json={
            "project_id": project["id"],
            "title": "Keep",
            "assigned_to_id": member,
            "deadline": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
        },
        headers=lead,
    ).json()
    task_path = f"/tasks/{task['id']}"
    task = client.get(task_path, headers=lead).json()
    for headers in (admin, lead):
        deletion = client.delete(
            f"/users/{first}" if headers == admin else "/auth/me", headers=headers
        )
        assert deletion.status_code == 409
        assert "Reassign" in deletion.json()["detail"]

    assert (
        client.patch(path, json={"manager_id": member}, headers=lead).status_code == 422
    )
    assert (
        client.patch(path, json={"manager_id": second}, headers=participant).status_code
        == 403
    )
    assert (
        client.patch(path, json={"manager_id": second}, headers=outsider).status_code
        == 404
    )
    result = client.patch(path, json={"manager_id": second}, headers=lead)
    assert result.status_code == 200
    assert result.json() == {**project, "manager_id": second}
    assert {row["user_id"] for row in client.get(members, headers=lead).json()} == {
        first,
        second,
        member,
    }
    assert client.get(task_path, headers=successor).json() == task
    assert client.patch(path, json={"name": "Denied"}, headers=lead).status_code == 403
    assert (
        client.patch(
            task_path, json={"priority": "high"}, headers=successor
        ).status_code
        == 200
    )
    assert client.get("/auth/me", headers=lead).json()["role"] == "manager"
    assert client.delete(f"/users/{first}", headers=admin).status_code == 204
    assert client.get("/auth/me", headers=lead).status_code == 401
    assert client.get(path, headers=successor).json()["manager_id"] == second
    assert client.get(task_path, headers=successor).json()["assigned_to_id"] == member


def test_main_administrator_and_admin_permissions(client, sign_in, admin):
    main = client.get("/auth/me", headers=admin).json()
    assert main["is_main_admin"] is True
    main_path = f"/users/{main['id']}"

    first = register(client, "operator")
    participant = register(client, "participant")
    first_path, participant_path = f"/users/{first}", f"/users/{participant}"
    operator = sign_in("operator", PASSWORD)
    assert client.get("/users", headers=operator).status_code == 403
    response = client.patch(first_path, json={"role": "admin"}, headers=admin)
    assert response.status_code == 200
    assert response.json()["is_main_admin"] is False
    assert client.get("/users", headers=operator).status_code == 200

    response = client.post(
        "/users", json={**account("backup"), "role": "admin"}, headers=admin
    )
    assert response.status_code == 201
    assert response.json()["is_main_admin"] is False
    backup_path = f"/users/{response.json()['id']}"

    for path in (main_path, backup_path):
        for changes in ({"role": "user"}, {"first_name": "Denied"}):
            assert client.patch(path, json=changes, headers=operator).status_code == 403
        assert client.delete(path, headers=operator).status_code == 403
    assert (
        client.patch(main_path, json={"role": "manager"}, headers=admin).status_code
        == 403
    )
    assert client.delete(main_path, headers=admin).status_code == 403
    assert client.delete("/auth/me", headers=admin).status_code == 403
    assert (
        client.patch(
            participant_path, json={"role": "admin"}, headers=operator
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/users", json={**account("denied"), "role": "admin"}, headers=operator
        ).status_code
        == 403
    )

    assert (
        client.patch(
            participant_path, json={"role": "manager"}, headers=operator
        ).status_code
        == 200
    )
    assert (
        client.patch(
            participant_path, json={"first_name": "Updated"}, headers=operator
        ).status_code
        == 200
    )
    project = client.post(
        "/projects",
        json={"name": "Admin project", "manager_id": first},
        headers=operator,
    )
    assert project.status_code == 201
    project_id = project.json()["id"]
    members = f"/projects/{project_id}/members"
    assert (
        client.post(
            members, json={"user_id": participant}, headers=operator
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/tasks",
            json={"project_id": project_id, "title": "Admin task"},
            headers=operator,
        ).status_code
        == 201
    )

    assert (
        client.patch(
            "/auth/me", json={"first_name": "Own profile"}, headers=operator
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/auth/change-password",
            json={
                "old_password": PASSWORD,
                "new_password": "updated-password-2026",
            },
            headers=operator,
        ).status_code
        == 204
    )

    assert (
        client.patch(first_path, json={"role": "user"}, headers=admin).status_code
        == 409
    )
    assert (
        client.patch(first_path, json={"role": "manager"}, headers=admin).status_code
        == 200
    )
    assert client.get("/auth/me", headers=operator).json()["role"] == "manager"
    assert client.get("/users", headers=operator).status_code == 403
    assert (
        client.patch(
            f"/projects/{project_id}", json={"name": "Managed"}, headers=operator
        ).status_code
        == 200
    )
    assert (
        client.patch(backup_path, json={"role": "user"}, headers=admin).status_code
        == 200
    )
    assert (
        client.patch(
            "/auth/me", json={"first_name": "Main profile"}, headers=admin
        ).status_code
        == 200
    )


def test_main_administrator_flag_is_read_only(client, admin):
    user_id = register(client, "example")
    assert (
        client.post(
            "/auth/register", json={**account("denied"), "is_main_admin": True}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/users", json={**account("denied"), "is_main_admin": True}, headers=admin
        ).status_code
        == 422
    )
    assert (
        client.patch(
            "/auth/me", json={"is_main_admin": False}, headers=admin
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/users/{user_id}", json={"is_main_admin": True}, headers=admin
        ).status_code
        == 422
    )


def test_task_deadline_rules(client, database, admin, monkeypatch):
    now = datetime(2030, 1, 1, 12, 0, 40, tzinfo=UTC)

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz)

    monkeypatch.setattr(task_api, "datetime", FixedClock)
    admin_id = client.get("/auth/me", headers=admin).json()["id"]
    project = client.post(
        "/projects", json={"name": "Deadlines", "manager_id": admin_id}, headers=admin
    ).json()
    task = {"title": "Deadline check", "project_id": project["id"]}
    error = {"detail": "Дедлайн должен быть минимум через 30 минут от текущего времени"}

    def create(**fields):
        return client.post("/tasks", json={**task, **fields}, headers=admin)

    empty = create()
    assert empty.status_code == 201 and empty.json()["deadline"] is None
    explicit_null = create(deadline=None)
    assert explicit_null.status_code == 201 and explicit_null.json()["deadline"] is None
    for minutes in (-60, 0, 15, 29):
        rejected = create(deadline=(now + timedelta(minutes=minutes)).isoformat())
        assert rejected.status_code == 422
        assert rejected.json() == error

    minimum = now + timedelta(minutes=30)
    just_early = create(deadline=(minimum - timedelta(seconds=1)).isoformat())
    assert just_early.status_code == 422
    deadline_with_offset = minimum.astimezone(timezone(timedelta(hours=3)))
    exact = create(deadline=deadline_with_offset.isoformat())
    assert exact.status_code == 201
    assert datetime.fromisoformat(exact.json()["deadline"]) == minimum
    tomorrow = create(deadline=(now + timedelta(days=1)).isoformat())
    assert tomorrow.status_code == 201

    empty_path = f"/tasks/{empty.json()['id']}"
    response = client.patch(empty_path, json={"priority": "high"}, headers=admin)
    assert response.status_code == 200 and response.json()["deadline"] is None

    exact_id = exact.json()["id"]
    exact_path = f"/tasks/{exact_id}"
    overdue = now - timedelta(days=1)
    with database.begin() as connection:
        connection.execute(
            update(Task).where(Task.id == exact_id).values(deadline=overdue)
        )

    response = client.patch(exact_path, json={"title": "Edited overdue"}, headers=admin)
    assert response.status_code == 200
    assert datetime.fromisoformat(response.json()["deadline"]) == overdue
    unchanged = overdue.astimezone(timezone(timedelta(hours=-4)))
    response = client.patch(
        exact_path, json={"deadline": unchanged.isoformat()}, headers=admin
    )
    assert response.status_code == 200
    assert datetime.fromisoformat(response.json()["deadline"]) == overdue

    early = now + timedelta(minutes=15)
    response = client.patch(
        exact_path, json={"deadline": early.isoformat()}, headers=admin
    )
    assert response.status_code == 422
    assert response.json() == error
    saved = client.get(exact_path, headers=admin).json()
    assert datetime.fromisoformat(saved["deadline"]) == overdue

    response = client.patch(
        exact_path, json={"deadline": minimum.isoformat()}, headers=admin
    )
    assert response.status_code == 200
    assert datetime.fromisoformat(response.json()["deadline"]) == minimum
    response = client.patch(exact_path, json={"deadline": None}, headers=admin)
    assert response.status_code == 200
    assert response.json()["deadline"] is None
