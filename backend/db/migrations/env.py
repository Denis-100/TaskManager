from alembic import context
from sqlalchemy import create_engine

from backend.config import database_url, load_config
from backend.db.models import Base

config = context.config
target_metadata = Base.metadata


def run_migrations(connection):
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(dialect_name="postgresql", target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()
else:
    connection = config.attributes.get("connection")
    if connection is not None:
        run_migrations(connection)
    else:
        engine = create_engine(database_url(load_config()), hide_parameters=True)
        try:
            with engine.connect() as connection:
                run_migrations(connection)
        finally:
            engine.dispose()
