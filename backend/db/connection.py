from sqlalchemy import func, inspect, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from backend.db.models import Base, User
from backend.db.passwords import hash_password


def initialize_database(engine: Engine) -> None:
    if inspect(engine).has_table("alembic_version"):
        raise RuntimeError(
            "Обновите старую схему через pgAdmin. "
            "Порядок действий для upgrade_database.sql описан в README."
        )

    Base.metadata.create_all(engine)

    with Session(engine) as session:
        admin_id = session.scalar(select(User.id).where(User.role == "admin").limit(1))
        if admin_id is not None:
            return

        if engine.url.host not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError(
                "Первого администратора можно создать только в локальной БД."
            )
        if session.scalar(select(User.id).where(func.lower(User.login) == "admin")):
            raise ValueError(
                "Логин admin уже занят пользователем без роли администратора."
            )

        admin = User(
            login="admin",
            first_name="System",
            last_name="Administrator",
            password_hash=hash_password("admin"),
            role="admin",
        )
        session.add(admin)
        session.commit()
