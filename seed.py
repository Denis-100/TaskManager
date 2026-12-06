from datetime import UTC, datetime, timedelta

from sqlalchemy import create_engine, func, or_, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from backend.config import database_url, load_config
from backend.db.connection import initialize_database
from backend.db.models import Project, ProjectMember, Task, User
from backend.db.passwords import hash_password

PASSWORD = "111111111111"
ACCOUNTS = (
    ("demo_admin", "Елена", "Морозова", "admin"),
    ("demo_anna", "Анна", "Соколова", "manager"),
    ("demo_max", "Максим", "Орлов", "manager"),
    ("demo_ivan", "Иван", "Петров", "user"),
    ("demo_maria", "Мария", "Смирнова", "user"),
    ("demo_oleg", "Олег", "Волков", "user"),
    ("demo_trial", "Дарья", "Кузнецова", "user"),
)
PROJECTS = [
    {
        "name": "Демо: Сайт команды",
        "description": "Собрать сайт команды с портфолио, контактами и описанием проекта.",
        "manager": "demo_anna",
        "members": ["demo_ivan", "demo_maria"],
        "tasks": [
            (
                "Подготовить макет",
                "Согласовать внешний вид главной страницы.",
                "demo_maria",
                "done",
                "medium",
                -2,
            ),
            (
                "Сверстать главную страницу",
                "Собрать адаптивные блоки по макету.",
                "demo_ivan",
                "in_progress",
                "high",
                3,
            ),
            (
                "Проверить ссылки",
                "Пройти по меню и проверить внешние ссылки.",
                None,
                "todo",
                "low",
                7,
            ),
            (
                "Обновить контакты",
                "Заменить старую почту и ссылку на репозиторий.",
                "demo_ivan",
                "todo",
                "high",
                -1,
            ),
            (
                "Исправить мобильное меню",
                "Проверить открытие меню на узком экране.",
                "demo_maria",
                "in_progress",
                "medium",
                -1,
            ),
            (
                "Проверить черновик новости",
                "Пробная задача для редактирования и удаления.",
                None,
                "todo",
                "low",
                None,
            ),
        ],
    },
    {
        "name": "Демо: Учебная презентация",
        "description": "Подготовить доклад о сайте команды и распределить выступление.",
        "manager": "demo_max",
        "members": ["demo_ivan", "demo_maria", "demo_oleg"],
        "tasks": [
            (
                "Собрать материалы",
                "Подобрать снимки интерфейса для доклада.",
                "demo_oleg",
                "done",
                "low",
                -5,
            ),
            (
                "Подготовить слайды",
                "Выбрать три основных сценария работы.",
                "demo_maria",
                "todo",
                "high",
                2,
            ),
            (
                "Провести репетицию",
                "Проверить, что выступление укладывается в пять минут.",
                "demo_max",
                "in_progress",
                "medium",
                None,
            ),
            (
                "Записать пример работы",
                "Подготовить короткий показ назначения задачи.",
                "demo_ivan",
                "todo",
                "medium",
                4,
            ),
        ],
    },
    {
        "name": "Демо: Подготовка документации",
        "description": "Задачи выполнены. Проект готов к завершению и повторному открытию.",
        "manager": "demo_anna",
        "members": ["demo_maria"],
        "tasks": [
            (
                "Описать запуск",
                "Проверить шаги запуска через PyCharm.",
                "demo_maria",
                "done",
                "medium",
                None,
            ),
            (
                "Сверить роли",
                "Сверить права участников с описанием проекта.",
                "demo_anna",
                "done",
                "high",
                -1,
            ),
        ],
    },
    {
        "name": "Демо: Завершённый проект",
        "description": "Первый выпуск сайта уже сдан. Проект закрыт для изменений.",
        "manager": "demo_max",
        "members": ["demo_oleg"],
        "is_completed": True,
        "tasks": [
            (
                "Проверить выпуск",
                "Пройти основные сценарии перед сдачей.",
                "demo_oleg",
                "done",
                "medium",
                -3,
            ),
            (
                "Сохранить итоговую версию",
                "Отметить готовый выпуск в репозитории.",
                "demo_max",
                "done",
                "low",
                None,
            ),
        ],
    },
]


def demo_email(login: str) -> str:
    return f"{login}@example.com"


def seed_database(engine: Engine) -> bool:
    with Session(engine) as session, session.begin():
        demo_logins = [account[0] for account in ACCOUNTS]
        existing_user = session.scalar(
            select(User.id)
            .where(
                or_(
                    func.lower(User.login).in_(demo_logins),
                    func.lower(User.email).in_(
                        [demo_email(login) for login in demo_logins]
                    ),
                )
            )
            .limit(1)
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
                email=demo_email(login),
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
                is_completed=project_data.get("is_completed", False),
            )
            session.add(project)
            session.flush()
            manager_id = users[manager_login].id
            # Databases created by the design branch add the manager through a trigger.
            if session.get(ProjectMember, (project.id, manager_id)) is None:
                session.add(ProjectMember(project_id=project.id, user_id=manager_id))
            for login in project_data["members"]:
                session.add(
                    ProjectMember(project_id=project.id, user_id=users[login].id)
                )
            session.flush()

            for (
                title,
                description,
                assignee,
                status,
                priority,
                deadline_days,
            ) in project_data["tasks"]:
                session.add(
                    Task(
                        project_id=project.id,
                        title=title,
                        description=description,
                        status=status,
                        priority=priority,
                        assigned_to_id=users[assignee].id if assignee else None,
                        deadline=now + timedelta(days=deadline_days)
                        if deadline_days is not None
                        else None,
                    )
                )
        return True


def main() -> None:
    engine = create_engine(database_url(load_config()), hide_parameters=True)
    try:
        initialize_database(engine)
        if seed_database(engine):
            task_count = sum(len(project["tasks"]) for project in PROJECTS)
            print(
                f"Создано демо-аккаунтов: {len(ACCOUNTS)}, проектов: {len(PROJECTS)}, задач: {task_count}."
            )
        else:
            print(
                "Демонстрационные логины, email или названия проектов уже заняты. "
                "Данные не изменены. Для нового набора используйте отдельную пустую базу "
                "или очистите только выделенную демонстрационную базу через интерфейс "
                "главного администратора."
            )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
