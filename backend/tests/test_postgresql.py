import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, inspect, select

from backend import config
from backend.db.models import Base, Project, ProjectMember, Task, User
from backend.db.passwords import hash_password
from backend.main import create_app


def test_config_generates_and_keeps_secret(tmp_path, monkeypatch):
    example = config.ROOT / "config.example.json"
    (tmp_path / example.name).write_bytes(example.read_bytes())
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "config.local.json")

    settings = config.load_config()
    secret = settings["jwt_secret"]
    assert len(secret) >= 32
    assert config.load_config()["jwt_secret"] == secret

    settings["password"] = "mock:password@!%"
    config.CONFIG_FILE.write_text(json.dumps(settings), encoding="utf-8")
    assert config.database_url(config.load_config()).password == settings["password"]
    assert (
        config.database_url(settings, test=True).database == settings["test_database"]
    )
    with pytest.raises(ValueError, match="отдельную базу"):
        config.database_url(
            {**settings, "test_database": settings["database"]}, test=True
        )


def test_startup_creates_tables_and_initial_admin(database, jwt_secret):
    assert inspect(database).get_table_names() == []

    with TestClient(create_app(database.url, jwt_secret)) as client:
        response = client.post(
            "/auth/login", json={"login": "admin", "password": "admin"}
        )
        assert response.status_code == 200
        assert set(inspect(database).get_table_names()) == {
            "users",
            "projects",
            "project_members",
            "tasks",
        }

    with TestClient(create_app(database.url, jwt_secret)):
        with database.connect() as connection:
            rows = connection.execute(
                select(User.login, User.role, User.is_main_admin)
            ).all()
            assert rows == [("admin", "admin", True)]


def test_startup_preserves_existing_database_and_admin_password(database, jwt_secret):
    Base.metadata.create_all(database)
    password = "Existing-password-2026"
    with database.begin() as connection:
        user_id = connection.scalar(
            insert(User)
            .values(
                login="admin",
                first_name="Existing",
                last_name="Admin",
                role="admin",
                is_main_admin=True,
                password_hash=hash_password(password),
            )
            .returning(User.id)
        )
        project_id = connection.scalar(
            insert(Project)
            .values(name="Existing project", manager_id=user_id)
            .returning(Project.id)
        )
        connection.execute(
            insert(ProjectMember).values(project_id=project_id, user_id=user_id)
        )
        task_id = connection.scalar(
            insert(Task)
            .values(title="Existing task", project_id=project_id)
            .returning(Task.id)
        )

    for _ in range(2):
        with TestClient(create_app(database.url, jwt_secret)) as client:
            response = client.post(
                "/auth/login", json={"login": "admin", "password": password}
            )
            assert response.status_code == 200
            assert (
                client.post(
                    "/auth/login", json={"login": "admin", "password": "admin"}
                ).status_code
                == 401
            )
            headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
            assert (
                client.get(f"/tasks/{task_id}", headers=headers).json()["title"]
                == "Existing task"
            )

    with database.connect() as connection:
        assert (
            connection.scalar(
                select(ProjectMember.user_id).where(
                    ProjectMember.project_id == project_id
                )
            )
            == user_id
        )


@pytest.mark.parametrize("value", [-1, 1.5, "1", True, None])
def test_config_rejects_invalid_minimum_deadline(value, tmp_path, monkeypatch):
    path = tmp_path / "config.local.json"
    path.write_text(json.dumps({"min_deadline_minutes": value}), encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_FILE", path)
    with pytest.raises(ValueError, match="min_deadline_minutes.*целым числом"):
        config.load_config()
