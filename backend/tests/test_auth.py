from asyncio import gather
from secrets import token_urlsafe
from time import time

import jwt
import pytest

from backend.db.init_admin import initialize_admin

pytestmark = pytest.mark.anyio
PASSWORD = "practice4-test-password"
NEW_PASSWORD = "practice4-new-password"
PROFILE = {"first_name": "Test", "last_name": "User", "password": PASSWORD}


async def register(client, login, **fields):
    response = await client.post(
        "/auth/register", json={**PROFILE, "login": login, **fields}
    )
    assert response.status_code == 201, response.text
    return response.json()


async def login(client, login_name, password=PASSWORD):
    return await client.post(
        "/auth/login", json={"login": login_name, "password": password}
    )


async def test_registration_login_and_profile(anonymous_client, login_headers):
    c = anonymous_client
    user = await register(c, "Student", email="student@example.test")
    assert user["role"] == "user"
    assert set(user) == {"id", "login", "email", "first_name", "last_name", "role"}
    for payload in (
        {**PROFILE, "login": "student"},
        {**PROFILE, "login": "other", "email": "STUDENT@EXAMPLE.TEST"},
    ):
        assert (await c.post("/auth/register", json=payload)).status_code == 409
    forbidden = await c.post(
        "/auth/register", json={**PROFILE, "login": "fake", "role": "admin"}
    )
    assert forbidden.status_code == 422
    assert PASSWORD not in forbidden.text
    assert (await register(c, "optional"))["email"] is None

    result = await login(c, "STUDENT")
    assert result.status_code == 200
    assert result.headers["cache-control"] == "no-store"
    assert set(result.json()) == {"access_token", "token_type"}
    assert result.json()["token_type"] == "bearer"
    headers = await login_headers(c, "student", PASSWORD)
    assert (await c.get("/auth/me", headers=headers)).json() == user

    wrong = await login(c, "Student", "wrong")
    unknown = await login(c, "missing", "wrong")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "Invalid login or password."}
    assert wrong.headers["www-authenticate"] == "Bearer"


async def test_token_signature_expiry_and_required_claims(anonymous_client, jwt_secret):
    c = anonymous_client
    user = await register(c, "claims")
    valid = (await login(c, "claims")).json()["access_token"]
    claims = jwt.decode(
        valid, jwt_secret, algorithms=["HS256"], audience="taskmanager-api"
    )
    assert claims["sub"] == str(user["id"])
    assert claims["exp"] - claims["iat"] == 1800
    assert set(claims) == {"sub", "iss", "aud", "iat", "exp", "pwd"}
    assert "argon2" not in claims["pwd"]

    now = int(time())
    invalid_tokens = [
        "not-a-jwt",
        jwt.encode(claims, token_urlsafe(32), algorithm="HS256"),
        jwt.encode(claims, jwt_secret, algorithm="HS384"),
        jwt.encode(
            {**claims, "iat": now - 60, "exp": now - 1}, jwt_secret, algorithm="HS256"
        ),
        jwt.encode(
            {key: value for key, value in claims.items() if key != "exp"},
            jwt_secret,
            algorithm="HS256",
        ),
        jwt.encode(
            {**claims, "sub": "9999999999999999999"}, jwt_secret, algorithm="HS256"
        ),
        jwt.encode({**claims, "aud": "another-api"}, jwt_secret, algorithm="HS256"),
        jwt.encode({**claims, "iat": now + 30}, jwt_secret, algorithm="HS256"),
    ]
    for token in invalid_tokens:
        result = await c.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert result.status_code == 401
        assert result.headers["www-authenticate"] == "Bearer"
    for path in ("/auth/me", "/users", "/projects", "/tasks"):
        assert (await c.get(path)).status_code == 401
    assert (
        await c.get("/auth/me", headers={"Authorization": f"Bearer {valid}"})
    ).status_code == 200


async def test_password_change_revokes_issued_tokens(anonymous_client, login_headers):
    c = anonymous_client
    await register(c, "password")
    headers = await login_headers(c, "password", PASSWORD)

    async def change(old, new):
        return await c.post(
            "/auth/change-password",
            json={"old_password": old, "new_password": new},
            headers=headers,
        )

    assert (await change("incorrect", NEW_PASSWORD)).status_code == 403
    assert (await change(PASSWORD, PASSWORD)).status_code == 422
    short = await change(PASSWORD, "short")
    assert short.status_code == 422
    assert PASSWORD not in short.text
    response = await change(PASSWORD, NEW_PASSWORD)
    assert response.status_code == 204
    assert not response.content
    assert (await c.get("/auth/me", headers=headers)).status_code == 401
    assert (await login(c, "password")).status_code == 401
    fresh = await login_headers(c, "password", NEW_PASSWORD)
    assert (await c.get("/auth/me", headers=fresh)).status_code == 200


