"use strict";

const $ = (selector) => document.querySelector(selector);
const roles = { admin: "Администратор", manager: "Руководитель", user: "Участник" };
const statuses = { todo: "К выполнению", in_progress: "В работе", done: "Готово" };
const priorities = { low: "Низкий", medium: "Средний", high: "Высокий" };
const tokenKey = "taskmanager.access_token";
let user = null;
let busy = false;

function message(text, error = false) {
  const status = $("#status");
  status.textContent = text;
  status.hidden = !text;
  status.dataset.error = String(error);
}

function showLogin() {
  sessionStorage.removeItem(tokenKey);
  user = null;
  $("#session").hidden = true;
  $("#identity").textContent = "";
  $("#view").replaceChildren();
  $("#view").hidden = true;
  $("#auth").hidden = false;
}

async function api(path, { method = "GET", body, authenticated = true } = {}) {
  const headers = { Accept: "application/json" };
  const token = authenticated && sessionStorage.getItem(tokenKey);
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const requestBody = JSON.stringify(body, (_, value) => {
    if (typeof value !== "bigint") return value;
    if (!JSON.rawJSON) throw new Error("Для работы с этим ID обновите браузер.");
    return JSON.rawJSON(String(value));
  });

  let response;
  try {
    response = await fetch(path, { method, headers, body: requestBody, signal: AbortSignal.timeout(15000) });
  } catch {
    throw new Error("Сервер недоступен. Проверьте соединение и повторите действие.");
  }
  if (response.status === 401 && authenticated) {
    showLogin();
    throw new Error("Сессия истекла или стала недействительной. Войдите снова.");
  }
  if (response.status === 204) return;

  if (!response.headers.get("content-type")?.includes("application/json")) {
    throw new Error(response.ok ? "Сервер вернул неожиданный ответ." : `Ошибка HTTP ${response.status}.`);
  }
  const data = JSON.parse(await response.text(), (_, value, context) => {
    // PostgreSQL bigint can exceed the range of exact JavaScript numbers.
    if (typeof value === "number" && Number.isInteger(value) && !Number.isSafeInteger(value)) {
      if (!context?.source) throw new Error("Для работы с этим ID обновите браузер.");
      return BigInt(context.source);
    }
    return value;
  });
  if (!response.ok) {
    const detail = data?.detail;
    const explanation = Array.isArray(detail)
      ? detail.map(({ loc, msg }) => `${loc.slice(1).join(".") || "Запрос"} — ${msg}`).join("\n")
      : detail;
    throw new Error(explanation || `Ошибка HTTP ${response.status}.`);
  }
  return data;
}

async function run(action, success = "", refresh) {
  if (busy) return;
  busy = true;
  const header = $("header");
  const main = $("main");
  header.inert = main.inert = true;
  try {
    message("Загрузка…");
    await action();
    if (refresh) {
      try {
        await refresh();
      } catch (error) {
        throw new Error(`${success} Не удалось обновить страницу. ${error.message}`);
      }
    }
    message(success);
  } catch (error) {
    message(error.message, true);
  } finally {
    header.inert = main.inert = false;
    busy = false;
  }
}

function element(tag, ...children) {
  const node = document.createElement(tag);
  node.append(...children.map((child) => child instanceof Node ? child : String(child ?? "")));
  return node;
}

function button(label, action) {
  const node = element("button", label);
  node.type = "button";
  node.addEventListener("click", action);
  return node;
}

function field(label, name, attributes = {}) {
  const input = Object.assign(element("input"), { name }, attributes);
  return element("label", label, input);
}

function select(name, options, value) {
  const input = element("select");
  input.name = name;
  for (const [id, label] of options) {
    const option = element("option", label);
    option.value = String(id);
    input.append(option);
  }
  if (value !== undefined) input.value = String(value ?? "");
  return input;
}

function form(fields, label, action) {
  const node = element("form", ...fields, element("button", label));
  node.addEventListener("submit", (event) => {
    event.preventDefault();
    action(Object.fromEntries(new FormData(node)), node);
  });
  return node;
}

function details(label, ...children) {
  return element("details", element("summary", label), ...children);
}

