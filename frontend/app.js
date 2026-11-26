"use strict";

const errorMessages = {
  "Invalid login or password.": "Неверный логин или пароль.",
  "The database is busy. Try again.": "База занята. Повторите попытку.",
  "This email is already in use.": "Этот email уже используется.",
  "Incorrect current password.": "Неверный текущий пароль.",
  "The main administrator cannot be deleted.": "Главного администратора нельзя удалить.",
  "Edit the main administrator through their own profile.": "Данные главного администратора можно изменить только в его профиле.",
  "Only the main administrator can manage other administrators.": "Другими администраторами может управлять только главный администратор.",
  "Only the main administrator can clear the database.": "Базу может очистить только главный администратор.",
  "Reassign the user's projects before deleting the user.": "Сначала передайте проекты этого пользователя другому руководителю.",
  "The new project manager must have the manager role.": "Выберите пользователя с ролью руководителя.",
  "Reassign the user's projects before removing their manager role.": "Сначала передайте проекты пользователя, затем измените его роль.",
  "Project management access required.": "У вас нет права управлять этим проектом.",
  "The assignee must be a member of the project.": "Исполнитель должен быть участником проекта.",
};

const roles = { admin: "Администратор", manager: "Руководитель", user: "Участник" };
const tokenKey = "taskmanager.access_token";
const loginForm = document.getElementById("login");
const registrationForm = document.getElementById("registration");
const profileForm = document.getElementById("profile");
const passwordForm = document.getElementById("change-password");
const createUserForm = document.getElementById("create-user");
const cleanupForm = document.getElementById("cleanup");
const openCleanupButton = document.getElementById("open-cleanup");
const tabs = document.querySelectorAll("#session button[data-view]");
const deleteAccountButton = document.getElementById("delete-account");
let user = null;
const main = document.querySelector("main");
const header = document.querySelector("header");

const actionDialog = document.getElementById("action-dialog");
const confirmDialog = document.getElementById("confirm-dialog");
const dialogContent = document.getElementById("dialog-content");
const dialogError = document.getElementById("dialog-error");
const mobileMenu = document.getElementById("mobile-menu");
const session = document.getElementById("session");
let dialogFields = [];
let dialogOpener;

function setMobileMenu(open) {
  mobileMenu.setAttribute("aria-expanded", String(open));
  session.classList.toggle("menu-open", open);
}

function showAuth(registering) {
  loginForm.hidden = registering;
  registrationForm.hidden = !registering;
  document.getElementById("open-registration").hidden = registering;
  document.getElementById("open-login").hidden = !registering;
  document.getElementById("auth-title").textContent = registering ? "Создать аккаунт" : "Вход";
  document.getElementById("auth-description").textContent = registering
    ? "Заполните данные для регистрации." : "Войдите в свой аккаунт TaskManager.";
}

function closeAction() {
  if (!actionDialog.open) return;
  dialogContent.querySelector(".dialog-actions")?.remove();
  for (const [marker, field] of dialogFields) {
    if (field.matches(".reset-password-form")) {
      field.reset();
      field.hidden = true;
    }
    marker.replaceWith(field);
  }
  dialogFields = [];
  cleanupForm.hidden = true;
  dialogContent.replaceChildren();
  actionDialog.close();
  if (dialogOpener?.isConnected && !main.inert) dialogOpener.focus();
}

function openAction(title, opener, fields) {
  closeAction();
  const menu = opener.closest(".action-menu");
  dialogOpener = menu?.querySelector("summary") ?? opener;
  menu?.removeAttribute("open");
  document.getElementById("dialog-title").textContent = title;
  dialogError.hidden = true;
  dialogError.textContent = "";
  dialogFields = fields.map((field) => {
    const marker = document.createComment("dialog field");
    field.before(marker);
    dialogContent.append(field);
    return [marker, field];
  });

  const submit = dialogContent.querySelector('button[type="submit"]');
  const footer = document.createElement("div");
  footer.className = "dialog-actions";
  const cancel = document.createElement("button");
  cancel.type = "button";
  cancel.textContent = "Отмена";
  cancel.addEventListener("click", closeAction);
  footer.append(cancel);
  if (submit) {
    const marker = document.createComment("submit button");
    submit.before(marker);
    dialogFields.unshift([marker, submit]);
    footer.append(submit);
    marker.after(footer);
  } else {
    dialogContent.append(footer);
  }
  const deadline = dialogContent.querySelector('input[name="deadline"]');
  if (deadline) {
    deadline.setCustomValidity("");
    setDeadlineMinimum(deadline);
  }
  actionDialog.showModal();
}

