import os
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from backend.db.models import Base, User
from backend.db.passwords import DEFAULT_ADMIN_PASSWORD, hash_password


def initialize_database(engine: Engine) -> None:
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        main_admin = select(User.id).where(User.is_main_admin)
        if session.scalar(main_admin) is not None:
            return

        is_local = engine.url.host in ("127.0.0.1", "localhost", "::1")

        is_docker = (
                engine.url.host == "db"
                and os.getenv("TASKMANAGER_DOCKER") == "1"
        )

        if not (is_local or is_docker):
            raise ValueError(
                "Главного администратора можно создать только в локальной БД."
            )

        statement = (
            insert(User)
            .values(
                login="admin",
                first_name="System",
                last_name="Administrator",
                password_hash=hash_password(DEFAULT_ADMIN_PASSWORD),
                role="admin",
                is_main_admin=True,
            )
            .on_conflict_do_nothing()
        )
        session.execute(statement)
        if session.scalar(main_admin) is None:
            raise ValueError("Логин admin уже занят другим аккаунтом.")
        session.commit()