function table(headers, rows, empty) {
  if (!rows.length) return element("p", empty);
  const headings = headers.map((header) => Object.assign(element("th", header), { scope: "col" }));
  const body = rows.map((row) => element("tr", ...row.map((cell) => element("td", cell))));
  const wrapper = element("div", element("table",
    element("thead", element("tr", ...headings)), element("tbody", ...body)));
  wrapper.className = "table-scroll";
  return wrapper;
}

function userName(person) {
  return `${person.first_name} ${person.last_name} (${person.login}, ID ${person.id})`;
}

function description(text) {
  const node = element("p", text || "Описание отсутствует.");
  node.className = "description";
  return node;
}

function id(value) {
  if (!/^[1-9][0-9]{0,18}$/.test(value) || BigInt(value) > 9223372036854775807n) {
    throw new Error("Введите положительный ID пользователя.");
  }
  const number = Number(value);
  return Number.isSafeInteger(number) ? number : BigInt(value);
}

function password(label, name, isNew) {
  return field(label, name, {
    type: "password", required: true, minLength: isNew ? 12 : 1, maxLength: 1024,
    autocomplete: isNew ? "new-password" : "current-password",
  });
}

function userForm(label, action) {
  return form([
    field("Имя", "first_name", { required: true, maxLength: 100, autocomplete: "given-name" }),
    field("Фамилия", "last_name", { required: true, maxLength: 100, autocomplete: "family-name" }),
    field("Логин", "login", { required: true, maxLength: 50, autocomplete: "username" }),
    field("Email (необязательно)", "email", { maxLength: 254, inputMode: "email", autocomplete: "email" }),
    password("Пароль (от 12 символов)", "password", true),
  ], label, (values, node) => action({ ...values, email: values.email.trim() || null }, node));
}

function showView(name, ...content) {
  $("#view").replaceChildren(...content);
  for (const tab of document.querySelectorAll("[data-view]")) {
    if (tab.dataset.view === name) tab.setAttribute("aria-current", "page");
    else tab.removeAttribute("aria-current");
  }
}

async function startSession() {
  user = await api("/auth/me");
  $("#identity").textContent = `${userName(user)} · ${roles[user.role]}`;
  $('[data-view="users"]').hidden = user.role !== "admin";
  $("#auth").hidden = true;
  $("#session").hidden = false;
  $("#view").hidden = false;
  await showProjects();
}

function showProfile() {
  const changePassword = form([
    password("Текущий пароль", "old_password", false),
    password("Новый пароль (от 12 символов)", "new_password", true),
  ], "Изменить пароль", (body, node) => run(async () => {
    await api("/auth/change-password", { method: "POST", body });
    node.reset();
    showLogin();
  }, "Пароль изменён. Войдите с новым паролем."));
  showView("profile", element("h2", "Профиль"), element("h3", "Смена пароля"), changePassword);
}

async function showUsers() {
  const users = await api("/users");
  const addUser = userForm("Создать пользователя", (body, node) => run(async () => {
    await api("/users", { method: "POST", body });
    node.reset();
  }, "Пользователь создан.", showUsers));

  const rows = users.map((person) => {
    const ownAccount = person.id === user.id;
    const role = ownAccount ? roles[person.role] : form([
      element("label", "Роль", select("role", Object.entries(roles), person.role)),
    ], "Сохранить роль", (body) => run(
      () => api(`/users/${person.id}`, { method: "PATCH", body }),
      "Роль сохранена.", showUsers,
    ));

    const remove = button("Удалить", () => {
      if (!confirm(`Удалить пользователя ${person.login}?`)) return;
      run(async () => {
        await api(`/users/${person.id}`, { method: "DELETE" });
        if (ownAccount) showLogin();
      }, "Пользователь удалён.", ownAccount ? undefined : showUsers);
    });
    return [userName(person), person.email ?? "—", role, remove];
  });

  showView("users", element("h2", "Пользователи"), details("Создать пользователя", addUser),
    table(["Пользователь", "Email", "Роль", "Действия"], rows, "Пользователей пока нет."));
}