async def test_project_task_and_live_role_permissions(client, login_headers):
    c = client
    manager, member, outsider = [
        (await register(c, name))["id"] for name in ("lead", "member", "outsider")
    ]
    lead_headers = await login_headers(c, "lead", PASSWORD)
    member_headers = await login_headers(c, "member", PASSWORD)
    outsider_headers = await login_headers(c, "outsider", PASSWORD)

    project_payload = {"name": "Own", "manager_id": manager}
    assert (
        await c.post("/projects", json=project_payload, headers=lead_headers)
    ).status_code == 403
    assert (
        await c.patch(f"/users/{manager}", json={"role": "admin"}, headers=lead_headers)
    ).status_code == 403
    assert (
        await c.patch(f"/users/{manager}", json={"role": "manager"})
    ).status_code == 200
    assert (await c.get("/auth/me", headers=lead_headers)).json()["role"] == "manager"
    assert (await c.get("/users", headers=lead_headers)).status_code == 403

    owned = await c.post("/projects", json=project_payload, headers=lead_headers)
    assert owned.status_code == 201
    own = owned.json()["id"]
    admin_id = (await c.get("/auth/me")).json()["id"]
    other = (
        await c.post("/projects", json={"name": "Other", "manager_id": admin_id})
    ).json()["id"]
    own_path, other_path = f"/projects/{own}", f"/projects/{other}"
    assert (
        await c.post(
            "/projects",
            json={"name": "Wrong", "manager_id": admin_id},
            headers=lead_headers,
        )
    ).status_code == 403
    assert (
        await c.patch(own_path, json={"name": "Edited"}, headers=lead_headers)
    ).status_code == 200
    assert (
        await c.patch(own_path, json={"manager_id": admin_id}, headers=lead_headers)
    ).status_code == 403
    assert (await c.get(own_path, headers=outsider_headers)).status_code == 404
    assert (
        await c.post(
            f"{own_path}/members", json={"user_id": member}, headers=lead_headers
        )
    ).status_code == 201
    assert (await c.get(f"{own_path}/members", headers=lead_headers)).status_code == 200
    assert (
        await c.post(f"{other_path}/members", json={"user_id": manager})
    ).status_code == 201
    assert (
        await c.patch(other_path, json={"name": "Denied"}, headers=lead_headers)
    ).status_code == 403
    assert (await c.delete(other_path, headers=lead_headers)).status_code == 403
    assert (
        await c.get(f"{own_path}/members", headers=member_headers)
    ).status_code == 403
    assert {
        p["id"] for p in (await c.get("/projects", headers=member_headers)).json()
    } == {own}

    task_data = {"title": "Test", "project_id": own, "assigned_to_id": member}
    assert (
        await c.post(
            "/tasks",
            json={**task_data, "assigned_to_id": outsider},
            headers=lead_headers,
        )
    ).status_code == 422
    task = await c.post("/tasks", json=task_data, headers=lead_headers)
    assert task.status_code == 201
    assigned = f"/tasks/{task.json()['id']}"
    unassigned = await c.post(
        "/tasks", json={"title": "Unassigned", "project_id": own}, headers=lead_headers
    )
    foreign = await c.post("/tasks", json={"title": "Foreign", "project_id": other})
    assert foreign.status_code == unassigned.status_code == 201
    assert (
        await c.get(f"/tasks/{foreign.json()['id']}", headers=member_headers)
    ).status_code == 404
    assert (
        await c.get("/tasks", params={"project_id": other}, headers=member_headers)
    ).status_code == 404
    assert len((await c.get("/tasks", headers=member_headers)).json()) == 2
    assert (
        await c.patch(assigned, json={"status": "done"}, headers=member_headers)
    ).status_code == 200
    assert (
        await c.patch(
            assigned,
            json={"status": "todo", "priority": "high"},
            headers=member_headers,
        )
    ).status_code == 403
    assert (
        await c.patch(
            f"/tasks/{unassigned.json()['id']}",
            json={"status": "done"},
            headers=member_headers,
        )
    ).status_code == 403
    assert (
        await c.patch(
            assigned,
            json={"project_id": other, "assigned_to_id": None},
            headers=lead_headers,
        )
    ).status_code == 403
    assert (await c.delete(assigned, headers=member_headers)).status_code == 403
    assert (await c.delete(assigned, headers=lead_headers)).status_code == 204
    assert (
        await c.delete(f"{own_path}/members/{member}", headers=lead_headers)
    ).status_code == 204
    assert (await c.get(own_path, headers=member_headers)).status_code == 404
    assert (
        await c.patch(f"/users/{manager}", json={"role": "user"})
    ).status_code == 409
    assert (await c.delete(own_path, headers=lead_headers)).status_code == 204
    assert (
        await c.patch(f"/users/{manager}", json={"role": "user"})
    ).status_code == 200
    assert (await c.get("/auth/me", headers=lead_headers)).json()["role"] == "user"
    assert (
        await c.post("/projects", json=project_payload, headers=lead_headers)
    ).status_code == 403


async def test_last_administrator_and_concurrent_deletions(
    anonymous_client, database, login_headers
):
    c = anonymous_client
    assert initialize_admin(database, PASSWORD)
    first = await login_headers(c, "admin", PASSWORD)
    first_id = (await c.get("/auth/me", headers=first)).json()["id"]
    assert (await c.delete(f"/users/{first_id}", headers=first)).status_code == 409
    assert (
        await c.patch(f"/users/{first_id}", json={"role": "user"}, headers=first)
    ).status_code == 403

    other = (await register(c, "backup"))["id"]
    assert (
        await c.patch(f"/users/{other}", json={"role": "admin"}, headers=first)
    ).status_code == 200
    second = await login_headers(c, "backup", PASSWORD)
    responses = await gather(
        c.delete(f"/users/{first_id}", headers=first),
        c.delete(f"/users/{other}", headers=second),
    )
    assert sorted(response.status_code for response in responses) == [204, 409]
    remaining = first if responses[0].status_code == 409 else second
    deleted = second if responses[0].status_code == 409 else first
    assert (await c.get("/auth/me", headers=deleted)).status_code == 401
    assert (await c.get("/auth/me", headers=remaining)).json()["role"] == "admin"
