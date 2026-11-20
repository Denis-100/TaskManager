from alembic import command
from alembic.config import Config
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Engine

from backend.config import ROOT
from backend.db.models import User
from backend.db.passwords import hash_password


def initialize_database(engine: Engine) -> None:
    config = Config(str(ROOT / "alembic.ini"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")

        if connection.scalar(select(User.id).where(User.role == "admin").limit(1)):
            return
        if engine.url.host not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError(
                "Первого администратора можно создать только в локальной БД."
            )

        statement = insert(User).values(
            login="admin",
            first_name="System",
            last_name="Administrator",
            password_hash=hash_password("admin"),
            role="admin",
        )
        created = connection.scalar(
            statement.on_conflict_do_nothing(
                index_elements=[func.lower(User.login)]
            ).returning(User.id)
        )
        if created is None:
            role = connection.scalar(
                select(User.role).where(func.lower(User.login) == "admin")
            )
            if role != "admin":
                raise ValueError(
                    "Логин admin уже занят пользователем без роли администратора."
                )