function bindFormDialog(details) {
  const trigger = details.querySelector("summary");
  trigger.setAttribute("aria-haspopup", "dialog");
  trigger.addEventListener("click", (event) => {
    event.preventDefault();
    openAction(trigger.textContent, trigger, Array.from(details.children).slice(1).filter((node) => !node.hidden));
  });
}

function askConfirmation(title, description, label, dangerous = true) {
  document.getElementById("confirm-title").textContent = title;
  document.getElementById("confirm-description").textContent = description;
  const confirmButton = document.getElementById("confirm-action");
  confirmButton.textContent = label;
  confirmButton.classList.toggle("danger", dangerous);
  confirmButton.classList.toggle("primary", !dangerous);
  confirmDialog.returnValue = "";
  return new Promise((resolve) => {
    confirmDialog.addEventListener("close", () => resolve(confirmDialog.returnValue === "confirm"), { once: true });
    confirmDialog.showModal();
  });
}

function message(text, error = false) {
  const status = document.getElementById("status");
  status.dataset.kind = text === "Загрузка…" ? "loading" : error ? "error" : "success";
  status.textContent = text;
  status.hidden = !text;
  status.dataset.error = String(error);
}

function showLogin() {
  sessionStorage.removeItem(tokenKey);
  user = null;
  resetProjectFilters();
  currentProject = null;
  projectStateFilter.value = myProjectFilter.value = myStatusFilter.value = "";
  document.getElementById("my-task-list").replaceChildren();
  document.getElementById("password-notice").hidden = true;
  closeAction();
  document.getElementById("user-rows").replaceChildren();
  passwordForm.reset();
  createUserForm.reset();
  cleanupForm.reset();
  setMobileMenu(false);
  mobileMenu.hidden = true;
  document.body.classList.add("signed-out");
  document.getElementById("auth-notice").append(document.querySelector(".notice"));
  showAuth(false);
  const identity = document.getElementById("identity");
  identity.textContent = "";
  identity.removeAttribute("title");
  document.getElementById("session").hidden = true;
  document.getElementById("view").hidden = true;
  for (const tab of tabs) {
    document.getElementById(tab.dataset.view + "-view").hidden = true;
  }
  document.getElementById("auth").hidden = false;
}

async function api(path, { method = "GET", body, authenticated = true } = {}) {
  const headers = {};
  const token = authenticated && sessionStorage.getItem(tokenKey);
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";

  let response;
  try {
    response = await fetch(path, { method, headers, body: JSON.stringify(body) });
  } catch {
    throw new Error("Сервер недоступен. Повторите действие.");
  }

  if (response.status === 401 && authenticated) {
    showLogin();
    throw new Error("Сессия истекла. Войдите снова.");
  }
  if (response.status === 204) return;

  if (!response.headers.get("content-type")?.includes("application/json")) {
    throw new Error(`Ошибка HTTP ${response.status}.`);
  }
  const data = await response.json();
  if (!response.ok) {
    const detail = data?.detail;
    const explanation = Array.isArray(detail)
      ? detail.map(({ loc, msg }) => `${loc.slice(1).join(".") || "Запрос"} — ${msg}`).join("\n")
      : detail;
    throw new Error(errorMessages[explanation] || explanation || `Ошибка HTTP ${response.status}.`);
  }
  // Stop before a rounded ID can point to the wrong record.
  for (const item of Array.isArray(data) ? data : [data]) {
    const ids = [item.id, item.project_id, item.manager_id, item.user_id, item.assigned_to_id];
    for (const id of ids) {
      if (id != null && !Number.isSafeInteger(id)) {
        throw new Error("Идентификатор записи слишком велик для браузера.");
      }
    }
  }
  return data;
}

async function run(action, success = "") {
  if (main.inert) return;
  header.inert = main.inert = actionDialog.inert = true;
  dialogError.hidden = true;
  try {
    message("Загрузка…");
    await action();
    closeAction();
    message(success);
  } catch (error) {
    if (actionDialog.open) {
      message("");
      dialogError.textContent = error.message;
      dialogError.hidden = false;
    } else {
      message(error.message, true);
    }
  } finally {
    header.inert = main.inert = actionDialog.inert = false;
  }
}

function formValues(form) {
  return Object.fromEntries(new FormData(form));
}

function readEmail(form) {
  const input = form.elements.email;
  const email = input.value.trim();
  const atom = "[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+";
  const label = "[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?";
  const pattern = new RegExp(`^${atom}(?:[.]${atom})*@(?:${label}[.])+${label}$`);
  if (email && (email.length > 254 || email.split("@", 1)[0].length > 64 || !pattern.test(email))) {
    throw new Error("Введите корректный адрес электронной почты.");
  }
  return email || null;
}

