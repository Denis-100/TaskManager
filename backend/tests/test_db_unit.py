from secrets import token_urlsafe

import pytest
from sqlalchemy.orm import configure_mappers

from backend.db.connection import create_db_engine
from backend.db.models import Base, User
from backend.db.passwords import hash_password, verify_password


def test_postgresql_configuration(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/taskmanager")
    engine = create_db_engine()
    try:
        assert engine.url.drivername == "postgresql+psycopg"
        assert engine.url.database == "taskmanager"
        assert engine.hide_parameters
    finally:
        engine.dispose()


def test_missing_or_other_database_url(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValueError, match="DATABASE_URL"):
        create_db_engine()
    with pytest.raises(ValueError, match="postgresql"):
        create_db_engine("sqlite:///")


def test_model_imports_and_registration_role():
    configure_mappers()
    assert set(Base.metadata.tables) == {
        "users",
        "projects",
        "project_members",
        "tasks",
    }
    user_fields = {
        "login": "student",
        "first_name": "First",
        "last_name": "Last",
        "password_hash": hash_password(token_urlsafe(24)),
    }
    assert User.for_registration(**user_fields).role == "user"
    with pytest.raises(TypeError, match="role"):
        User.for_registration(**user_fields, role="admin")


def test_password_hash_and_verification():
    password = token_urlsafe(24)
    password_hash = hash_password(password)

    assert password_hash.startswith("$argon2id$")
    assert hash_password(password) != password_hash
    assert verify_password(password, password_hash)
    assert not verify_password(token_urlsafe(24), password_hash)
    assert not verify_password(password, "invalid hash")
