"use strict";

const errorMessages = {
  "This email is already in use.": "Этот email уже используется.",
  "Incorrect current password.": "Неверный текущий пароль.",
  "The last administrator cannot be deleted.": "Нельзя удалить последнего администратора.",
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
const deleteAccountConfirmation = document.getElementById("delete-account-confirmation");
const confirmDeleteAccountButton = document.getElementById("confirm-delete-account");
let user = null;
const main = document.querySelector("main");
const header = document.querySelector("header");

function message(text, error = false) {
  const status = document.getElementById("status");
  status.textContent = text;
  status.hidden = !text;
  status.dataset.error = String(error);
}

function showLogin() {
  sessionStorage.removeItem(tokenKey);
  user = null;
  resetProjectFilters();
  document.getElementById("user-rows").replaceChildren();
  passwordForm.reset();
  createUserForm.reset();
  closeCleanup();
  hideDeleteAccountConfirmation();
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
  header.inert = main.inert = true;
  try {
    message("Загрузка…");
    await action();
    message(success);
  } catch (error) {
    message(error.message, true);
  } finally {
    header.inert = main.inert = false;
  }
}

function formValues(form) {
  return Object.fromEntries(new FormData(form));
}

function userName(person) {
  return `${person.first_name} ${person.last_name} (@${person.login})`;
}

function showView(name) {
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

function showIdentity() {
  const identity = document.getElementById("identity");
  identity.textContent = `${userName(user)} · ${roles[user.role]}`;
  identity.title = identity.textContent;
}

async function startSession() {
  user = await api("/auth/me");
  showIdentity();
  document.querySelector('[data-view="users"]').hidden = user.role !== "admin";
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
    body.email = body.email.trim() || null;
    await api("/auth/register", { method: "POST", body, authenticated: false });
    registrationForm.reset();
    registrationForm.closest("details").open = false;
    loginForm.elements.login.value = body.login.trim();
  }, "Регистрация завершена. Войдите с указанным паролем.");
}

function showProfile() {
  hideDeleteAccountConfirmation();
  for (const details of document.querySelectorAll("#profile-view details")) {
    details.open = false;
  }
  passwordForm.reset();
  profileForm.elements.first_name.value = user.first_name;
  profileForm.elements.last_name.value = user.last_name;
  profileForm.elements.email.value = user.email ?? "";
  showView("profile");
}

function updateProfile(event) {
  event.preventDefault();
  run(async () => {
    const body = formValues(profileForm);
    body.email = body.email.trim() || null;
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

function hideDeleteAccountConfirmation() {
  deleteAccountConfirmation.hidden = true;
  deleteAccountButton.hidden = false;
}

function deleteAccount() {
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
  createUserForm.closest("details").open = false;
  closeCleanup();

  for (const person of people) {
    const template = document.getElementById("edit-user-template");
    const actions = template.content.firstElementChild.cloneNode(true);
    const form = actions.querySelector("form");
    form.elements.first_name.value = person.first_name;
    form.elements.last_name.value = person.last_name;
    form.elements.login.value = person.login;
    form.elements.email.value = person.email ?? "";
    if (person.role === "admin") form.elements.role.closest("label").remove();
    else form.elements.role.value = person.role;

    form.addEventListener("submit", (event) => saveUser(event, person.id));
    actions.querySelector("button.danger").addEventListener("click", () => deleteUser(person));
    addTableRow(rows, [userName(person), person.email ?? "—", roles[person.role], actions]);
  }
  showEmptyTable(document.getElementById("user-list"), people.length ? "" : "Пользователей пока нет.");
  showView("users");
}

function createUser(event) {
  event.preventDefault();
  run(async () => {
    const body = formValues(createUserForm);
    body.email = body.email.trim() || null;
    await api("/users", { method: "POST", body });
    createUserForm.reset();
    await showUsers();
  }, "Пользователь создан.");
}

function saveUser(event, userId) {
  event.preventDefault();
  const form = event.currentTarget;
  run(async () => {
    const body = formValues(form);
    body.email = body.email.trim() || null;
    const updated = await api(`/users/${userId}`, { method: "PATCH", body });
    if (updated.id === user.id) {
      user = updated;
      showIdentity();
    }
    await showUsers();
  }, "Пользователь сохранён.");
}

function deleteUser(person) {
  if (!confirm(`Удалить пользователя ${person.login}?`)) return;
  run(async () => {
    await api(`/users/${person.id}`, { method: "DELETE" });
    if (person.id === user.id) showLogin();
    else await showUsers();
  }, "Пользователь удалён.");
}

function openCleanup() {
  cleanupForm.hidden = false;
  openCleanupButton.hidden = true;
  cleanupForm.elements.password.focus();
}

function closeCleanup() {
  cleanupForm.reset();
  cleanupForm.hidden = true;
  openCleanupButton.hidden = false;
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
deleteAccountButton.addEventListener("click", () => {
  deleteAccountConfirmation.hidden = false;
  deleteAccountButton.hidden = true;
  document.getElementById("cancel-delete-account").focus();
});
confirmDeleteAccountButton.addEventListener("click", deleteAccount);
document.getElementById("cancel-delete-account").addEventListener("click", () => {
  hideDeleteAccountConfirmation();
  deleteAccountButton.focus();
});
openCleanupButton.addEventListener("click", openCleanup);
document.getElementById("cancel-cleanup").addEventListener("click", () => {
  closeCleanup();
  openCleanupButton.focus();
});
document.querySelector('[data-view="projects"]').addEventListener("click", () => run(showProjects));
document.querySelector('[data-view="users"]').addEventListener("click", () => run(showUsers));
document.querySelector('[data-view="profile"]').addEventListener("click", () => run(showProfile));
document.getElementById("logout").addEventListener("click", () => {
  showLogin();
  message("Вы вышли из аккаунта.");
});

if (sessionStorage.getItem(tokenKey)) {
  document.getElementById("auth").hidden = false;
  run(startSession);
} else {
  showLogin();
}
