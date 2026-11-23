from datetime import UTC, datetime, timedelta

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from backend.config import database_url, load_config
from backend.db.connection import initialize_database
from backend.db.models import Project, ProjectMember, Task, User
from backend.db.passwords import hash_password

PASSWORD = "111111111111"
ACCOUNTS = (
    ("demo_anna", "Анна", "Соколова", "manager"),
    ("demo_max", "Максим", "Орлов", "manager"),
    ("demo_ivan", "Иван", "Петров", "user"),
    ("demo_maria", "Мария", "Смирнова", "user"),
    ("demo_oleg", "Олег", "Волков", "user"),
)
PROJECTS = (
    (
        "Демо: Сайт команды",
        "Подготовить небольшой сайт о команде.",
        "demo_anna",
        ("demo_ivan", "demo_maria"),
        (
            ("Подготовить макет", "demo_maria", "done", "medium", -2),
            ("Сверстать главную страницу", "demo_ivan", "in_progress", "high", 3),
            ("Проверить ссылки", None, "todo", "low", 7),
        ),
    ),
    (
        "Демо: Учебная презентация",
        "Подготовить материалы для защиты учебного проекта.",
        "demo_max",
        ("demo_maria", "demo_oleg"),
        (
            ("Собрать материалы", "demo_oleg", "done", "low", -5),
            ("Подготовить слайды", "demo_maria", "todo", "high", 2),
            ("Провести репетицию", "demo_max", "in_progress", "medium", None),
        ),
    ),
)


def seed_database(engine: Engine) -> bool:
    with Session(engine) as session, session.begin():
        # Serialize simultaneous runs before checking the demo names.
        session.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))
        logins = [login for login, *_ in ACCOUNTS]
        names = [name for name, *_ in PROJECTS]
        if session.scalar(
            select(User.id).where(func.lower(User.login).in_(logins)).limit(1)
        ) or session.scalar(select(Project.id).where(Project.name.in_(names)).limit(1)):
            return False

        users = {}
        for login, first_name, last_name, role in ACCOUNTS:
            user = User(
                login=login,
                first_name=first_name,
                last_name=last_name,
                role=role,
                password_hash=hash_password(PASSWORD),
            )
            session.add(user)
            users[login] = user
        session.flush()

        now = datetime.now(UTC).replace(microsecond=0)
        for name, description, manager, members, tasks in PROJECTS:
            project = Project(
                name=name, description=description, manager_id=users[manager].id
            )
            session.add(project)
            session.flush()
            # PostgreSQL already adds the manager to the team.
            for login in members:
                session.add(ProjectMember(project_id=project.id, user_id=users[login].id))
            session.flush()

            for title, assignee, status, priority, days in tasks:
                task = Task(
                    project_id=project.id,
                    title=title,
                    status=status,
                    priority=priority,
                )
                if assignee is not None:
                    task.assigned_to_id = users[assignee].id
                if days is not None:
                    task.deadline = now + timedelta(days=days)
                session.add(task)
        return True


def main() -> None:
    engine = create_engine(database_url(load_config()), hide_parameters=True)
    try:
        initialize_database(engine)
        if seed_database(engine):
            print("Созданы 5 демонстрационных аккаунтов, 2 проекта и 6 задач.")
        else:
            print(
                "Демонстрационные логины или названия проектов уже есть. Данные не изменены."
            )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
