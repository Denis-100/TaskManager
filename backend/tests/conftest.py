from secrets import token_urlsafe
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.schema import CreateSchema, DropSchema

from backend.config import database_url, load_config
from backend.main import create_app


@pytest.fixture(scope="session")
def test_engine():
    engine = create_engine(database_url(load_config(), test=True))
    yield engine
    engine.dispose()


@pytest.fixture
def database(test_engine):
    schema = f"taskmanager_test_{uuid4().hex}"
    with test_engine.begin() as connection:
        connection.execute(CreateSchema(schema))

    url = test_engine.url.update_query_dict({"options": f"-csearch_path={schema}"})
    engine = create_engine(url)
    try:
        yield engine
    finally:
        engine.dispose()
        with test_engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))


@pytest.fixture
def jwt_secret():
    return token_urlsafe(32)


@pytest.fixture
def client(database, jwt_secret):
    with TestClient(create_app(database.url, jwt_secret)) as client:
        yield client


@pytest.fixture
def sign_in(client):
    def login(login, password):
        response = client.post(
            "/auth/login", json={"login": login, "password": password}
        )
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    return login


@pytest.fixture
def admin(sign_in):
    return sign_in("admin", "admin")
