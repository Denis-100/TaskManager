from datetime import datetime

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.orm import Session

from backend.api.authentication import get_current_user
from backend.db.models import User
from backend.db.passwords import verify_password
from backend.main import create_app

pytestmark = pytest.mark.anyio

PASSWORD = "api-test-passphrase"
USER_FIELDS = {
    "login": "student",
    "first_name": "Test",
    "last_name": "Student",
    "email": "student@example.test",
    "password": PASSWORD,
}


@pytest.fixture
async def client_without_database(jwt_secret):
    # Isolate request validation and OpenAPI from database-backed authentication.
    app = create_app("postgresql://localhost/unused")
    app.dependency_overrides[get_current_user] = lambda: User(id=1, role="admin")
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        yield client


async def create_user(client, login, *, role="user"):
    payload = {**USER_FIELDS, "login": login, "email": None}
    response = await client.post("/users", json=payload)
    assert response.status_code == 201
    user = response.json()
    if role != "user":
        response = await client.patch(f"/users/{user['id']}", json={"role": role})
        assert response.status_code == 200
    return user["id"]


async def create_project(client, manager_id, *, name="Backend project"):
    response = await client.post(
        "/projects", json={"name": name, "manager_id": manager_id}
    )
    assert response.status_code == 201
    return response.json()["id"]


async def test_swagger_and_openapi(client_without_database):
    response = await client_without_database.get("/docs")
    assert response.status_code == 200
    assert "Swagger UI" in response.text

    response = await client_without_database.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert set(schema["paths"]["/tasks/{task_id}"]) == {"get", "patch", "delete"}
    assert set(schema["paths"]["/projects/{project_id}/members"]) == {"get", "post"}
    bearer = schema["components"]["securitySchemes"]["HTTPBearer"]
    assert (bearer["scheme"], bearer["bearerFormat"]) == ("bearer", "JWT")
    assert schema["paths"]["/auth/me"]["get"]["security"] == [{"HTTPBearer": []}]
    assert not schema["paths"]["/auth/login"]["post"].get("security")
    assert "password" not in schema["components"]["schemas"]["UserRead"]["properties"]
    assert schema["components"]["schemas"]["UserCreate"]["properties"]["password"][
        "writeOnly"
    ]


async def test_user_crud_and_password_not_exposed(client, database):
    initial_users = (await client.get("/users")).json()
    assert [user["login"] for user in initial_users] == ["admin"]
    response = await client.post("/users", json=USER_FIELDS)
    assert response.status_code == 201
    user_id = response.json()["id"]
    expected = {
        "id": user_id,
        "login": "student",
        "first_name": "Test",
        "last_name": "Student",
        "email": "student@example.test",
        "role": "user",
    }
    assert response.json() == expected

    with Session(database) as session:
        stored_hash = session.get(User, user_id).password_hash
        assert stored_hash.startswith("$argon2id$")
        assert verify_password(PASSWORD, stored_hash)

    url = f"/users/{user_id}"
    assert (await client.get(url)).json() == expected
    assert (await client.get("/users")).json() == [*initial_users, expected]

    updated = {**expected, "first_name": "New name", "email": None, "role": "manager"}
    response = await client.patch(
        url, json={"first_name": "New name", "email": None, "role": "manager"}
    )
    assert response.status_code == 200
    assert response.json() == updated
    assert (await client.get(url)).json() == updated

    response = await client.delete(url)
    assert response.status_code == 204
    assert response.content == b""
    assert (await client.get(url)).status_code == 404


