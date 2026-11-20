from collections.abc import Iterator, Mapping
from typing import Annotated, TypeVar

from fastapi import Depends, HTTPException, Path, Request
from sqlalchemy.orm import Session

from backend.api.schemas import MAX_ID
from backend.db.models import Base

Model = TypeVar("Model", bound=Base)


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


DbSession = Annotated[Session, Depends(get_session)]
PathId = Annotated[int, Path(gt=0, le=MAX_ID)]


def get_or_404(
    session: Session,
    model: type[Model],
    identity: int | tuple[int, int],
    detail: str,
    *,
    for_update: bool = False,
) -> Model:
    record = session.get(
        model, identity, with_for_update=for_update, populate_existing=for_update
    )
    if record is None:
        raise HTTPException(status_code=404, detail=detail)
    return record


def apply_changes(record: Base, changes: Mapping[str, object]) -> None:
    for field, value in changes.items():
        setattr(record, field, value)
