import argparse
import sys
import warnings
from getpass import GetPassWarning, getpass

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError

from backend.db.connection import create_db_engine
from backend.db.models import User
from backend.db.passwords import hash_password

ADMIN_LOGIN = "admin"


def _admin_exists(connection: Connection) -> bool:
    role = connection.scalar(
        select(User.role).where(func.lower(User.login) == ADMIN_LOGIN)
    )
    if role is not None and role != "admin":
        raise ValueError(
            "The initial administrator login is occupied by a non-admin user."
        )
    return role == "admin"


def initialize_admin(
    engine: Engine, password: str, *, local_demo: bool = False
) -> bool:
    """Create the initial administrator once. Return False if it already exists."""
    with engine.connect() as connection:
        if _admin_exists(connection):
            return False
        if local_demo:
            address = connection.scalar(select(func.inet_server_addr()))
            if address is not None and not address.is_loopback:
                raise ValueError(
                    "Local demo mode requires a local PostgreSQL connection."
                )

    if local_demo:
        if password != ADMIN_LOGIN:
            raise ValueError("Local demo mode expects the agreed demo password.")
    elif len(password) < 12 or password.isspace():
        raise ValueError("Use an administrator password of at least 12 characters.")

    password_hash = hash_password(password)
    statement = (
        insert(User)
        .values(
            login=ADMIN_LOGIN,
            first_name="System",
            last_name="Administrator",
            password_hash=password_hash,
            role="admin",
        )
        .on_conflict_do_nothing(index_elements=[func.lower(User.login)])
        .returning(User.id)
    )
    with engine.begin() as connection:
        if connection.scalar(statement) is not None:
            return True
        if _admin_exists(connection):
            return False
        raise ValueError(
            "The administrator login changed concurrently. Rerun initialization."
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Initialize the TaskManager administrator."
    )
    parser.add_argument(
        "--local-demo",
        action="store_true",
        help="Allow the agreed weak password for a local demo.",
    )
    args = parser.parse_args()

    engine = None
    try:
        engine = create_db_engine()
        with engine.connect() as connection:
            exists = _admin_exists(connection)
        if exists:
            print("Administrator already exists.")
            return 0

        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            password = getpass("Administrator password: ")
            if password != getpass("Confirm administrator password: "):
                raise ValueError("Passwords do not match.")

        created = initialize_admin(engine, password, local_demo=args.local_demo)
        print("Administrator created." if created else "Administrator already exists.")
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    except (GetPassWarning, EOFError, KeyboardInterrupt):
        print(
            "A terminal with hidden input is required. Initialization cancelled.",
            file=sys.stderr,
        )
        return 1
    except SQLAlchemyError:
        print(
            "Initialization failed. Check the database connection and apply migrations.",
            file=sys.stderr,
        )
        return 1
    finally:
        if engine is not None:
            engine.dispose()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
