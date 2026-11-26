import re
from datetime import datetime
from typing import Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    ValidationInfo,
    field_validator,
)

MAX_ID = (1 << 63) - 1
Role = Literal["admin", "manager", "user"]
TaskStatus = Literal["todo", "in_progress", "done"]
Priority = Literal["low", "medium", "high"]
EMAIL_ATOM = r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+"
EMAIL_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
EMAIL_PATTERN = re.compile(rf"{EMAIL_ATOM}(?:\.{EMAIL_ATOM})*@(?:{EMAIL_LABEL}\.)+{EMAIL_LABEL}")


def check_text(value: str) -> None:
    if "\x00" in value:
        raise ValueError("Text must not contain a null character.")
    # JSON escape sequences can produce a string that cannot be sent to PostgreSQL.
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("Text must be valid UTF-8.") from None


class RequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator(
        "login", "first_name", "last_name", "email", "name", "title", "description",
        mode="before",
        check_fields=False,
    )
    @classmethod
    def trim_text(cls, value, info: ValidationInfo):
        if isinstance(value, str):
            value = value.strip()
            if info.field_name == "email" and not value:
                return None
        return value

    @field_validator(
        "login",
        "first_name",
        "last_name",
        "email",
        "name",
        "title",
        "description",
        check_fields=False,
    )
    @classmethod
    def check_database_text(cls, value: str | None) -> str | None:
        if value is not None:
            check_text(value)
        return value

    @field_validator("email", check_fields=False)
    @classmethod
    def validate_email(cls, value: str | None) -> str | None:
        if value is not None and (
            len(value.split("@", 1)[0]) > 64 or not EMAIL_PATTERN.fullmatch(value)
        ):
            raise ValueError("Введите корректный адрес электронной почты.")
        return value

    @field_validator("password", "old_password", "new_password", check_fields=False)
    @classmethod
    def check_password(cls, value: SecretStr) -> SecretStr:
        check_text(value.get_secret_value())
        return value


class ReadModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def check_new_password(value: SecretStr) -> SecretStr:
    if value.get_secret_value().isspace():
        raise ValueError("A password must contain a non-whitespace character.")
    return value


class Credentials(RequestBody):
    login: str = Field(min_length=1, max_length=50)
    password: SecretStr = Field(min_length=1, max_length=1024)


class UserCreate(Credentials):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    password: SecretStr = Field(min_length=12, max_length=1024)
    email: str | None = Field(default=None, min_length=1, max_length=254)

    validate_new_password = field_validator("password")(check_new_password)


class AdminUserCreate(UserCreate):
    role: Role = "user"


class PasswordChange(RequestBody):
    old_password: SecretStr = Field(min_length=1, max_length=1024)
    new_password: SecretStr = Field(min_length=12, max_length=1024)

    validate_new_password = field_validator("new_password")(check_new_password)


class PasswordReset(RequestBody):
    new_password: SecretStr = Field(min_length=12, max_length=1024)
    confirmed: bool = Field(strict=True)

    validate_new_password = field_validator("new_password")(check_new_password)

    @field_validator("confirmed")
    @classmethod
    def check_confirmation(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Подтвердите сброс пароля.")
        return value


class ClearDatabase(RequestBody):
    password: SecretStr = Field(min_length=1, max_length=1024)


class AccessToken(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"


# Defaults allow omitted PATCH keys. An explicit null is rejected for required columns.
class ProfileUpdate(RequestBody):
    first_name: str = Field(default=None, min_length=1, max_length=100)
    last_name: str = Field(default=None, min_length=1, max_length=100)
    email: str | None = Field(default=None, min_length=1, max_length=254)


class UserUpdate(ProfileUpdate):
    login: str = Field(default=None, min_length=1, max_length=50)
    role: Role = None


class PublicUser(ReadModel):
    id: int
    login: str
    first_name: str
    last_name: str
    role: Role


class UserRead(PublicUser):
    email: str | None
    is_main_admin: bool


class ProfileRead(UserRead):
    password_notice: Literal["default", "temporary"] | None


class ProjectCreate(RequestBody):
    name: str = Field(min_length=1, max_length=200)
    manager_id: int = Field(gt=0, le=MAX_ID, strict=True)
    description: str | None = None


class ProjectUpdate(RequestBody):
    name: str = Field(default=None, min_length=1, max_length=200)
    manager_id: int = Field(default=None, gt=0, le=MAX_ID, strict=True)
    description: str | None = None


class ProjectCompletion(RequestBody):
    is_completed: bool = Field(strict=True)


class ProjectRead(ReadModel):
    id: int
    name: str
    manager_id: int
    is_completed: bool
    description: str | None
    created_at: datetime


class MemberCreate(RequestBody):
    user_id: int = Field(gt=0, le=MAX_ID, strict=True)


class MemberRead(ReadModel):
    project_id: int
    user_id: int
    joined_at: datetime
    user: PublicUser


class TaskCreate(RequestBody):
    project_id: int = Field(gt=0, le=MAX_ID, strict=True)
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    assigned_to_id: int | None = Field(default=None, gt=0, le=MAX_ID, strict=True)
    status: TaskStatus = "todo"
    priority: Priority = "medium"
    deadline: AwareDatetime | None = None


class TaskUpdate(RequestBody):
    title: str = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    assigned_to_id: int | None = Field(default=None, gt=0, le=MAX_ID, strict=True)
    status: TaskStatus = None
    priority: Priority = None
    deadline: AwareDatetime | None = None


class TaskRead(ReadModel):
    id: int
    project_id: int
    title: str
    description: str | None
    assigned_to_id: int | None
    status: TaskStatus
    priority: Priority
    deadline: datetime | None
    created_at: datetime
