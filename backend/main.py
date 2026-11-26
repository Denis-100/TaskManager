from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import sessionmaker

from backend.api import auth, projects, tasks, users
from backend.api.dependencies import integrity_error, validation_error
from backend.config import DEFAULT_MIN_DEADLINE_MINUTES, ROOT, database_url, load_config
from backend.db.connection import initialize_database

FRONTEND_DIR = ROOT / "frontend"


def create_app(url: URL | None = None, jwt_secret: str | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        database = url
        secret = jwt_secret
        minimum = DEFAULT_MIN_DEADLINE_MINUTES
        if database is None or secret is None:
            config = load_config()
            minimum = config["min_deadline_minutes"]
            if database is None:
                database = database_url(config)
            if secret is None:
                secret = config["jwt_secret"]

        engine = create_engine(database, hide_parameters=True)
        app.state.jwt_secret = secret
        app.state.min_deadline_minutes = minimum
        try:
            initialize_database(engine)
            app.state.session_factory = sessionmaker(engine, expire_on_commit=False)
            yield
        except OperationalError:
            raise RuntimeError(
                "Не удалось подключиться к PostgreSQL. Проверьте запуск сервера "
                "и настройки в config.local.json."
            ) from None
        finally:
            engine.dispose()

    app = FastAPI(title="TaskManager API", lifespan=lifespan)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(IntegrityError, integrity_error)

    app.include_router(auth.router)
    app.include_router(users.router)
    app.include_router(projects.router)
    app.include_router(tasks.router)
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="frontend")

    @app.get("/settings")
    def public_settings() -> JSONResponse:
        return JSONResponse(
            {"min_deadline_minutes": app.state.min_deadline_minutes},
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/", include_in_schema=False)
    def frontend() -> FileResponse:
        return FileResponse(
            FRONTEND_DIR / "index.html",
            headers={"Cache-Control": "no-cache"},
        )

    return app


app = create_app()
