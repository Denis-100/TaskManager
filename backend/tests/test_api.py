from datetime import UTC, datetime, timedelta

import jwt
from sqlalchemy import select

from backend.db.models import User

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
    assert client.patch(path, json={"role": "admin"}, headers=admin).status_code == 422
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

    task_data = {"project_id": project_id, "title": "First task"}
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
    assert (
        client.patch(task_path, json={"priority": "high"}, headers=lead).json()[
            "priority"
        ]
        == "high"
    )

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
    assert (
        client.patch(
            path, json={"manager_id": second}, headers=first_headers
        ).status_code
        == 403
    )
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
