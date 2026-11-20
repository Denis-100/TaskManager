"""Create the TaskManager PostgreSQL schema (PostgreSQL 15+)."""

import sqlalchemy as sa
from alembic import op

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("login", sa.String(50), nullable=False),
        sa.Column("email", sa.String(254)),
        sa.Column("first_name", sa.String(100), nullable=False),
        sa.Column("last_name", sa.String(100), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), nullable=False, server_default="user"),
        sa.CheckConstraint(
            "role IN ('admin', 'manager', 'user')", name="ck_users_role"
        ),
        sa.CheckConstraint(
            "login <> '' AND login = btrim(login)", name="ck_users_login"
        ),
        sa.CheckConstraint(
            "email <> '' AND email = btrim(email)", name="ck_users_email"
        ),
        sa.CheckConstraint(
            "password_hash LIKE '$argon2id$%'", name="ck_users_password_hash"
        ),
    )
    op.create_index(
        "uq_users_login_ci", "users", [sa.text("lower(login)")], unique=True
    )
    op.create_index(
        "uq_users_email_ci", "users", [sa.text("lower(email)")], unique=True
    )

    op.create_table(
        "projects",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("manager_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["manager_id"],
            ["users.id"],
            name="fk_projects_manager",
            ondelete="RESTRICT",
        ),
    )
    op.create_index("ix_projects_manager_id", "projects", ["manager_id"])

    op.create_table(
        "project_members",
        sa.Column("project_id", sa.BigInteger()),
        sa.Column("user_id", sa.BigInteger()),
        sa.Column(
            "joined_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("project_id", "user_id"),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_project_members_project",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_project_members_user",
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_project_members_user_id", "project_members", ["user_id"])

    # Validate at commit so the AFTER trigger can create the manager's membership.
    op.create_foreign_key(
        "fk_projects_manager_membership",
        "projects",
        "project_members",
        ["id", "manager_id"],
        ["project_id", "user_id"],
        deferrable=True,
        initially="DEFERRED",
    )
    op.execute("""
        CREATE FUNCTION taskmanager_add_project_manager() RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog
        AS $$
        BEGIN
            EXECUTE format(
                'INSERT INTO %I.project_members (project_id, user_id)
                 VALUES ($1, $2) ON CONFLICT (project_id, user_id) DO NOTHING',
                TG_TABLE_SCHEMA
            ) USING NEW.id, NEW.manager_id;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER trg_projects_add_manager
        AFTER INSERT OR UPDATE OF manager_id ON projects
        FOR EACH ROW EXECUTE FUNCTION taskmanager_add_project_manager()
    """)

    op.create_table(
        "tasks",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("project_id", sa.BigInteger(), nullable=False),
        sa.Column("assigned_to_id", sa.BigInteger()),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("status", sa.String(20), nullable=False, server_default="todo"),
        sa.Column("priority", sa.String(10), nullable=False, server_default="medium"),
        sa.Column("deadline", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name="fk_tasks_project", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "assigned_to_id"],
            ["project_members.project_id", "project_members.user_id"],
            name="fk_tasks_assignee_membership",
            ondelete="SET NULL (assigned_to_id)",
        ),
        sa.CheckConstraint(
            "status IN ('todo', 'in_progress', 'done')", name="ck_tasks_status"
        ),
        sa.CheckConstraint(
            "priority IN ('low', 'medium', 'high')", name="ck_tasks_priority"
        ),
    )
    op.create_index("ix_tasks_project_id", "tasks", ["project_id"])
    op.create_index(
        "ix_tasks_project_assignee",
        "tasks",
        ["project_id", "assigned_to_id"],
        postgresql_where=sa.text("assigned_to_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_table("tasks")
    op.execute("DROP TRIGGER trg_projects_add_manager ON projects")
    op.execute("DROP FUNCTION taskmanager_add_project_manager()")
    op.drop_constraint("fk_projects_manager_membership", "projects", type_="foreignkey")
    op.drop_table("project_members")
    op.drop_table("projects")
    op.drop_table("users")