function projectForm(project, users) {
  const editing = Boolean(project);
  const fields = [
    field("Название", "name", { required: true, maxLength: 200, value: project?.name ?? "" }),
    element("label", "Описание", Object.assign(element("textarea"), {
      name: "description", value: project?.description ?? "",
    })),
  ];
  if (user.role === "admin") {
    const options = users.filter((person) => person.role !== "user")
      .map((person) => [person.id, userName(person)]);
    fields.push(element("label", "Руководитель", select("manager_id", options, project?.manager_id ?? user.id)));
  }
  return form(fields, editing ? "Сохранить проект" : "Создать проект", (values) => {
    let savedId;
    run(async () => {
      const body = { name: values.name, description: values.description || null };
      if (user.role === "admin") body.manager_id = id(values.manager_id);
      else if (!editing) body.manager_id = user.id;
      const saved = await api(editing ? `/projects/${project.id}` : "/projects", {
        method: editing ? "PATCH" : "POST", body,
      });
      savedId = saved.id;
    }, editing ? "Проект сохранён." : "Проект создан.", () => showProjects(savedId));
  });
}

function projectMembers(project, members, users, nameOf) {
  const path = `/projects/${project.id}/members`;
  const available = users.filter((person) => !members.some((member) => member.user_id === person.id));
  const refresh = () => showProjects(project.id);
  const add = form([
    user.role === "admin"
      ? element("label", "Пользователь", select("user_id", available.map((person) => [person.id, userName(person)])))
      : field("ID пользователя (из его профиля)", "user_id", { inputMode: "numeric", required: true, maxLength: 19 }),
  ], "Добавить участника", (values) => run(
    () => api(path, { method: "POST", body: { user_id: id(values.user_id.trim()) } }),
    "Участник добавлен.", refresh,
  ));
  const rows = members.map(({ user_id }) => {
    const action = user_id === project.manager_id ? "Руководитель" : button("Исключить", () => {
      if (!confirm(`Исключить участника ${nameOf(user_id)} из проекта?`)) return;
      run(() => api(`${path}/${user_id}`, { method: "DELETE" }), "Участник исключён.", refresh);
    });
    return [nameOf(user_id), action];
  });
  return [
    element("h3", "Участники"),
    user.role === "admin" && !available.length ? element("p", "Все пользователи уже в проекте.") : add,
    table(["Участник", "Действия"], rows, "Участников пока нет."),
  ];
}

