from datetime import datetime
from typing import Annotated, Literal, TypedDict

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StringConstraints,
    with_config,
)

MAX_ID = (1 << 63) - 1

Id = Annotated[int, Field(gt=0, le=MAX_ID, strict=True)]
Role = Literal["admin", "manager", "user"]
TaskStatus = Literal["todo", "in_progress", "done"]
Priority = Literal["low", "medium", "high"]


def validate_text(value: str) -> str:
    if "\x00" in value:
        raise ValueError("Text must not contain a null character.")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("Text must be valid Unicode.") from None
    return value


Text = Annotated[str, AfterValidator(validate_text)]
Login = Annotated[
    Text, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)
]
PersonName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
    AfterValidator(validate_text),
]
Email = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=254),
    AfterValidator(validate_text),
]
Title = Annotated[
    Text, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]


def validate_password(value: SecretStr) -> SecretStr:
    validate_text(value.get_secret_value())
    return value


class RequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReadModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


Password = Annotated[
    SecretStr, Field(min_length=1, max_length=1024), AfterValidator(validate_password)
]


def validate_new_password(value: SecretStr) -> SecretStr:
    if value.get_secret_value().isspace():
        raise ValueError("A password must contain a non-whitespace character.")
    return validate_password(value)


NewPassword = Annotated[
    SecretStr,
    Field(min_length=12, max_length=1024),
    AfterValidator(validate_new_password),
]


class Credentials(RequestBody):
    login: Login
    password: Password


class UserCreate(Credentials):
    first_name: PersonName
    last_name: PersonName
    password: NewPassword
    email: Email | None = None


class PasswordChange(RequestBody):
    old_password: Password
    new_password: NewPassword


class AccessToken(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"


# A missing PATCH key is optional. Only nullable columns accept an explicit null.
@with_config(ConfigDict(extra="forbid"))
class UserUpdate(TypedDict, total=False):
    login: Login
    first_name: PersonName
    last_name: PersonName
    email: Email | None
    role: Literal["manager", "user"]


@with_config(ConfigDict(extra="forbid"))
class ProfileUpdate(TypedDict, total=False):
    first_name: PersonName
    last_name: PersonName
    email: Email | None


class PublicUser(ReadModel):
    id: int
    login: str
    first_name: str
    last_name: str
    role: Role


class UserRead(PublicUser):
    email: str | None


class ProjectCreate(RequestBody):
    name: Title
    manager_id: Id
    description: Text | None = None


@with_config(ConfigDict(extra="forbid"))
class ProjectUpdate(TypedDict, total=False):
    name: Title
    manager_id: Id
    description: Text | None


class ProjectRead(ReadModel):
    id: int
    name: str
    manager_id: int
    description: str | None
    created_at: datetime


class MemberCreate(RequestBody):
    user_id: Id


class MemberRead(ReadModel):
    project_id: int
    user_id: int
    joined_at: datetime
    user: PublicUser


class TaskCreate(RequestBody):
    project_id: Id
    title: Title
    description: Text | None = None
    assigned_to_id: Id | None = None
    status: TaskStatus = "todo"
    priority: Priority = "medium"
    deadline: AwareDatetime | None = None


@with_config(ConfigDict(extra="forbid"))
class TaskUpdate(TypedDict, total=False):
    title: Title
    description: Text | None
    assigned_to_id: Id | None
    status: TaskStatus
    priority: Priority
    deadline: AwareDatetime | None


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
