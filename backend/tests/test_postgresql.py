from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from secrets import token_urlsafe
from threading import Barrier

import pytest
from alembic import command
from sqlalchemy import MetaData, delete, func, inspect, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.db.init_admin import ADMIN_LOGIN, initialize_admin
from backend.db.models import Base, Project, ProjectMember, Task, User
from backend.db.passwords import hash_password, verify_password


@pytest.fixture(scope="module")
def password_hash():
    return hash_password(token_urlsafe(24))


@pytest.fixture
def seed(database, password_hash):
    with Session(database) as session, session.begin():
        manager = User(
            login="manager",
            first_name="Project",
            last_name="Manager",
            password_hash=password_hash,
            role="manager",
        )
        member = User(
            login="member",
            first_name="Team",
            last_name="Member",
            password_hash=password_hash,
        )
        outsider = User(
            login="outsider",
            first_name="Outside",
            last_name="Project",
            password_hash=password_hash,
        )
        project = Project(name="First project", manager=manager)
        other_project = Project(name="Second project", manager=manager)
        session.add_all([project, other_project, member, outsider])
        session.flush()
        session.add_all(
            [
                ProjectMember(project_id=project.id, user_id=member.id),
                ProjectMember(project_id=other_project.id, user_id=outsider.id),
            ]
        )
        return project.id, other_project.id, manager.id, member.id, outsider.id


def test_migration_upgrade_check_downgrade_and_reapply(empty_database, alembic_config):
    with empty_database.connect() as connection:
        config = alembic_config
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
        command.check(config)

        inspector = inspect(connection)
        assert set(inspector.get_table_names()) == {
            *Base.metadata.tables,
            "alembic_version",
        }
        membership_pk = inspector.get_pk_constraint("project_members")
        assert membership_pk["constrained_columns"] == ["project_id", "user_id"]
        task_fks = {fk["name"]: fk for fk in inspector.get_foreign_keys("tasks")}
        assignee_fk = task_fks["fk_tasks_assignee_membership"]
        assert assignee_fk["constrained_columns"] == ["project_id", "assigned_to_id"]
        assert assignee_fk["referred_columns"] == ["project_id", "user_id"]
        assert assignee_fk["options"]["ondelete"] == "SET NULL (assigned_to_id)"
        assert {index["name"] for index in inspector.get_indexes("users")} == {
            "uq_users_login_ci",
            "uq_users_email_ci",
        }
        connection.commit()

        command.downgrade(config, "base")
        assert inspect(connection).get_table_names() == ["alembic_version"]
        assert (
            connection.scalar(
                text("SELECT to_regprocedure('taskmanager_add_project_manager()')")
            )
            is None
        )
        connection.commit()

        command.upgrade(config, "head")
        command.check(config)


def test_orm_crud_and_defaults(database, seed):
    project_id, _, manager_id, member_id, _ = seed
    deadline = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)

    with Session(database) as session, session.begin():
        member = session.get(User, member_id)
        project = session.get(Project, project_id)
        membership = session.get(ProjectMember, (project_id, member_id))
        assert project.manager.id == manager_id
        assert project.description is None
        assert project.created_at.tzinfo is not None
        assert membership.joined_at.tzinfo is not None
        assert member.email is None
        assert member.role == "user"

        task = Task(project=project, title="Draft")
        session.add(task)
        session.flush()
        assert (task.status, task.priority) == ("todo", "medium")
        assert task.created_at.tzinfo is not None
        assert (task.assigned_to_id, task.description, task.deadline) == (
            None,
            None,
            None,
        )
        task_id = task.id

        project.description = "Description"
        member.email = "team@example.test"
        task.title = "Updated"
        task.assigned_to_id = member_id
        task.status = "in_progress"
        task.priority = "high"
        task.deadline = deadline

    with Session(database) as session, session.begin():
        task = session.get(Task, task_id)
        assert (task.title, task.status, task.priority) == (
            "Updated",
            "in_progress",
            "high",
        )
        assert task.deadline == deadline
        assert task.assignee_membership.user.email == "team@example.test"
        assert task.project.description == "Description"
        task.status = "done"
        task.priority = "low"

    with Session(database) as session, session.begin():
        task = session.get(Task, task_id)
        assert (task.status, task.priority) == ("done", "low")
        session.delete(task)

    with Session(database) as session:
        assert session.get(Task, task_id) is None


@pytest.mark.parametrize(
    ("field", "value", "constraint"),
    [
        ("login", "MeMbEr", "uq_users_login_ci"),
        ("email", "TEAM@EXAMPLE.TEST", "uq_users_email_ci"),
        ("role", "owner", "ck_users_role"),
        ("password_hash", "plaintext", "ck_users_password_hash"),
        ("login", " member ", "ck_users_login"),
        ("email", "", "ck_users_email"),
    ],
)
def test_user_constraints(database, seed, password_hash, field, value, constraint):
    _, _, _, member_id, _ = seed
    with database.begin() as connection:
        connection.execute(
            update(User).where(User.id == member_id).values(email="team@example.test")
        )

    attributes = {
        "login": "another",
        "first_name": "Test",
        "last_name": "User",
        "password_hash": password_hash,
    }
    attributes[field] = value
    with (
        pytest.raises(IntegrityError) as error,
        Session(database) as session,
        session.begin(),
    ):
        session.add(User(**attributes))
    assert error.value.orig.diag.constraint_name == constraint


