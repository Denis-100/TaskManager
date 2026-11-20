import os

from sqlalchemy import create_engine
from sqlalchemy.engine import URL, Engine, make_url


def create_db_engine(database_url: str | URL | None = None) -> Engine:
    if database_url is None:
        database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise ValueError("Set DATABASE_URL to a PostgreSQL connection URL.")

    url = make_url(database_url)
    if url.drivername == "postgresql":
        url = url.set(drivername="postgresql+psycopg")
    if url.drivername != "postgresql+psycopg":
        raise ValueError("Use a postgresql or postgresql+psycopg URL.")

    return create_engine(url, pool_pre_ping=True, hide_parameters=True)