async def test_user_conflicts_and_rollback(client):
    response = await client.post("/users", json=USER_FIELDS)
    assert response.status_code == 201
    user_id = response.json()["id"]
    duplicate_login = {**USER_FIELDS, "login": "STUDENT", "email": None}
    response = await client.post("/users", json=duplicate_login)
    assert response.status_code == 409
    assert response.json() == {"detail": "This login is already in use."}

    other_id = await create_user(client, "other")
    response = await client.patch(
        f"/users/{other_id}",
        json={"email": "STUDENT@EXAMPLE.TEST", "first_name": "Uncommitted"},
    )
    assert response.status_code == 409
    assert response.json() == {"detail": "This email is already in use."}
    other = (await client.get(f"/users/{other_id}")).json()
    assert (other["email"], other["first_name"]) == (None, "Test")

    response = await client.patch(f"/users/{user_id}", json={"login": "updated"})
    assert response.status_code == 200
    assert response.json()["login"] == "updated"


async def test_project_crud_and_manager_membership(client):
    first = await create_user(client, "first_manager", role="manager")
    second = await create_user(client, "next_manager", role="manager")
    response = await client.post(
        "/projects",
        json={"name": "First project", "manager_id": first, "description": "Details"},
    )
    assert response.status_code == 201
    project = response.json()
    url = f"/projects/{project['id']}"
    assert {key: project[key] for key in ("name", "manager_id", "description")} == {
        "name": "First project",
        "manager_id": first,
        "description": "Details",
    }
    assert datetime.fromisoformat(project["created_at"]).utcoffset() is not None
    assert (await client.get(url)).json() == project
    assert (await client.get("/projects")).json() == [project]
    assert [
        member["user_id"] for member in (await client.get(f"{url}/members")).json()
    ] == [first]
    assert (await client.delete(f"/users/{first}")).status_code == 409
    assert (await client.delete(f"{url}/members/{first}")).status_code == 409

    response = await client.patch(url, json={"manager_id": second, "description": None})
    assert response.status_code == 200
    assert response.json() == {**project, "manager_id": second, "description": None}
    assert [
        member["user_id"] for member in (await client.get(f"{url}/members")).json()
    ] == [
        first,
        second,
    ]
    assert (await client.delete(f"{url}/members/{first}")).status_code == 204

    response = await client.post(
        "/tasks", json={"title": "Cascaded", "project_id": project["id"]}
    )
    assert response.status_code == 201
    response = await client.delete(url)
    assert response.status_code == 204
    assert response.content == b""
    assert (await client.get(url)).status_code == 404
    assert (await client.get("/tasks")).json() == []
    assert (await client.get(f"/users/{second}")).status_code == 200


async def test_members_tasks_and_project_filter(client):
    manager = await create_user(client, "manager", role="manager")
    assignee = await create_user(client, "assignee")
    project = await create_project(client, manager)
    other_project = await create_project(client, manager, name="Other project")
    members_url = f"/projects/{project}/members"

    response = await client.post(members_url, json={"user_id": assignee})
    assert response.status_code == 201
    membership = response.json()
    assert membership == {
        "project_id": project,
        "user_id": assignee,
        "joined_at": membership["joined_at"],
    }
    assert datetime.fromisoformat(membership["joined_at"]).utcoffset() is not None
    assert (
        await client.post(members_url, json={"user_id": assignee})
    ).status_code == 409
    assert membership in (await client.get(members_url)).json()

    payload = {
        "project_id": project,
        "title": "Assign and verify",
        "assigned_to_id": assignee,
    }
    response = await client.post("/tasks", json=payload)
    assert response.status_code == 201
    task = response.json()
    url = f"/tasks/{task['id']}"
    assert task == {
        **payload,
        "id": task["id"],
        "created_at": task["created_at"],
        "status": "todo",
        "priority": "medium",
        "deadline": None,
        "description": None,
    }

    assert (
        await client.post("/tasks", json={**payload, "project_id": other_project})
    ).status_code == 422
    response = await client.patch(
        url, json={"project_id": other_project, "title": "Discarded"}
    )
    assert response.status_code == 422
    assert response.json() == {
        "detail": "The assignee must be a member of the project."
    }
    assert (await client.get(url)).json() == task
    assert (await client.get("/tasks")).json() == [task]
    assert (await client.get("/tasks", params={"project_id": project})).json() == [task]
    assert (
        await client.get("/tasks", params={"project_id": other_project})
    ).json() == []

    changes = {
        "status": "in_progress",
        "priority": "high",
        "description": "New details",
        "deadline": "2027-08-10T12:30:00Z",
    }
    response = await client.patch(url, json=changes)
    assert response.status_code == 200
    assert response.json() == {**task, **changes}

    response = await client.patch(url, json={"assigned_to_id": None, "deadline": None})
    assert response.status_code == 200
    assert response.json()["assigned_to_id"] is None
    assert response.json()["deadline"] is None
    assert (await client.patch(url, json={"assigned_to_id": assignee})).json()[
        "assigned_to_id"
    ] == assignee

    response = await client.delete(f"{members_url}/{assignee}")
    assert response.status_code == 204
    assert response.content == b""
    assert (await client.get(url)).json()["assigned_to_id"] is None
    assert (await client.delete(f"{members_url}/{assignee}")).status_code == 404

    response = await client.delete(url)
    assert response.status_code == 204
    assert response.content == b""
    assert (await client.get(url)).status_code == 404


