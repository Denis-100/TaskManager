from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'manager', 'user')", name="ck_users_role"),
        CheckConstraint("login <> '' AND login = btrim(login)", name="ck_users_login"),
        CheckConstraint("email <> '' AND email = btrim(email)", name="ck_users_email"),
        CheckConstraint(
            "password_hash LIKE '$argon2id$%'", name="ck_users_password_hash"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    login: Mapped[str] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(254))
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), server_default="user")

    @classmethod
    def for_registration(
        cls,
        *,
        login: str,
        first_name: str,
        last_name: str,
        password_hash: str,
        email: str | None = None,
    ) -> User:
        return cls(
            login=login,
            first_name=first_name,
            last_name=last_name,
            password_hash=password_hash,
            email=email,
            role="user",
        )


Index("uq_users_login_ci", func.lower(User.login), unique=True)
Index("uq_users_email_ci", func.lower(User.email), unique=True)


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        # The migration's AFTER trigger creates this membership in the same transaction.
        ForeignKeyConstraint(
            ["id", "manager_id"],
            ["project_members.project_id", "project_members.user_id"],
            name="fk_projects_manager_membership",
            deferrable=True,
            initially="DEFERRED",
            use_alter=True,
        ),
        Index("ix_projects_manager_id", "manager_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    manager_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_projects_manager", ondelete="RESTRICT"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    manager: Mapped[User] = relationship()


class ProjectMember(Base):
    __tablename__ = "project_members"
    __table_args__ = (Index("ix_project_members_user_id", "user_id"),)

    project_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "projects.id", name="fk_project_members_project", ondelete="CASCADE"
        ),
        primary_key=True,
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_project_members_user", ondelete="CASCADE"),
        primary_key=True,
    )
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    project: Mapped[Project] = relationship(foreign_keys=[project_id])
    user: Mapped[User] = relationship()


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "assigned_to_id"],
            ["project_members.project_id", "project_members.user_id"],
            name="fk_tasks_assignee_membership",
            ondelete="SET NULL (assigned_to_id)",
        ),
        CheckConstraint(
            "status IN ('todo', 'in_progress', 'done')", name="ck_tasks_status"
        ),
        CheckConstraint(
            "priority IN ('low', 'medium', 'high')", name="ck_tasks_priority"
        ),
        Index("ix_tasks_project_id", "project_id"),
        Index(
            "ix_tasks_project_assignee",
            "project_id",
            "assigned_to_id",
            postgresql_where=text("assigned_to_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("projects.id", name="fk_tasks_project", ondelete="CASCADE"),
    )
    assigned_to_id: Mapped[int | None] = mapped_column(BigInteger)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), server_default="todo")
    priority: Mapped[str] = mapped_column(String(10), server_default="medium")
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    project: Mapped[Project] = relationship()
    assignee_membership: Mapped[ProjectMember | None] = relationship(viewonly=True)