function userName(person) {
  return `${person.first_name} ${person.last_name} (@${person.login})`;
}

function showView(name) {
  setMobileMenu(false);
  for (const tab of tabs) {
    const active = tab.dataset.view === name;
    document.getElementById(tab.dataset.view + "-view").hidden = !active;
    if (active) tab.setAttribute("aria-current", "page");
    else tab.removeAttribute("aria-current");
  }
}

// On narrow screens the column labels appear inside each row.
function addTableRow(body, values) {
  const headings = body.closest("table").querySelectorAll("th");
  const row = body.insertRow();
  row.setAttribute("role", "row");
  for (const [index, value] of values.entries()) {
    const cell = row.insertCell();
    cell.setAttribute("role", "cell");
    const label = document.createElement("span");
    label.className = "cell-label";
    label.textContent = headings[index].textContent;
    label.setAttribute("aria-hidden", "true");
    const content = document.createElement("div");
    content.append(value);
    cell.append(label, content);
  }
  return row;
}

function showEmptyTable(panel, emptyText) {
  panel.querySelector(".table-scroll").hidden = Boolean(emptyText);
  const empty = panel.querySelector(".empty");
  empty.hidden = !emptyText;
  empty.textContent = emptyText;
}

function personCard(person, secondary) {
  const result = document.createDocumentFragment();
  const avatar = document.createElement("span");
  avatar.className = "avatar";
  avatar.setAttribute("aria-hidden", "true");
  avatar.textContent = ((Array.from(person.first_name)[0] ?? "") + (Array.from(person.last_name)[0] ?? "")).toLocaleUpperCase();
  const text = document.createElement("span");
  text.className = "person-copy";
  const name = document.createElement("strong");
  name.textContent = `${person.first_name} ${person.last_name}`;
  const detail = document.createElement("small");
  detail.textContent = secondary;
  text.append(name, detail);
  result.append(avatar, text);
  return result;
}

function personCell(person) {
  const cell = document.createElement("div");
  cell.className = "person";
  cell.append(personCard(person, "@" + person.login));
  return cell;
}

function roleName(person) {
  return person.is_main_admin ? "Главный администратор" : roles[person.role];
}

function setAdminOption(form) {
  const option = form.elements.role.querySelector('[value="admin"]');
  option.hidden = option.disabled = !user.is_main_admin;
}

function showIdentity() {
  const identity = document.getElementById("identity");
  identity.replaceChildren(personCard(user, roleName(user)));
  identity.title = userName(user);
}

async function refreshIdentity() {
  user = await api("/auth/me");
  showIdentity();
  document.querySelector('[data-view="users"]').hidden = user.role !== "admin";
  const banner = document.getElementById("password-notice");
  const content = document.getElementById("password-notice-text");
  const notices = {
    default: "Вы вошли со стандартным паролем администратора. Смените его в профиле.",
    temporary: "Вы вошли с временным паролем. Смените его в профиле.",
  };
  content.textContent = notices[user.password_notice] ?? "";
  banner.hidden = !content.textContent;
}

async function startSession() {
  const settings = await api("/settings", { authenticated: false });
  minDeadlineMinutes = settings.min_deadline_minutes;
  await refreshIdentity();
  document.body.classList.remove("signed-out");
  main.prepend(document.querySelector(".notice"));
  mobileMenu.hidden = false;
  showProjectMode(false);
  document.getElementById("auth").hidden = true;
  document.getElementById("session").hidden = false;
  document.getElementById("view").hidden = false;
  await showProjects();
}

function login(event) {
  event.preventDefault();
  run(async () => {
    const data = await api("/auth/login", {
      method: "POST", body: formValues(loginForm), authenticated: false,
    });
    loginForm.reset();
    sessionStorage.setItem(tokenKey, data.access_token);
    await startSession();
  });
}

function register(event) {
  event.preventDefault();
  run(async () => {
    const body = formValues(registrationForm);
    body.email = readEmail(registrationForm);
    await api("/auth/register", { method: "POST", body, authenticated: false });
    registrationForm.reset();
    showAuth(false);
    loginForm.elements.login.value = body.login.trim();
  }, "Регистрация завершена. Войдите с указанным паролем.");
}