function localDateTime(value) {
  if (!value) return "";
  const time = new Date(value);
  return new Date(time.getTime() - time.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

function taskForm(project, task, assignees) {
  const deadline = localDateTime(task?.deadline);
  return form([
    field("Название задачи", "title", { required: true, maxLength: 200, value: task?.title ?? "" }),
    element("label", "Описание", Object.assign(element("textarea"), {
      name: "description", value: task?.description ?? "",
    })),
    element("label", "Исполнитель", select("assigned_to_id", assignees, task?.assigned_to_id)),
    element("label", "Статус", select("status", Object.entries(statuses), task?.status ?? "todo")),
    element("label", "Приоритет", select("priority", Object.entries(priorities), task?.priority ?? "medium")),
    field("Дедлайн (местное время)", "deadline", { type: "datetime-local", value: deadline }),
  ], task ? "Сохранить задачу" : "Создать задачу", (values) => {
    run(async () => {
      const body = {
        title: values.title, description: values.description || null,
        assigned_to_id: values.assigned_to_id ? id(values.assigned_to_id) : null,
        status: values.status, priority: values.priority,
      };
      if (!task) body.project_id = project.id;
      if (values.deadline !== deadline) {
        const time = values.deadline && new Date(values.deadline);
        if (time && localDateTime(time) !== values.deadline) {
          throw new Error("Выберите существующее местное время для дедлайна.");
        }
        body.deadline = time ? time.toISOString() : null;
      }
      await api(task ? `/tasks/${task.id}` : "/tasks", { method: task ? "PATCH" : "POST", body });
    }, task ? "Задача сохранена." : "Задача создана.", () => showProjects(project.id));
  });
}

function projectTasks(project, tasks, manage, members, nameOf) {
  const refresh = () => showProjects(project.id);
  const assignees = [["", "Без исполнителя"], ...members.map(({ user_id }) => [user_id, nameOf(user_id)])];
  const rows = tasks.map((task) => {
    const path = `/tasks/${task.id}`;
    let actions = "—";
    if (manage) {
      const remove = button("Удалить задачу", () => {
        if (!confirm(`Удалить задачу «${task.title}»?`)) return;
        run(() => api(path, { method: "DELETE" }), "Задача удалена.", refresh);
      });
      actions = details("Редактировать задачу", taskForm(project, task, assignees), remove);
    } else if (task.assigned_to_id === user.id) {
      actions = form([
        element("label", "Статус", select("status", Object.entries(statuses), task.status)),
      ], "Сохранить статус", (body) => run(
        () => api(path, { method: "PATCH", body }), "Статус сохранён.", refresh,
      ));
    }
    return [element("div", element("strong", task.title), task.description ? description(task.description) : ""),
      nameOf(task.assigned_to_id), statuses[task.status], priorities[task.priority],
      task.deadline ? new Date(task.deadline).toLocaleString("ru-RU") : "—", actions];
  });
  const content = [element("h3", "Задачи")];
  if (manage) content.push(details("Новая задача", taskForm(project, null, assignees)));
  content.push(table(["Задача", "Исполнитель", "Статус", "Приоритет", "Дедлайн", "Действия"],
    rows, "В проекте пока нет задач."));
  return content;
}

async function showProjects(projectId) {
  const [projects, users] = await Promise.all([
    api("/projects"), user.role === "admin" ? api("/users") : [],
  ]);
  const project = projects.find(({ id }) => id === projectId) ?? projects[0];
  const content = [element("h2", "Проекты")];
  if (user.role === "admin" || user.role === "manager") {
    content.push(details("Новый проект", projectForm(null, users)));
  }
  if (!project) {
    showView("projects", ...content, element("p", "Доступных проектов пока нет."));
    return;
  }

  const manage = user.role === "admin" || (user.role === "manager" && project.manager_id === user.id);
  const [tasks, members] = await Promise.all([
    api(`/tasks?project_id=${project.id}`),
    manage ? api(`/projects/${project.id}/members`) : [],
  ]);

  const picker = select("project", projects.map(({ id, name }) => [id, `${name} (ID ${id})`]), project.id);
  picker.addEventListener("change", () => {
    const selected = id(picker.value);
    picker.value = String(project.id);
    run(() => showProjects(selected));
  });
  const nameOf = (id) => {
    if (id === null) return "—";
    const person = id === user.id ? user : users.find((person) => person.id === id);
    return person ? userName(person) : `ID ${id}`;
  };
  content.push(element("label", "Проект ", picker), element("h3", project.name),
    element("p", `Руководитель: ${nameOf(project.manager_id)}`), description(project.description));
  if (manage) {
    content.push(details("Редактировать проект", projectForm(project, users)),
      ...projectMembers(project, members, users, nameOf));
  }
  content.push(...projectTasks(project, tasks, manage, members, nameOf));
  showView("projects", ...content);
}

$("#registration").append(userForm("Зарегистрироваться", (body, node) => run(async () => {
  await api("/auth/register", { method: "POST", body, authenticated: false });
  node.reset();
  $("#auth details").open = false;
  $("#login").elements.login.value = body.login.trim();
}, "Регистрация завершена. Войдите с указанным паролем.")));

$("#login").addEventListener("submit", (event) => {
  event.preventDefault();
  const login = event.currentTarget;
  const body = Object.fromEntries(new FormData(login));
  run(async () => {
    const data = await api("/auth/login", { method: "POST", body, authenticated: false });
    login.reset();
    sessionStorage.setItem(tokenKey, data.access_token);
    await startSession();
  });
});

const views = { projects: showProjects, users: showUsers, profile: showProfile };
for (const tab of document.querySelectorAll("[data-view]")) {
  tab.addEventListener("click", () => run(views[tab.dataset.view]));
}
$("#logout").addEventListener("click", () => {
  showLogin();
  message("Вы вышли из аккаунта.");
});

if (sessionStorage.getItem(tokenKey)) {
  $("#auth").hidden = false;
  run(startSession);
} else {
  showLogin();
}
