# TaskManager

TaskManager — менеджер задач для командной работы. В нём можно создавать проекты, собирать команды, назначать задачи и отслеживать сроки и прогресс.

## Что уже реализовано

| Таблица | Что хранит |
| --- | --- |
| `users` | Пользователи с ролями `admin`, `manager` и `user`. Логин и необязательный email уникальны без учёта регистра. Пароли хранятся в виде хешей Argon2id. |
| `projects` | Проекты и их руководители. При создании проекта или смене руководителя БД добавляет его в команду. |
| `project_members` | Участники проектов. Составной первичный ключ реализует связь «многие ко многим» между пользователями и проектами. |
| `tasks` | Задачи с необязательными исполнителем и дедлайном. Статусы — `todo`, `in_progress`, `done`. Приоритеты — `low`, `medium`, `high`. По умолчанию используются `todo` и `medium`. |

База запрещает назначать задачу пользователю вне проекта. При удалении участника задача сохраняется, а назначение снимается. Удаление проекта удаляет его задачи и членства.

## Установка на Windows

Понадобятся Git, Python 3.12, PostgreSQL 15+ и pgAdmin 4.

### 1. Склонируйте репозиторий

Откройте PowerShell в папке, где хотите хранить проект, и выполните команды.

```powershell
git clone https://github.com/Denis-100/TaskManager.git
cd TaskManager
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. Создайте базу в pgAdmin

1. Откройте pgAdmin и подключитесь к локальному серверу PostgreSQL под администратором, обычно `postgres`. Если сервер ещё не добавлен, выберите **Servers → Register → Server**. На вкладке **Connection** укажите `localhost`, порт `5432` и учётные данные администратора PostgreSQL.
2. В дереве сервера щёлкните правой кнопкой по **Login/Group Roles → Create → Login/Group Role**. На вкладке **General** укажите имя `taskmanager`, на вкладке **Definition** задайте пароль, а на вкладке **Privileges** включите **Can login?**. Нажмите **Save**.
3. Щёлкните правой кнопкой по **Databases → Create → Database**. Введите имя `taskmanager`, в поле **Owner** выберите роль `taskmanager` и нажмите **Save**.

### 3. Создайте таблицы и администратора приложения

В PowerShell в папке проекта задайте строку подключения. Замените `YOUR_PASSWORD` на пароль роли PostgreSQL `taskmanager`. Спецсимволы в пароле должны быть закодированы для URL. Пароль храните вне Git.

```powershell
$env:DATABASE_URL = 'postgresql+psycopg://taskmanager:YOUR_PASSWORD@localhost:5432/taskmanager'
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m backend.db.init_admin
```

Alembic создаст таблицы и ограничения. Последняя команда создаст учётную запись приложения с логином `admin` и запросит пароль от 12 символов. Повторный запуск сохраняет текущий пароль. Пароль администратора приложения и пароль роли PostgreSQL задаются отдельно.

## Запуск FastAPI в PyCharm

Откройте терминал PowerShell в корне проекта. После установки зависимостей и
применения миграций используйте ту же строку подключения `DATABASE_URL`, что и для Alembic.

```powershell
$env:DATABASE_URL = 'postgresql+psycopg://taskmanager:YOUR_PASSWORD@localhost:5432/taskmanager'
$env:JWT_SECRET = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
$env:JWT_ACCESS_TOKEN_MINUTES = '30'
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

Храните `JWT_SECRET` вне Git. Ключ должен содержать не менее 32 байт.
Срок жизни токена по умолчанию — 30 минут. При смене ключа ранее выданные токены перестают действовать.

Откройте [Swagger](http://127.0.0.1:8000/docs).

1. Создайте пользователя через `POST /auth/register` или используйте администратора, созданного на предыдущем шаге. Минимальная длина нового пароля — 12 символов.
2. Передайте логин и пароль в `POST /auth/login`. Скопируйте `access_token`, нажмите **Authorize** и вставьте токен без префикса. `GET /auth/me` вернёт ID и текущую роль.
3. Под токеном администратора назначьте пользователю роль через `PATCH /users/{user_id}` с телом `{"role":"manager"}`. С токеном руководителя создайте проект со своим ID в `manager_id`. PostgreSQL автоматически добавит руководителя в команду.
4. Для смены пароля передайте `old_password` и `new_password` в `POST /auth/change-password`, затем войдите заново. Смена пароля сразу делает предыдущие токены недействительными.

Для выхода клиент удаляет токен. В Swagger нажмите **Authorize → Logout**.
Если копия токена сохранилась, она действует до истечения срока или смены пароля.

Список задач проекта доступен по `GET /tasks?project_id=1` с Bearer-токеном и правом доступа к проекту.
Для дедлайна указывайте часовой пояс, например `2027-08-10T12:30:00+03:00`.
В PATCH пропущенное поле сохраняет текущее значение, а `null` очищает необязательное поле.

### Тесты API

Создайте в pgAdmin отдельную БД `taskmanager_test` с владельцем `taskmanager`.
Тесты применяют миграции во временных схемах внутри этой базы.

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/tests/requirements.txt
$env:TEST_DATABASE_URL = 'postgresql+psycopg://taskmanager:YOUR_PASSWORD@localhost:5432/taskmanager_test'
.\.venv\Scripts\python.exe -m pytest backend/tests
```

Без `TEST_DATABASE_URL` pytest пропустит интеграционные сценарии.

## Работа с таблицами в pgAdmin

1. В дереве откройте **Databases → taskmanager → Schemas → public → Tables**. Если таблицы не появились, щёлкните по **Tables** правой кнопкой и выберите **Refresh**.
2. Чтобы открыть данные таблицы, щёлкните по её имени правой кнопкой и выберите **View/Edit Data → All Rows**.
3. Для SQL-запросов щёлкните правой кнопкой по базе `taskmanager` и выберите **Query Tool**. Выполните запрос кнопкой **Execute**. Например, так можно проверить, что администратор приложения создан.

```sql
SELECT login, role
FROM public.users
ORDER BY login;
```

## Структура репозитория

- [backend/main.py](backend/main.py) и [backend/api/](backend/api/) — приложение FastAPI, маршруты и схемы API.
- [backend/db/](backend/db/) — модели SQLAlchemy, подключение, хеширование и инициализация администратора.
- [backend/db/migrations/](backend/db/migrations/) — миграции Alembic.
- [backend/tests/](backend/tests/) — автономные и интеграционные тесты.
- [docs/](docs/) — диаграммы и отчёты.
- [frontend/](frontend/) — каталог для будущего веб-интерфейса.
