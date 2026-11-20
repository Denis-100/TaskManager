import os
from pathlib import Path
from secrets import token_urlsafe
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy.schema import CreateSchema, DropSchema

from backend.db.connection import create_db_engine
from backend.db.init_admin import initialize_admin
from backend.main import create_app

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def alembic_config():
    return Config(str(ROOT / "alembic.ini"))


@pytest.fixture
def empty_database():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a dedicated PostgreSQL test database.")

    control_engine = create_db_engine(url)
    schema = f"taskmanager_test_{uuid4().hex}"
    try:
        with control_engine.begin() as connection:
            connection.execute(CreateSchema(schema))

        test_url = control_engine.url.update_query_dict(
            {"options": f"-csearch_path={schema}"}
        )
        engine = create_db_engine(test_url)
        try:
            yield engine
        finally:
            engine.dispose()
            with control_engine.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
    finally:
        control_engine.dispose()


@pytest.fixture
def database(empty_database, alembic_config):
    with empty_database.connect() as connection:
        alembic_config.attributes["connection"] = connection
        command.upgrade(alembic_config, "head")
    return empty_database


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def jwt_secret(monkeypatch):
    secret = token_urlsafe(48)
    monkeypatch.setenv("JWT_SECRET", secret)
    monkeypatch.setenv("JWT_ACCESS_TOKEN_MINUTES", "30")
    return secret


@pytest.fixture
async def anonymous_client(database, jwt_secret):
    app = create_app(database.url)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        yield client


@pytest.fixture
def login_headers():
    async def login(client, login, password):
        response = await client.post(
            "/auth/login", json={"login": login, "password": password}
        )
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    return login


@pytest.fixture
async def client(anonymous_client, database, login_headers):
    password = token_urlsafe(24)
    assert initialize_admin(database, password)
    anonymous_client.headers.update(
        await login_headers(anonymous_client, "admin", password)
    )
    return anonymous_client