function showProfile() {
  for (const details of document.querySelectorAll("#profile-view details")) {
    details.open = false;
  }
  passwordForm.reset();
  document.getElementById("profile-person").replaceChildren(personCard(user, roleName(user) + " · @" + user.login));
  deleteAccountButton.hidden = user.is_main_admin;
  profileForm.elements.first_name.value = user.first_name;
  profileForm.elements.last_name.value = user.last_name;
  profileForm.elements.email.value = user.email ?? "";
  showView("profile");
}

function updateProfile(event) {
  event.preventDefault();
  run(async () => {
    const body = formValues(profileForm);
    body.email = readEmail(profileForm);
    user = await api("/auth/me", { method: "PATCH", body });
    showIdentity();
    showProfile();
  }, "Профиль сохранён.");
}

function changePassword(event) {
  event.preventDefault();
  run(async () => {
    const body = formValues(passwordForm);
    await api("/auth/change-password", { method: "POST", body });
    showLogin();
  }, "Пароль изменён. Войдите с новым паролем.");
}

function accountDeletionWarning(person) {
  return `${userName(person)}. Аккаунт будет удалён безвозвратно. Записи об участии будут удалены, а назначенные задачи сохранятся без исполнителя.
Перед удалением передайте проекты, которыми руководит пользователь, и откройте его завершённые проекты, если он в них состоит.`;
}

async function deleteAccount() {
  if (!await askConfirmation("Удалить аккаунт?", accountDeletionWarning(user), "Удалить аккаунт")) return;
  run(async () => {
    await api("/auth/me", { method: "DELETE" });
    showLogin();
  }, "Аккаунт удалён.");
}

async function showUsers() {
  const people = await api("/users");
  const rows = document.getElementById("user-rows");
  rows.replaceChildren();
  createUserForm.reset();
  cleanupForm.reset();
  document.getElementById("user-count").textContent = `Всего аккаунтов · ${people.length}`;

  setAdminOption(createUserForm);
  document.getElementById("database-maintenance").hidden = !user.is_main_admin;
  const template = document.getElementById("edit-user-template");
  for (const person of people) {
    const canManage = !person.is_main_admin && (user.is_main_admin || person.role !== "admin");
    let actions = "—";
    if (canManage) {
      actions = template.content.firstElementChild.cloneNode(true);
      const form = actions.querySelector("form");
      form.elements.first_name.value = person.first_name;
      form.elements.last_name.value = person.last_name;
      form.elements.login.value = person.login;
      form.elements.email.value = person.email ?? "";
      setAdminOption(form);
      form.elements.role.value = person.role;
      form.addEventListener("submit", (event) => saveUser(event, person));
      actions.querySelector("button.danger").addEventListener("click", () => deleteUser(person));
      const reset = actions.querySelector(".reset-password-form");
      const resetButton = actions.querySelector(".reset-password-trigger");
      resetButton.addEventListener("click", () => {
        reset.reset();
        reset.hidden = false;
        openAction(`Сброс пароля для @${person.login}`, resetButton, [reset]);
      });
      reset.addEventListener("submit", (event) => resetUserPassword(event, person));
      bindFormDialog(actions);
    }

    addTableRow(rows, [personCell(person), person.email ?? "—", createBadge(roleName(person), "role"), actions]);
  }
  showEmptyTable(document.getElementById("user-list"), people.length ? "" : "Пользователей пока нет.");
  showView("users");
}

async function createUser(event) {
  event.preventDefault();
  const body = formValues(createUserForm);
  if (body.role === "admin" && !await askConfirmation(
    "Назначение администратора", `Создать аккаунт @${body.login} с правами администратора?`, "Создать администратора", false,
  )) return;

  run(async () => {
    body.email = readEmail(createUserForm);
    await api("/users", { method: "POST", body });
    createUserForm.reset();
    await showUsers();
  }, "Пользователь создан.");
}

async function saveUser(event, person) {
  event.preventDefault();
  const form = event.currentTarget;
  const body = formValues(form);
  if (person.role !== body.role && (person.role === "admin" || body.role === "admin")) {
    const promoting = body.role === "admin";
    if (!await askConfirmation(
      promoting ? "Назначение администратора" : "Снятие прав администратора",
      promoting ? `Назначить @${person.login} администратором?` :
        `Снять права администратора у @${person.login} и назначить роль «${roles[body.role]}»?`,
      "Подтвердить", !promoting,
    )) return;
  }

  run(async () => {
    body.email = readEmail(form);
    await api(`/users/${person.id}`, { method: "PATCH", body });
    await showUsers();
  }, "Пользователь сохранён.");
}

