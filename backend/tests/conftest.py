import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.schema import CreateSchema, DropSchema

from backend.db.connection import create_db_engine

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