def test_unicode_login_and_email_follow_database_locale(database, password_hash):
    with database.begin() as connection:
        if connection.scalar(select(func.lower("ЁЖ"))) != "ёж":
            pytest.skip("This database locale has no Cyrillic case conversion.")
        connection.execute(
            User.__table__.insert(),
            {
                "login": "Ёж",
                "email": "ЁЖ@example.test",
                "first_name": "Test",
                "last_name": "User",
                "password_hash": password_hash,
            },
        )
        assert (
            connection.scalar(select(User.login).where(func.lower(User.login) == "ёж"))
            == "Ёж"
        )

    for login, email, name in [
        ("ёЖ", None, "uq_users_login_ci"),
        ("other", "ёж@Example.test", "uq_users_email_ci"),
    ]:
        with (
            pytest.raises(IntegrityError) as error,
            Session(database) as session,
            session.begin(),
        ):
            session.add(
                User(
                    login=login,
                    email=email,
                    first_name="Test",
                    last_name="User",
                    password_hash=password_hash,
                )
            )
        assert error.value.orig.diag.constraint_name == name


@pytest.mark.parametrize(
    ("field", "value", "constraint"),
    [
        ("status", "cancelled", "ck_tasks_status"),
        ("priority", "urgent", "ck_tasks_priority"),
        ("project_id", -1, "fk_tasks_project"),
    ],
)
def test_task_constraints(database, seed, field, value, constraint):
    project_id, _, _, _, _ = seed
    attributes = {"project_id": project_id, "title": "Task"}
    attributes[field] = value
    with (
        pytest.raises(IntegrityError) as error,
        Session(database) as session,
        session.begin(),
    ):
        session.add(Task(**attributes))
    assert error.value.orig.diag.constraint_name == constraint


def test_composite_primary_key_and_cross_project_assignment(database, seed):
    project_id, other_project_id, _, member_id, outsider_id = seed
    with (
        pytest.raises(IntegrityError) as error,
        Session(database) as session,
        session.begin(),
    ):
        session.add(ProjectMember(project_id=project_id, user_id=member_id))
    assert error.value.orig.sqlstate == "23505"

    with (
        pytest.raises(IntegrityError) as error,
        Session(database) as session,
        session.begin(),
    ):
        session.add(
            Task(
                project_id=project_id, assigned_to_id=outsider_id, title="Invalid task"
            )
        )
    assert error.value.orig.diag.constraint_name == "fk_tasks_assignee_membership"

    with Session(database) as session, session.begin():
        task = Task(project_id=project_id, assigned_to_id=member_id, title="Assigned")
        session.add(task)
        session.flush()
        task_id = task.id

    with pytest.raises(IntegrityError) as error, database.begin() as connection:
        connection.execute(
            update(Task).where(Task.id == task_id).values(project_id=other_project_id)
        )
    assert error.value.orig.diag.constraint_name == "fk_tasks_assignee_membership"


@pytest.mark.parametrize("delete_user", [False, True])
def test_delete_member_unassigns_task(database, seed, delete_user):
    project_id, _, _, member_id, _ = seed
    with Session(database) as session, session.begin():
        task = Task(
            project_id=project_id, assigned_to_id=member_id, title="Keep this task"
        )
        session.add(task)
        session.flush()
        task_id = task.id

    with Session(database) as session, session.begin():
        if delete_user:
            session.delete(session.get(User, member_id))
        else:
            session.delete(session.get(ProjectMember, (project_id, member_id)))

    with Session(database) as session:
        task = session.get(Task, task_id)
        assert task.assigned_to_id is None
        assert task.project_id == project_id
        assert session.get(ProjectMember, (project_id, member_id)) is None
        assert (session.get(User, member_id) is None) == delete_user