async function resetUserPassword(event, person) {
  event.preventDefault();
  const body = formValues(event.currentTarget);
  if (!await askConfirmation(
    "Сбросить пароль?",
    `@${person.login} сможет войти с временным паролем. Текущий пароль и все выданные токены перестанут действовать.`,
    "Сбросить пароль",
  )) return;

  run(async () => {
    await api(`/users/${person.id}/reset-password`, { method: "POST", body: { ...body, confirmed: true } });
    if (person.id === user.id) showLogin();
  }, "Пароль сброшен.");
}

async function deleteUser(person) {
  if (!await askConfirmation("Удалить пользователя?", accountDeletionWarning(person), "Удалить пользователя")) return;
  run(async () => {
    await api(`/users/${person.id}`, { method: "DELETE" });
    if (person.id === user.id) showLogin();
    else await showUsers();
  }, "Пользователь удалён.");
}

function cleanDatabase(event) {
  event.preventDefault();
  run(async () => {
    const body = formValues(cleanupForm);
    cleanupForm.reset();
    await api("/users/clear-database", { method: "POST", body });
    await showUsers();
  }, "База данных очищена.");
}

loginForm.addEventListener("submit", login);
registrationForm.addEventListener("submit", register);
profileForm.addEventListener("submit", updateProfile);
passwordForm.addEventListener("submit", changePassword);
createUserForm.addEventListener("submit", createUser);
cleanupForm.addEventListener("submit", cleanDatabase);
deleteAccountButton.addEventListener("click", deleteAccount);
openCleanupButton.addEventListener("click", () => {
  cleanupForm.reset();
  cleanupForm.hidden = false;
  openAction(openCleanupButton.textContent, openCleanupButton, [cleanupForm]);
  cleanupForm.elements.password.focus();
});
document.querySelector(".dialog-close").addEventListener("click", closeAction);
actionDialog.addEventListener("cancel", (event) => {
  event.preventDefault();
  if (!main.inert) closeAction();
});
for (const form of [createProjectForm, editProjectForm, transferForm, memberForm,
  createTaskForm, createUserForm, passwordForm]) {
  bindFormDialog(form.closest("details"));
}
mobileMenu.addEventListener("click", () => setMobileMenu(!session.classList.contains("menu-open")));
document.getElementById("open-registration").addEventListener("click", () => {
  showAuth(true);
  message("");
  registrationForm.elements.first_name.focus();
});
document.getElementById("open-login").addEventListener("click", () => {
  showAuth(false);
  message("");
  loginForm.elements.login.focus();
});
document.querySelector('[data-view="projects"]').addEventListener("click", () => run(async () => {
  await refreshIdentity();
  await showProjects(currentProject?.id);
  showProjectMode(false);
}));
document.querySelector('[data-view="my-tasks"]').addEventListener("click", () => run(async () => {
  await refreshIdentity();
  await showMyTasks();
}));
document.getElementById("open-password-change").addEventListener("click", (event) => {
  showProfile();
  openAction("Сменить пароль", event.currentTarget, [passwordForm]);
  passwordForm.elements.old_password.focus();
});
document.querySelector('[data-view="users"]').addEventListener("click", () => run(async () => {
  await refreshIdentity();
  if (user.role === "admin") await showUsers();
  else {
    await showProjects(currentProject?.id);
    showProjectMode(false);
  }
}));
document.querySelector('[data-view="profile"]').addEventListener("click", () => run(async () => {
  await refreshIdentity();
  showProfile();
}));
document.getElementById("logout").addEventListener("click", async () => {
  if (!await askConfirmation(
    "Выход из аккаунта", "Вы действительно хотите выйти из аккаунта?", "Выйти", false,
  )) return;
  showLogin();
  message("Вы вышли из аккаунта.");
});

const themeSelect = document.getElementById("theme-select");
const themeColors = { rose: "#532e41", burgundy: "#3b1922", orange: "#502a1d" };

function applyTheme(theme) {
  const selected = Object.hasOwn(themeColors, theme) ? theme : "rose";
  document.documentElement.dataset.theme = selected;
  document.querySelector('meta[name="theme-color"]').content = themeColors[selected];
  themeSelect.value = selected;
}
applyTheme(localStorage.getItem("taskmanager.theme"));
themeSelect.addEventListener("change", () => {
  localStorage.setItem("taskmanager.theme", themeSelect.value);
  applyTheme(themeSelect.value);
});

if (sessionStorage.getItem(tokenKey)) {
  document.getElementById("auth").hidden = false;
  document.getElementById("auth-notice").append(document.querySelector(".notice"));
  run(startSession);
} else {
  showLogin();
}