async def test_missing_resources_and_references(client):
    manager = await create_user(client, "manager", role="manager")
    project = await create_project(client, manager)
    for path in ("/users/999", "/projects/999", "/tasks/999"):
        assert (await client.get(path)).status_code == 404
        assert (await client.patch(path, json={})).status_code == 404
        assert (await client.delete(path)).status_code == 404

    assert (
        await client.post("/projects", json={"name": "Missing", "manager_id": 999})
    ).status_code == 404
    assert (
        await client.patch(f"/projects/{project}", json={"manager_id": 999})
    ).status_code == 404
    assert (await client.get("/projects/999/members")).status_code == 404
    assert (
        await client.post("/projects/999/members", json={"user_id": manager})
    ).status_code == 404
    assert (
        await client.post(f"/projects/{project}/members", json={"user_id": 999})
    ).status_code == 404
    assert (await client.delete(f"/projects/{project}/members/999")).status_code == 404
    assert (await client.get("/tasks", params={"project_id": 999})).status_code == 404
    assert (
        await client.post("/tasks", json={"title": "Missing", "project_id": 999})
    ).status_code == 404
    response = await client.post(
        "/tasks",
        json={"title": "Missing", "project_id": project, "assigned_to_id": 999},
    )
    assert response.status_code == 404


@pytest.mark.parametrize(
    ("method", "url", "body"),
    [
        ("POST", "/users", {**USER_FIELDS, "login": "  "}),
        ("POST", "/users", {**USER_FIELDS, "password": [PASSWORD]}),
        ("POST", "/users", {**USER_FIELDS, "password": ""}),
        ("PATCH", "/users/1", {"password": PASSWORD}),
        ("PATCH", "/users/1", {"role": "owner"}),
        ("POST", "/projects", {"name": "Project", "manager_id": True}),
        ("PATCH", "/projects/1", {"manager_id": None}),
        ("PATCH", "/tasks/1", {"title": "Bad\x00title"}),
        ("PATCH", "/tasks/1", {"status": None}),
        ("PATCH", "/tasks/1", {"priority": "urgent"}),
        ("PATCH", "/tasks/1", {"deadline": "2027-08-10T12:30:00"}),
        ("GET", "/tasks?project_id=0", None),
        ("GET", "/tasks/9223372036854775808", None),
    ],
)
async def test_validation_returns_422_without_echoing_password(
    client_without_database, method, url, body
):
    response = await client_without_database.request(method, url, json=body)
    assert response.status_code == 422
    assert response.json()["detail"][0]["type"]
    assert PASSWORD not in response.text


async def test_invalid_password_unicode_returns_422(client_without_database):
    body = b'{"login":"student","first_name":"A","last_name":"B","password":"\\ud800"}'
    response = await client_without_database.post(
        "/users",
        content=body,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "password"]
