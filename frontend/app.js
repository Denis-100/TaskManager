"use strict";

const $ = (selector) => document.querySelector(selector);
const roles = { admin: "Администратор", manager: "Руководитель", user: "Участник" };
const statuses = { todo: "К выполнению", in_progress: "В работе", done: "Готово" };
const priorities = { low: "Низкий", medium: "Средний", high: "Высокий" };
const tokenKey = "taskmanager.access_token";
let user = null;
let busy = false;
let taskFilters = {};

function message(text, error = false) {
  const status = $("#status");
  status.textContent = text;
  status.hidden = !text;
  status.dataset.error = String(error);
}

function showLogin() {
  sessionStorage.removeItem(tokenKey);
  user = null;
  taskFilters = {};
  $("#session").hidden = true;
  $("#identity").textContent = "";
  $("#view").replaceChildren();
  $("#view").hidden = true;
  $("#auth").hidden = false;
}

async function api(path, { method = "GET", body, authenticated = true } = {}) {
  const headers = {};
  const token = authenticated && sessionStorage.getItem(tokenKey);
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";

  // Preserve PostgreSQL bigint IDs beyond JavaScript's safe integer range.
  const requestBody = JSON.stringify(body, (_, value) =>
    typeof value === "bigint" ? JSON.rawJSON(String(value)) : value);
  const response = await fetch(path, { method, headers, body: requestBody })
    .catch(() => { throw new Error("Сервер недоступен. Повторите действие."); });

  if (response.status === 401 && authenticated) {
    showLogin();
    throw new Error("Сессия истекла. Войдите снова.");
  }
  if (response.status === 204) return;

  const data = response.headers.get("content-type")?.includes("application/json")
    ? JSON.parse(await response.text(), (_, value, context) =>
      Number.isInteger(value) && !Number.isSafeInteger(value) ? BigInt(context.source) : value)
    : null;
  if (!response.ok) {
    const detail = data?.detail;
    const explanation = Array.isArray(detail)
      ? detail.map(({ loc, msg }) => `${loc.slice(1).join(".") || "Запрос"} — ${msg}`).join("\n")
      : detail;
    const translated = {
      "This email is already in use.": "Этот email уже используется.",
      "Incorrect current password.": "Неверный текущий пароль.",
      "The database is busy. Try again.": "База занята. Повторите попытку.",
      "The last administrator cannot be deleted.": "Нельзя удалить последнего администратора.",
      "Reassign the user's projects before deleting the user.": "Сначала передайте проекты этого пользователя другому руководителю.",
      "The new project manager must have the manager role.": "Выберите пользователя с ролью руководителя.",
      "Reassign the user's projects before removing their manager role.": "Сначала передайте проекты пользователя, затем измените его роль.",
      "Project management access required.": "У вас нет права управлять этим проектом.",
      "The assignee must be a member of the project.": "Исполнитель должен быть участником проекта.",
    };
    throw new Error(translated[explanation] || explanation || `Ошибка HTTP ${response.status}.`);
  }
  if (data === null) throw new Error("Сервер вернул неожиданный ответ.");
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
    if (refresh) await refresh();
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

function button(label, action, className = "") {
  const node = element("button", label);
  node.type = "button";
  node.className = className;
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
  const submit = Object.assign(element("button", label), { type: "submit" });
  const node = element("form", ...fields, submit);
  node.addEventListener("submit", (event) => {
    event.preventDefault();
    action(Object.fromEntries(new FormData(node)), node);
  });
  return node;
}

function details(label, ...children) {
  return element("details", element("summary", label), ...children);
}

function panel(...children) {
  return Object.assign(element("section", ...children), { className: "panel" });
}

function sectionHeader(title, action) {
  const header = Object.assign(element("div", element("h3", title)), { className: "section-header" });
  if (action) header.append(action);
  return header;
}

function pageIntro(eyebrow, title, subtitle) {
  return Object.assign(element("section",
    Object.assign(element("span", eyebrow), { className: "page-eyebrow" }),
    element("h2", title),
    element("p", subtitle)
  ), { className: "page-intro" });
}

function statCard(label, value, note, symbol, tone = "blue") {
  return Object.assign(element("article",
    Object.assign(element("span", symbol), { className: "stat-icon" }),
    Object.assign(element("div",
      Object.assign(element("p", label), { className: "stat-label" }),
      Object.assign(element("strong", String(value)), { className: "stat-value" }),
      Object.assign(element("small", note), { className: "stat-note" })
    ), { className: "stat-copy" })
  ), { className: `stat-card ${tone}` });
}

function table(label, headers, rows, empty) {
  if (!rows.length) return Object.assign(element("p", empty), { className: "empty" });

  const withRole = (role, node) => {
    node.setAttribute("role", role);
    return node;
  };
  const headings = headers.map((header) =>
    withRole("columnheader", Object.assign(element("th", header), { scope: "col" })));
  const body = rows.map((row) => withRole("row", element("tr", ...row.map((cell, index) => {
    const mobileLabel = Object.assign(element("span", headers[index]), { className: "cell-label" });
    mobileLabel.setAttribute("aria-hidden", "true");
    return withRole("cell", element("td", mobileLabel, element("div", cell)));
  }))));
  const grid = withRole("table", element("table",
    withRole("rowgroup", element("thead", withRole("row", element("tr", ...headings)))),
    withRole("rowgroup", element("tbody", ...body))));
  const wrapper = Object.assign(element("div", grid), { className: "table-scroll", tabIndex: 0 });
  wrapper.setAttribute("role", "region");
  wrapper.setAttribute("aria-label", label);
  return wrapper;
}

function badge(text, variant) {
  return Object.assign(element("span", text), { className: `badge ${variant}` });
}

function userName(person) {
  return `${person.first_name} ${person.last_name} (@${person.login})`;
}

function userPicker(label, name, people, { value = "", empty, filterRole = false } = {}) {
  const search = field("Поиск по ФИО или логину", "search", { type: "search" });
  const input = search.querySelector("input");
  input.removeAttribute("name");
  const role = filterRole ? select("", [["", "Все роли"], ...Object.entries(roles)]) : null;
  const picker = select(name, []);
  picker.required = empty === undefined;

  function update(selected) {
    const terms = input.value.toLocaleLowerCase().trim().split(/\s+/);
    const matches = people.filter((person) =>
      (!role?.value || person.role === role.value) &&
      terms.every((term) => userName(person).toLocaleLowerCase().includes(term)));
    // Keep an existing assignee selected while the user searches for a replacement.
    const current = empty && selected && people.find((person) => String(person.id) === selected);
    if (current && !matches.includes(current)) matches.unshift(current);
    const options = [["", empty ?? (matches.length ? "Выберите пользователя" : "Нет подходящих пользователей")],
      ...matches.map((person) => [person.id, userName(person)])];
    picker.replaceChildren(...select(name, options).children);
    picker.value = selected;
    if (picker.selectedIndex < 0) picker.value = "";
  }

  update(String(value ?? ""));
  input.addEventListener("input", () => update(picker.value));
  role?.addEventListener("change", () => update(picker.value));
  const controls = [search];
  if (role) controls.push(element("label", "Роль", role));
  return Object.assign(element("div", ...controls, element("label", label, picker)), { className: "user-picker" });
}

function description(text) {
  const node = element("p", text || "Описание отсутствует.");
  node.className = "description";
  return node;
}

function id(value) {
  if (!/^[1-9][0-9]{0,18}$/.test(value) || BigInt(value) > 9223372036854775807n) {
    throw new Error("Выберите значение из списка.");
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

function userForm(label, action, person) {
  const fields = [
    field("Имя", "first_name", { required: true, maxLength: 100, value: person?.first_name ?? "" }),
    field("Фамилия", "last_name", { required: true, maxLength: 100, value: person?.last_name ?? "" }),
    field("Логин", "login", { required: true, maxLength: 50, value: person?.login ?? "" }),
    field("Email (необязательно)", "email", { maxLength: 254, inputMode: "email", value: person?.email ?? "" }),
  ];
  if (!person) {
    fields.push(password("Пароль (от 12 символов)", "password", true));
  } else if (person.role !== "admin") {
    fields.push(element("label", "Роль", select("role", [
      ["user", roles.user], ["manager", roles.manager],
    ], person.role)));
  }
  return form(fields, label, (values, node) => action({ ...values, email: values.email.trim() || null }, node));
}

function showView(name, ...content) {
  $("#view").replaceChildren(...content);
  for (const tab of document.querySelectorAll("[data-view]")) {
    if (tab.dataset.view === name) tab.setAttribute("aria-current", "page");
    else tab.removeAttribute("aria-current");
  }
}

function showIdentity() {
  const identity = $("#identity");
  const fullName = userName(user);
  const label = `${fullName} · ${roles[user.role]}`;
  identity.textContent = label;
  identity.title = label;
  identity.setAttribute("aria-label", label);
}

async function startSession() {
  user = await api("/auth/me");
  showIdentity();
  $('[data-view="users"]').hidden = user.role !== "admin";
  $("#auth").hidden = true;
  $("#session").hidden = false;
  $("#view").hidden = false;
  await showProjects();
}

function showProfile() {
  const update = form([
    field("Имя", "first_name", { required: true, maxLength: 100, value: user.first_name }),
    field("Фамилия", "last_name", { required: true, maxLength: 100, value: user.last_name }),
    field("Email (необязательно)", "email", { maxLength: 254, inputMode: "email", value: user.email ?? "" }),
  ], "Сохранить профиль", (values) => run(async () => {
    user = await api("/auth/me", { method: "PATCH", body: { ...values, email: values.email.trim() || null } });
    showIdentity();
    showProfile();
  }, "Профиль сохранён."));
  const confirmBox = Object.assign(element("div",
    element("strong", "Подтвердите удаление аккаунта"),
    element("p", "Ваш аккаунт и связанные с ним данные будут удалены."),
  ), { className: "delete-confirmation", hidden: true });
  confirmBox.setAttribute("role", "group");
  confirmBox.setAttribute("aria-label", "Подтверждение удаления аккаунта");

  const remove = button("Удалить аккаунт", () => {
    confirmBox.hidden = false;
    remove.hidden = true;
  }, "danger");

  const confirmRemove = button("Да, удалить аккаунт", () => run(async () => {
    await api("/auth/me", { method: "DELETE" });
    showLogin();
  }, "Аккаунт удалён."), "danger delete-confirm");
  const cancelRemove = button("Отмена", () => {
    confirmBox.hidden = true;
    remove.hidden = false;
  });
  confirmBox.append(element("div", confirmRemove, cancelRemove));

  const changePassword = form([
    password("Текущий пароль", "old_password", false),
    password("Новый пароль (от 12 символов)", "new_password", true),
  ], "Изменить пароль", (body, node) => run(async () => {
    await api("/auth/change-password", { method: "POST", body });
    node.reset();
    showLogin();
  }, "Пароль изменён. Войдите с новым паролем."));
  showView("profile",
    pageIntro("ВАШ АККАУНТ", "Профиль", "Управляйте личными данными и безопасностью аккаунта."),
    panel(element("h3", "Личные данные"), update),
    panel(details("Смена пароля", changePassword),
      element("div", element("h3", "Удаление аккаунта"), remove, confirmBox)));
}

function databaseCleanup() {
  const confirmForm = form([
    element("p", "Все проекты, задачи, участники и другие аккаунты будут удалены безвозвратно. Ваш аккаунт сохранится."),
    password("Текущий пароль администратора", "password", false),
  ], "Подтвердить очистку", (body, node) => run(async () => {
    node.reset();
    await api("/users/clear-database", { method: "POST", body });
  }, "База данных очищена.", showUsers));

  const open = button("Очистить базу данных", () => {
    confirmForm.hidden = false;
    open.hidden = true;
    confirmForm.elements.password.focus();
  }, "danger");
  const cancel = button("Отмена", () => {
    confirmForm.reset();
    confirmForm.hidden = true;
    open.hidden = false;
    open.focus();
  });
  const submit = confirmForm.querySelector('button[type="submit"]');
  submit.classList.add("danger");
  confirmForm.append(Object.assign(element("div", submit, cancel), { className: "form-actions" }));
  confirmForm.hidden = true;
  return panel(element("h3", "Обслуживание базы данных"), open, confirmForm);
}

async function showUsers() {
  const users = await api("/users");
  const addUser = userForm("Создать пользователя", (body, node) => run(async () => {
    await api("/users", { method: "POST", body });
    node.reset();
  }, "Пользователь создан.", showUsers));

  const rows = users.map((person) => {
    const path = `/users/${person.id}`;
    const edit = userForm("Сохранить", (body) => run(async () => {
      const updated = await api(path, { method: "PATCH", body });
      if (updated.id === user.id) {
        user = updated;
        showIdentity();
      }
    }, "Пользователь сохранён.", showUsers), person);
    const remove = button("Удалить пользователя", () => {
      if (!confirm(`Удалить пользователя ${person.login}?`)) return;
      run(async () => {
        await api(path, { method: "DELETE" });
        if (person.id === user.id) showLogin();
        else await showUsers();
      }, "Пользователь удалён.");
    }, "danger");
    const actions = details("Изменить", edit, remove);
    actions.name = "user-actions";
    return [userName(person), person.email ?? "—", roles[person.role], actions];
  });

  const create = details("Создать пользователя", addUser);
  create.className = "primary-action";
  showView("users",
    pageIntro("КОМАНДА", "Пользователи", "Управляйте участниками и их доступом к рабочему пространству."),
    panel(sectionHeader("Список пользователей", create),
      table("Список пользователей", ["Пользователь", "Email", "Роль", "Действия"],
        rows, "Пользователей пока нет.")),
    databaseCleanup());
}

function projectForm(project, users) {
  const editing = Boolean(project);
  const fields = [
    field("Название", "name", { required: true, maxLength: 200, value: project?.name ?? "" }),
    element("label", "Описание", Object.assign(element("textarea"), {
      name: "description", value: project?.description ?? "",
    })),
  ];
  if (!editing && user.role === "admin") {
    fields.push(userPicker("Руководитель", "manager_id",
      users.filter((person) => person.role !== "user"), { value: user.id }));
  }
  return form(fields, editing ? "Сохранить проект" : "Создать проект", (values) => {
    run(async () => {
      const body = { name: values.name, description: values.description || null };
      if (!editing) body.manager_id = user.role === "admin" ? id(values.manager_id) : user.id;
      const saved = await api(editing ? `/projects/${project.id}` : "/projects", {
        method: editing ? "PATCH" : "POST", body,
      });
      await showProjects(saved.id);
    }, editing ? "Проект сохранён." : "Проект создан.");
  });
}

function transferProject(project, users) {
  const managers = users.filter((person) => person.role === "manager" && person.id !== project.manager_id);
  if (!managers.length) return details("Передача проекта", element("p", "Других руководителей пока нет."));
  const picker = userPicker("Новый руководитель", "manager_id", managers);
  return details("Передача проекта", form([picker], "Передать проект", (values) => {
    const manager = managers.find((person) => String(person.id) === values.manager_id);
    if (!manager || !confirm(`Передать проект «${project.name}» пользователю ${userName(manager)}?`)) return;
    run(() => api(`/projects/${project.id}`, { method: "PATCH", body: { manager_id: manager.id } }),
      "Проект передан.", () => showProjects(project.id));
  }));
}

function projectMembers(project, members, users, manage) {
  const path = `/projects/${project.id}/members`;
  const available = users.filter((person) => !members.some((member) => member.user_id === person.id));
  const refresh = () => showProjects(project.id);
  const rows = members.map(({ user_id, user: person }) => {
    let action = user_id === project.manager_id ? "Руководит проектом" : "—";
    if (manage && user_id !== project.manager_id) {
      action = button("Исключить", () => {
        if (!confirm(`Исключить ${userName(person)} из проекта?`)) return;
        run(() => api(`${path}/${user_id}`, { method: "DELETE" }), "Участник исключён.", refresh);
      }, "danger");
    }
    return [userName(person), roles[person.role], action];
  });
  let addMember;
  if (manage && available.length) {
    addMember = details("Добавить участника", form([
      userPicker("Пользователь", "user_id", available, { filterRole: true }),
    ], "Добавить участника", (values) => run(
      () => api(path, { method: "POST", body: { user_id: id(values.user_id) } }),
      "Участник добавлен.", refresh,
    )));
  }
  return panel(sectionHeader("Участники", addMember),
    table("Участники проекта", ["Участник", "Роль", "Действия"], rows, "Участников пока нет."));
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
    userPicker("Исполнитель", "assigned_to_id", assignees, { value: task?.assigned_to_id, empty: "Без исполнителя" }),
    element("label", "Статус", select("status", Object.entries(statuses), task?.status ?? "todo")),
    element("label", "Приоритет", select("priority", Object.entries(priorities), task?.priority ?? "medium")),
    field("Дедлайн", "deadline", { type: "datetime-local", value: deadline }),
  ], task ? "Сохранить задачу" : "Создать задачу", (values) => {
    run(async () => {
      const body = {
        title: values.title, description: values.description || null,
        assigned_to_id: values.assigned_to_id ? id(values.assigned_to_id) : null,
        status: values.status, priority: values.priority,
      };
      if (!task) body.project_id = project.id;
      if (values.deadline !== deadline) {
        body.deadline = values.deadline ? new Date(values.deadline).toISOString() : null;
      }
      await api(task ? `/tasks/${task.id}` : "/tasks", { method: task ? "PATCH" : "POST", body });
    }, task ? "Задача сохранена." : "Задача создана.", () => showProjects(project.id));
  });
}

function projectTasks(project, tasks, manage, members, nameOf) {
  const refresh = () => showProjects(project.id);
  const assignees = members.map(({ user: person }) => person);
  if (taskFilters.projectId !== project.id) taskFilters = { projectId: project.id };

  const filterStatus = select("filter_status", [["", "Все статусы"], ...Object.entries(statuses)], taskFilters.status);
  const filterPriority = select("filter_priority", [["", "Все приоритеты"], ...Object.entries(priorities)], taskFilters.priority);
  const filterAssignee = select("filter_assignee", [
    ["", "Все исполнители"], ["none", "Без исполнителя"], ...assignees.map((person) => [person.id, userName(person)]),
  ], taskFilters.assignee);
  if (filterAssignee.selectedIndex < 0) filterAssignee.value = "";

  const addTask = manage ? details("Новая задача", taskForm(project, null, assignees)) : undefined;
  if (addTask) addTask.className = "primary-action";

  const filters = Object.assign(element("div",
    element("label", "Статус", filterStatus),
    element("label", "Приоритет", filterPriority),
    element("label", "Исполнитель", filterAssignee)), { className: "filters" });

  const list = Object.assign(element("div"), { className: "task-list" });

  function taskCard(task) {
    const path = `/tasks/${task.id}`;
    const card = Object.assign(element("article"), { className: "task-card" });

    const titleButton = button(task.title, () => {
      const willOpen = descriptionNode.hidden;
      descriptionNode.hidden = !willOpen;
      titleButton.setAttribute("aria-expanded", String(willOpen));
      card.classList.toggle("description-open", willOpen);
    }, "task-title-toggle");
    titleButton.setAttribute("aria-expanded", "false");

    const descriptionNode = Object.assign(
      description(task.description || "Описание отсутствует."),
      { hidden: true, className: "description task-description", tabIndex: 0 }
    );
    descriptionNode.setAttribute("aria-label", "Описание задачи");

    const titleBlock = Object.assign(element("div", titleButton, descriptionNode), { className: "task-title-block" });
    const assignee = Object.assign(element("div",
      element("span", "Исполнитель"), element("strong", nameOf(task.assigned_to_id))
    ), { className: "task-field task-assignee" });
    const statusField = Object.assign(element("div",
      element("span", "Статус"), badge(statuses[task.status], task.status)
    ), { className: "task-field" });
    const priorityField = Object.assign(element("div",
      element("span", "Приоритет"), badge(priorities[task.priority], task.priority)
    ), { className: "task-field" });
    const deadlineField = Object.assign(element("div",
      element("span", "Дедлайн"),
      element("strong", task.deadline ? new Date(task.deadline).toLocaleString("ru-RU", { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }) : "—")
    ), { className: "task-field task-deadline" });

    const fields = Object.assign(element("div", titleBlock, assignee, statusField, priorityField, deadlineField), {
      className: "task-card-main",
    });
    const content = Object.assign(element("div", fields), { className: "task-card-content" });

    const actions = Object.assign(element("div"), { className: "task-card-actions" });
    if (manage || task.assigned_to_id === user.id) {
      const quickStatus = form([
        element("label", "Новый статус", select("status", Object.entries(statuses), task.status)),
      ], "Сохранить статус", (body) => run(
        () => api(path, { method: "PATCH", body }), "Статус сохранён.", refresh,
      ));
      quickStatus.className = "task-status-form";
      const statusAction = details("Сменить статус", quickStatus);
      statusAction.className = "task-action task-status-action";
      actions.append(statusAction);
    }

    if (manage) {
      const editPanel = Object.assign(element("div"), { className: "task-edit-panel", hidden: true });
      const editForm = taskForm(project, task, assignees);
      editForm.className = "task-edit-form";
      const submit = editForm.querySelector('button[type="submit"]');
      const cancel = button("Отмена", () => {
        editPanel.hidden = true;
        editButton.setAttribute("aria-expanded", "false");
      }, "task-edit-cancel");
      const remove = button("Удалить задачу", () => {
        if (!confirm(`Удалить задачу «${task.title}»?`)) return;
        run(() => api(path, { method: "DELETE" }), "Задача удалена.", refresh);
      }, "danger task-remove-button");
      const formActions = Object.assign(element("div", submit, cancel, remove), { className: "task-edit-form-actions" });
      editForm.append(formActions);
      editPanel.append(editForm);
      const editButton = button("Редактировать задачу", () => {
        const opening = editPanel.hidden;
        editPanel.hidden = !opening;
        editButton.setAttribute("aria-expanded", String(opening));
      }, "task-edit-trigger");
      editButton.setAttribute("aria-expanded", "false");
      actions.append(editButton);
      content.append(editPanel);
    }

    card.append(content, actions);
    return card;
  }

  function renderTasks() {
    taskFilters = {
      projectId: project.id,
      status: filterStatus.value,
      priority: filterPriority.value,
      assignee: filterAssignee.value,
    };
    const filtered = tasks.filter((task) =>
      (!taskFilters.status || task.status === taskFilters.status) &&
      (!taskFilters.priority || task.priority === taskFilters.priority) &&
      (!taskFilters.assignee || String(task.assigned_to_id ?? "none") === taskFilters.assignee)
    );
    if (!filtered.length) {
      list.replaceChildren(Object.assign(element("p",
        tasks.length ? "Нет задач, подходящих под фильтры." : "В проекте пока нет задач."
      ), { className: "empty" }));
      return;
    }
    list.replaceChildren(...filtered.map(taskCard));
  }

  filters.addEventListener("change", renderTasks);
  renderTasks();
  return panel(sectionHeader("Задачи", addTask), filters, list);
}

async function showProjects(projectId) {
  const [projects, users] = await Promise.all([
    api("/projects"), user.role === "admin" || user.role === "manager" ? api("/users/directory") : [],
  ]);
  const project = projects.find(({ id }) => id === projectId) ?? projects[0];
  const content = [pageIntro("РАБОЧЕЕ ПРОСТРАНСТВО", "Ваши проекты", "Все задачи и команда — в одном удобном месте.")];
  const projectControls = [];
  if (user.role === "admin" || user.role === "manager") {
    const addProject = details("Новый проект", projectForm(null, users));
    addProject.className = "primary-action";
    projectControls.push(addProject);
  }
  if (!project) {
    showView("projects", ...content,
      panel(...projectControls, element("div",
        Object.assign(element("span", "✦"), { className: "empty-illustration" }),
        element("h3", "Пока нет проектов"),
        element("p", "Создайте первый проект, чтобы начать работу с задачами.")
      )));
    return;
  }

  const manage = user.role === "admin" || (user.role === "manager" && project.manager_id === user.id);
  const [tasks, members] = await Promise.all([
    api(`/tasks?project_id=${project.id}`),
    api(`/projects/${project.id}/members`),
  ]);

  const picker = select("project", projects.map(({ id, name }) => [id, name]), project.id);
  picker.addEventListener("change", () => {
    const selected = id(picker.value);
    run(() => showProjects(selected));
  });
  const memberById = new Map(members.map(({ user_id, user: person }) => [user_id, person]));
  const nameOf = (id) => {
    if (id === null) return "Без исполнителя";
    const person = memberById.get(id);
    return person ? userName(person) : "Недоступен";
  };
  const completed = tasks.filter((task) => task.status === "done").length;
  const inProgress = tasks.filter((task) => task.status === "in_progress").length;
  const pending = tasks.filter((task) => task.status === "todo").length;
  const stats = Object.assign(element("div",
    statCard("Всего задач", tasks.length, "В выбранном проекте", "▤", "blue"),
    statCard("В работе", inProgress, "Активные задачи", "◷", "violet"),
    statCard("Готово", completed, "Завершённые задачи", "✓", "green"),
    statCard("Ожидают", pending, "Нужно начать", "○", "amber")
  ), { className: "stats-grid" });
  const projectPicker = Object.assign(element("label", "Выбранный проект", picker), { className: "project-picker" });
  projectControls.unshift(projectPicker);
  const controls = Object.assign(element("div", ...projectControls), { className: "project-controls" });
  const projectPanel = panel(controls, element("h3", project.name),
    element("p", `Руководитель: ${nameOf(project.manager_id)}`), description(project.description));
  if (manage) {
    const remove = button("Удалить проект", () => {
      if (!confirm(`Удалить проект «${project.name}» и его задачи?`)) return;
      run(() => api(`/projects/${project.id}`, { method: "DELETE" }), "Проект удалён.", showProjects);
    }, "danger");
    const edit = details("Редактировать проект", projectForm(project, users), remove);
    const transfer = transferProject(project, users);
    edit.name = transfer.name = "project-actions";
    projectPanel.append(edit, transfer);
  }
  showView("projects", ...content, stats, projectPanel,
    projectTasks(project, tasks, manage, members, nameOf),
    projectMembers(project, members, users, manage));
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
