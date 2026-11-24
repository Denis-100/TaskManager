from datetime import UTC, datetime, timedelta

from sqlalchemy import create_engine, func, select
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
PROJECTS = [
    {
        "name": "Демо: Сайт команды",
        "description": "Подготовить небольшой сайт о команде.",
        "manager": "demo_anna",
        "members": ["demo_ivan", "demo_maria"],
        "tasks": [
            {
                "title": "Подготовить макет",
                "assignee": "demo_maria",
                "status": "done",
                "priority": "medium",
                "deadline_days": -2,
            },
            {
                "title": "Сверстать главную страницу",
                "assignee": "demo_ivan",
                "status": "in_progress",
                "priority": "high",
                "deadline_days": 3,
            },
            {
                "title": "Проверить ссылки",
                "assignee": None,
                "status": "todo",
                "priority": "low",
                "deadline_days": 7,
            },
        ],
    },
    {
        "name": "Демо: Учебная презентация",
        "description": "Подготовить материалы для защиты учебного проекта.",
        "manager": "demo_max",
        "members": ["demo_maria", "demo_oleg"],
        "tasks": [
            {
                "title": "Собрать материалы",
                "assignee": "demo_oleg",
                "status": "done",
                "priority": "low",
                "deadline_days": -5,
            },
            {
                "title": "Подготовить слайды",
                "assignee": "demo_maria",
                "status": "todo",
                "priority": "high",
                "deadline_days": 2,
            },
            {
                "title": "Провести репетицию",
                "assignee": "demo_max",
                "status": "in_progress",
                "priority": "medium",
                "deadline_days": None,
            },
        ],
    },
]


def seed_database(engine: Engine) -> bool:
    with Session(engine) as session, session.begin():
        demo_logins = [account[0] for account in ACCOUNTS]
        existing_user = session.scalar(
            select(User.id).where(func.lower(User.login).in_(demo_logins)).limit(1)
        )
        if existing_user is not None:
            return False

        demo_names = [project["name"] for project in PROJECTS]
        existing_project = session.scalar(
            select(Project.id).where(Project.name.in_(demo_names)).limit(1)
        )
        if existing_project is not None:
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
        for project_data in PROJECTS:
            manager_login = project_data["manager"]
            project = Project(
                name=project_data["name"],
                description=project_data["description"],
                manager_id=users[manager_login].id,
            )
            session.add(project)
            session.flush()
            manager_id = users[manager_login].id
            # Databases created by the design branch add the manager through a trigger.
            if session.get(ProjectMember, (project.id, manager_id)) is None:
                session.add(ProjectMember(project_id=project.id, user_id=manager_id))
            for login in project_data["members"]:
                session.add(ProjectMember(project_id=project.id, user_id=users[login].id))
            session.flush()

            for task_data in project_data["tasks"]:
                task = Task(
                    project_id=project.id,
                    title=task_data["title"],
                    status=task_data["status"],
                    priority=task_data["priority"],
                )
                assignee_login = task_data["assignee"]
                if assignee_login is not None:
                    task.assigned_to_id = users[assignee_login].id

                deadline_days = task_data["deadline_days"]
                if deadline_days is not None:
                    task.deadline = now + timedelta(days=deadline_days)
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
