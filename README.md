# TaskManager

TaskManager — учебное веб-приложение для управления проектами и задачами. Администратор назначает руководителей, руководители формируют команды и распределяют задачи, участники отмечают ход работы.

**Текущий этап — база данных.** В репозитории доступны схема PostgreSQL, модели SQLAlchemy, миграции Alembic, команда создания администратора и тесты. Веб-интерфейс и REST API на FastAPI запланированы на следующие этапы.

## Что уже реализовано

| Таблица | Что хранит |
| --- | --- |
| `users` | Пользователи с ролями `admin`, `manager` и `user`. Логин и необязательный email уникальны без учёта регистра. Пароли хранятся в виде хешей Argon2id. |
| `projects` | Проекты и их руководители. При создании проекта или смене руководителя БД добавляет его в команду. |
| `project_members` | Участники проектов. Составной первичный ключ реализует связь «многие ко многим» между пользователями и проектами. |
| `tasks` | Задачи с необязательными исполнителем и дедлайном. Статусы — `todo`, `in_progress`, `done`. Приоритеты — `low`, `medium`, `high`. По умолчанию используются `todo` и `medium`. |

База запрещает назначать задачу пользователю вне проекта. При удалении участника задача сохраняется, а назначение снимается. Удаление проекта удаляет его задачи и членства. Проверки прав на действия пользователей относятся к будущему API.

## Локальный запуск

Понадобятся Python 3.10+ и PostgreSQL 15+. Для логинов на кириллице выберите локаль PostgreSQL с поддержкой преобразования регистра Unicode, например `C.UTF-8` на Linux.

### 1. Подготовьте окружение Python

Выполняйте команды из корня репозитория. Создайте виртуальное окружение командой `python -m venv .venv`, затем активируйте его.

| Терминал | Команда |
| --- | --- |
| Windows PowerShell | `.\.venv\Scripts\Activate.ps1` |
| Linux или macOS | `source .venv/bin/activate` |

```bash
python -m pip install -r requirements.txt
```

### 2. Создайте базу и настройте подключение

Выполните под администратором PostgreSQL в `psql`. Команда `\password` запросит пароль для роли PostgreSQL `taskmanager`.

```sql
CREATE ROLE taskmanager LOGIN;
\password taskmanager
CREATE DATABASE taskmanager OWNER taskmanager;
```

В терминале проекта задайте `DATABASE_URL`. Замените `YOUR_PASSWORD` на заданный пароль роли PostgreSQL. Специальные символы в пароле нужно закодировать для URL. Храните строку подключения с реальным паролем вне Git.

**Windows PowerShell**

```powershell
$env:DATABASE_URL = 'postgresql+psycopg://taskmanager:YOUR_PASSWORD@localhost:5432/taskmanager'
```

**Linux или macOS**

```bash
export DATABASE_URL='postgresql+psycopg://taskmanager:YOUR_PASSWORD@localhost:5432/taskmanager'
```

### 3. Примените миграции

```bash
python -m alembic upgrade head
python -m alembic current
```

Первая команда создаст таблицы, индексы и ограничения. При следующих запусках она применит только новые миграции. Вторая покажет текущую версию схемы.

### 4. Создайте администратора приложения

```bash
python -m backend.db.init_admin
```

Команда создаёт пользователя приложения с логином `admin` и запрашивает пароль длиной от 12 символов без отображения при вводе. Повторный запуск сохраняет текущий пароль. В локальной демонстрационной базе доступен вариант `python -m backend.db.init_admin --local-demo`. В этом режиме введите `admin` в обоих запросах пароля. Учётную запись можно увидеть запросом `SELECT login, role FROM users;` в базе `taskmanager`.

## Тестирование

```bash
python -m pip install -r backend/tests/requirements.txt
python -m pytest backend/tests
```

Для интеграционных тестов создайте отдельную базу, например `CREATE DATABASE taskmanager_test OWNER taskmanager;`, и задайте `TEST_DATABASE_URL` тем же способом, что и `DATABASE_URL`, указав `taskmanager_test` в конце URL. Тесты создают и удаляют временные схемы. Без этой переменной запускаются автономные проверки, а тесты PostgreSQL пропускаются.

## Структура репозитория

- [backend/db/](backend/db/) — модели SQLAlchemy, подключение, хеширование и инициализация администратора.
- [backend/db/migrations/](backend/db/migrations/) — миграции Alembic.
- [backend/tests/](backend/tests/) — автономные и интеграционные тесты.
- [docs/](docs/) — диаграммы и отчёты.
- [frontend/](frontend/) — каталог для будущего веб-интерфейса.
