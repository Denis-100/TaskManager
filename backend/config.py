import json
from pathlib import Path
from secrets import token_urlsafe

from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parents[1]
CONFIG_FILE = ROOT / "config.local.json"
DEFAULT_MIN_DEADLINE_MINUTES = 30


def load_config() -> dict:
    path = CONFIG_FILE
    if not path.exists():
        path = ROOT / "config.example.json"
    try:
        config = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError:
        raise ValueError("Исправьте формат JSON в config.local.json.") from None
    if not isinstance(config, dict):
        raise TypeError("Настройки в config.local.json должны быть объектом JSON.")

    minimum = config.setdefault("min_deadline_minutes", DEFAULT_MIN_DEADLINE_MINUTES)
    if type(minimum) is not int or minimum < 0:
        raise ValueError(
            "Настройка min_deadline_minutes в config.local.json должна быть целым числом не меньше 0."
        )

    secret = config.get("jwt_secret")
    if secret is None or secret == "":
        config["jwt_secret"] = token_urlsafe(32)
    elif not isinstance(secret, str) or len(secret.encode()) < 32:
        raise ValueError(
            "Очистите jwt_secret в config.local.json для генерации нового ключа."
        )
    if path != CONFIG_FILE or not secret:
        CONFIG_FILE.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return config


def database_url(config: dict, *, test: bool = False) -> URL:
    name = config.get("database")
    if test:
        name = config.get("test_database")
        if not name or name == config.get("database"):
            raise ValueError("Укажите отдельную базу в test_database в config.local.json.")
    password = config.get("password")
    if not isinstance(password, str) or not password:
        raise ValueError("Укажите пароль PostgreSQL в config.local.json.")
    return URL.create(
        "postgresql+psycopg",
        username=config["user"],
        password=password,
        host=config["host"],
        port=config["port"],
        database=name,
    )