def test_manager_membership_and_reassignment(database, seed, password_hash):
    project_id, _, manager_id, _, _ = seed
    with Session(database) as session:
        assert session.get(ProjectMember, (project_id, manager_id)) is not None

    with pytest.raises(IntegrityError) as error, database.begin() as connection:
        connection.execute(delete(User).where(User.id == manager_id))
    assert error.value.orig.diag.constraint_name == "fk_projects_manager"

    with pytest.raises(IntegrityError) as error, database.begin() as connection:
        connection.execute(
            delete(ProjectMember).where(
                ProjectMember.project_id == project_id,
                ProjectMember.user_id == manager_id,
            )
        )
    assert error.value.orig.diag.constraint_name == "fk_projects_manager_membership"

    with Session(database) as session, session.begin():
        replacement = User(
            login="replacement",
            first_name="Replacement",
            last_name="Manager",
            password_hash=password_hash,
            role="manager",
        )
        session.add(replacement)
        project = session.get(Project, project_id)
        project.manager = replacement
        session.flush()
        replacement_id = replacement.id
        assert session.get(ProjectMember, (project_id, replacement_id)) is not None
        assert session.get(ProjectMember, (project_id, manager_id)) is not None
        session.delete(session.get(ProjectMember, (project_id, manager_id)))

    with Session(database) as session:
        assert session.get(Project, project_id).manager_id == replacement_id
        assert session.get(ProjectMember, (project_id, manager_id)) is None


def test_manager_trigger_uses_the_project_schema(database, seed):
    _, _, manager_id, _, _ = seed
    with database.begin() as connection:
        schema = connection.scalar(text("SELECT current_schema()"))
        projects = Project.__table__.to_metadata(MetaData(), schema=schema)
        connection.execute(text("SET LOCAL search_path = pg_catalog"))
        project_id = connection.scalar(
            projects.insert()
            .values(name="Qualified project", manager_id=manager_id)
            .returning(projects.c.id)
        )

    with Session(database) as session:
        assert session.get(ProjectMember, (project_id, manager_id)) is not None


def test_delete_project_cascades_without_deleting_users_or_other_projects(
    database, seed
):
    project_id, other_project_id, manager_id, member_id, outsider_id = seed
    with Session(database) as session, session.begin():
        session.add_all(
            [
                Task(project_id=project_id, assigned_to_id=member_id, title="Delete"),
                Task(
                    project_id=other_project_id,
                    assigned_to_id=outsider_id,
                    title="Keep",
                ),
            ]
        )

    with Session(database) as session, session.begin():
        session.delete(session.get(Project, project_id))

    with Session(database) as session:
        assert session.get(Project, project_id) is None
        assert session.get(Project, other_project_id) is not None
        assert session.scalar(select(func.count()).select_from(Task)) == 1
        assert session.scalar(select(Task.title)) == "Keep"
        assert session.get(ProjectMember, (project_id, manager_id)) is None
        assert session.get(ProjectMember, (project_id, member_id)) is None
        assert session.get(ProjectMember, (other_project_id, outsider_id)) is not None
        assert session.scalar(select(func.count()).select_from(User)) == 3


def test_admin_initialization_and_password_rotation(database):
    initial_password = token_urlsafe(24)
    replacement_password = token_urlsafe(24)
    with pytest.raises(ValueError, match="at least 12"):
        initialize_admin(database, ADMIN_LOGIN)
    assert initialize_admin(database, initial_password)
    assert not initialize_admin(database, token_urlsafe(24))

    with Session(database) as session, session.begin():
        admin = session.scalar(select(User).where(User.login == ADMIN_LOGIN))
        assert admin.role == "admin"
        assert admin.password_hash != initial_password
        assert verify_password(initial_password, admin.password_hash)
        admin.password_hash = hash_password(replacement_password)

    assert not initialize_admin(database, initial_password)
    with Session(database) as session:
        admin_hash = session.scalar(
            select(User.password_hash).where(User.login == ADMIN_LOGIN)
        )
        assert verify_password(replacement_password, admin_hash)
        assert not verify_password(initial_password, admin_hash)


def test_explicit_demo_initialization(database):
    with pytest.raises(ValueError, match="agreed demo password"):
        initialize_admin(database, token_urlsafe(24), local_demo=True)
    assert initialize_admin(database, ADMIN_LOGIN, local_demo=True)
    with Session(database) as session:
        admin_hash = session.scalar(
            select(User.password_hash).where(User.login == ADMIN_LOGIN)
        )
        assert verify_password(ADMIN_LOGIN, admin_hash)


def test_bootstrap_does_not_promote_existing_user(database, password_hash):
    with Session(database) as session, session.begin():
        session.add(
            User.for_registration(
                login=ADMIN_LOGIN.upper(),
                first_name="Already",
                last_name="Present",
                password_hash=password_hash,
            )
        )

    with pytest.raises(ValueError, match="non-admin"):
        initialize_admin(database, token_urlsafe(24))
    with Session(database) as session:
        assert session.execute(select(User.role, User.password_hash)).one() == (
            "user",
            password_hash,
        )


def test_concurrent_bootstrap_creates_one_admin(database):
    start = Barrier(2)

    def initialize(password):
        start.wait(timeout=5)
        return initialize_admin(database, password)

    passwords = [token_urlsafe(24), token_urlsafe(24)]
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(initialize, passwords))

    assert sorted(results) == [False, True]
    with Session(database) as session:
        admin = session.scalars(select(User)).one()
        assert admin.role == "admin"
        assert verify_password(passwords[results.index(True)], admin.password_hash)
