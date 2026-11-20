from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from sqlalchemy.engine import URL
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from backend.api import auth, errors, projects, tasks, users
from backend.api.tokens import load_token_settings
from backend.db.connection import create_db_engine


def create_app(database_url: str | URL | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.token_settings = load_token_settings()
        engine = create_db_engine(database_url)
        app.state.session_factory = sessionmaker(engine, expire_on_commit=False)
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="TaskManager API", lifespan=lifespan)
    app.add_exception_handler(RequestValidationError, errors.request_validation_error)
    app.add_exception_handler(SQLAlchemyError, errors.database_error)
    app.include_router(auth.router)
    app.include_router(users.router)
    app.include_router(projects.router)
    app.include_router(tasks.router)
    return app


app = create_app()
