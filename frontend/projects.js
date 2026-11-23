"use strict";

const statuses = { todo: "К выполнению", in_progress: "В работе", done: "Готово" };
const priorities = { low: "Низкий", medium: "Средний", high: "Высокий" };
const projectSelect = document.getElementById("project-select");
const createProjectDetails = document.getElementById("create-project");
const editProjectDetails = document.getElementById("edit-project");
const transferProjectDetails = document.getElementById("transfer-project");
const taskPanel = document.getElementById("project-tasks");
const memberPanel = document.getElementById("project-members");
const statusFilter = document.getElementById("filter-status");
const priorityFilter = document.getElementById("filter-priority");
const assigneeFilter = document.getElementById("filter-assignee");
let projects = [];
let currentProject = null;
let taskFilterProjectId = null;
let taskRows = [];

function fillOptions(select, options, selected = "") {
  select.replaceChildren();
  for (const [value, label] of options) {
    select.add(new Option(label, String(value)));
  }
  select.value = String(selected ?? "");
  if (select.selectedIndex < 0 && select.options.length) select.selectedIndex = 0;
}

function personOptions(people) {
  return people.map((person) => [person.id, userName(person)]);
}

function selectedId(select, people) {
  // Use the original ID from the API, even when it exceeds Number.MAX_SAFE_INTEGER.
  return people.find((person) => String(person.id) === select.value)?.id;
}

function setupUserPicker(form, select, people, selected, emptyLabel) {
  const search = form.querySelector('input[type="search"]');
  const roleFilter = form.elements.filter_role;

  function updateOptions(selectedValue) {
    const terms = search.value.toLocaleLowerCase().trim().split(/\s+/);
    const matches = people.filter((person) => {
      if (roleFilter?.value && person.role !== roleFilter.value) return false;
      const name = userName(person).toLocaleLowerCase();
      return terms.every((term) => name.includes(term));
    });
    if (emptyLabel) {
      // Keep the current assignee selected while searching for a replacement.
      const current = people.find((person) => String(person.id) === String(selectedValue));
      if (current && !matches.includes(current)) matches.unshift(current);
    }
    const placeholder = emptyLabel || (matches.length ? "Выберите пользователя" : "Нет подходящих пользователей");
    fillOptions(select, [["", placeholder], ...personOptions(matches)], selectedValue);
  }

  updateOptions(selected);
  search.addEventListener("input", () => updateOptions(select.value));
  roleFilter?.addEventListener("change", () => updateOptions(select.value));
}

async function showProjects(projectId) {
  const canCreate = user.role === "admin" || user.role === "manager";
  const [availableProjects, people] = await Promise.all([
    api("/projects"), canCreate ? api("/users/directory") : [],
  ]);
  const project = availableProjects.find((item) => item.id === projectId) ?? availableProjects[0];

  let tasks = [];
  let members = [];
  if (project) {
    [tasks, members] = await Promise.all([
      api(`/tasks?project_id=${project.id}`),
      api(`/projects/${project.id}/members`),
    ]);
  }

  projects = availableProjects;
  currentProject = project ?? null;
  createProjectDetails.hidden = !canCreate;
  createProjectDetails.open = false;
  createProjectDetails.querySelector("form")?.remove();
  if (canCreate) createProjectDetails.append(buildProjectForm(null, people));

  projectSelect.closest("label").hidden = !project;
  document.getElementById("project-controls").hidden = !project && !canCreate;
  document.getElementById("no-projects").hidden = Boolean(project);
  document.getElementById("project-info").hidden = !project;
  taskPanel.hidden = memberPanel.hidden = !project;
  if (project) {
    fillOptions(projectSelect, projects.map((item) => [item.id, item.name]), project.id);
    const manage = user.role === "admin" || (user.role === "manager" && project.manager_id === user.id);
    const projectPeople = members.map((member) => member.user);
    renderProject(project, projectPeople, people, manage);
    renderTasks(project, tasks, projectPeople, manage);
    renderMembers(project, projectPeople, people, manage);
  }
  showView("projects");
}

function renderProject(project, members, people, manage) {
  const manager = members.find((person) => person.id === project.manager_id);
  document.getElementById("project-name").textContent = project.name;
  document.getElementById("project-manager").textContent = "Руководитель: " + (manager ? userName(manager) : "Недоступен");
  document.getElementById("project-description").textContent = project.description || "Описание отсутствует.";
  editProjectDetails.hidden = transferProjectDetails.hidden = !manage;
  editProjectDetails.open = transferProjectDetails.open = false;
  editProjectDetails.querySelector("form")?.remove();
  if (!manage) return;

  document.getElementById("delete-project").before(buildProjectForm(project, people));
  const managers = people.filter((person) => person.role === "manager" && person.id !== project.manager_id);
  const oldForm = document.getElementById("transfer-form");
  const form = oldForm.cloneNode(true);
  oldForm.replaceWith(form);
  form.reset();
  form.hidden = !managers.length;
  document.getElementById("no-managers").hidden = Boolean(managers.length);
  setupUserPicker(form, form.elements.manager_id, managers);
  form.addEventListener("submit", (event) => transferProject(event, project, managers));
}

function buildProjectForm(project, people) {
  const template = document.getElementById("project-form-template");
  const form = template.content.firstElementChild.cloneNode(true);
  form.elements.name.value = project?.name ?? "";
  form.elements.description.value = project?.description ?? "";
  form.querySelector('button').textContent = project ? "Сохранить проект" : "Создать проект";

  const managers = people.filter((person) => person.role !== "user");
  if (!project && user.role === "admin") {
    setupUserPicker(form, form.elements.manager_id, managers, user.id);
  } else {
    form.querySelector(".user-picker").remove();
  }
  form.addEventListener("submit", (event) => saveProject(event, project, managers));
  return form;
}

function saveProject(event, project, managers) {
  event.preventDefault();
  const form = event.currentTarget;
  run(async () => {
    const body = {
      name: form.elements.name.value,
      description: form.elements.description.value || null,
    };
    if (!project) {
      body.manager_id = user.role === "admin" ? selectedId(form.elements.manager_id, managers) : user.id;
    }
    const saved = await api(project ? `/projects/${project.id}` : "/projects", {
      method: project ? "PATCH" : "POST", body,
    });
    await showProjects(saved.id);
  }, project ? "Проект сохранён." : "Проект создан.");
}

function transferProject(event, project, managers) {
  event.preventDefault();
  const managerId = selectedId(event.currentTarget.elements.manager_id, managers);
  const manager = managers.find((person) => person.id === managerId);
  if (!manager || !confirm(`Передать проект «${project.name}» пользователю ${userName(manager)}?`)) return;

  run(async () => {
    await api(`/projects/${project.id}`, { method: "PATCH", body: { manager_id: managerId } });
    await showProjects(project.id);
  }, "Проект передан.");
}

function deleteProject() {
  const project = currentProject;
  if (!confirm(`Удалить проект «${project.name}» и его задачи?`)) return;
  run(async () => {
    await api(`/projects/${project.id}`, { method: "DELETE" });
    await showProjects();
  }, "Проект удалён.");
}

function renderMembers(project, members, people, manage) {
  const available = people.filter((person) => !members.some((member) => member.id === person.id));
  const details = document.getElementById("add-member");
  details.hidden = !manage || !available.length;
  details.open = false;
  if (!details.hidden) {
    const oldForm = document.getElementById("member-form");
    const form = oldForm.cloneNode(true);
    oldForm.replaceWith(form);
    form.reset();
    fillOptions(form.elements.filter_role, [["", "Все роли"], ...Object.entries(roles)]);
    setupUserPicker(form, form.elements.user_id, available);
    form.addEventListener("submit", (event) => addMember(event, project.id, available));
  }

  const rows = document.getElementById("member-rows");
  rows.replaceChildren();
  for (const person of members) {
    let action = "—";
    if (person.id === project.manager_id) {
      action = "Руководит проектом";
    } else if (manage) {
      action = document.createElement("button");
      action.type = "button";
      action.className = "danger";
      action.textContent = "Исключить";
      action.addEventListener("click", () => removeMember(project.id, person));
    }
    addTableRow(rows, [userName(person), roles[person.role], action]);
  }
  showEmptyTable(memberPanel, members.length ? "" : "Участников пока нет.");
}

function addMember(event, projectId, available) {
  event.preventDefault();
  const userId = selectedId(event.currentTarget.elements.user_id, available);
  run(async () => {
    await api(`/projects/${projectId}/members`, { method: "POST", body: { user_id: userId } });
    await showProjects(projectId);
  }, "Участник добавлен.");
}

function removeMember(projectId, person) {
  if (!confirm(`Исключить ${userName(person)} из проекта?`)) return;
  run(async () => {
    await api(`/projects/${projectId}/members/${person.id}`, { method: "DELETE" });
    await showProjects(projectId);
  }, "Участник исключён.");
}

function localDateTime(value) {
  if (!value) return "";
  const time = new Date(value);
  return new Date(time.getTime() - time.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

function buildTaskForm(projectId, task, assignees) {
  const template = document.getElementById("task-form-template");
  const form = template.content.firstElementChild.cloneNode(true);
  form.elements.title.value = task?.title ?? "";
  form.elements.description.value = task?.description ?? "";
  const originalDeadline = localDateTime(task?.deadline);
  form.elements.deadline.value = originalDeadline;
  fillOptions(form.elements.status, Object.entries(statuses), task?.status ?? "todo");
  fillOptions(form.elements.priority, Object.entries(priorities), task?.priority ?? "medium");
  setupUserPicker(form, form.elements.assigned_to_id, assignees, task?.assigned_to_id, "Без исполнителя");
  form.querySelector("button").textContent = task ? "Сохранить задачу" : "Создать задачу";
  form.addEventListener("submit", (event) => saveTask(event, projectId, task, assignees, originalDeadline));
  return form;
}

function saveTask(event, projectId, task, assignees, originalDeadline) {
  event.preventDefault();
  const form = event.currentTarget;
  run(async () => {
    const body = formValues(form);
    body.description = body.description || null;
    body.assigned_to_id = selectedId(form.elements.assigned_to_id, assignees) ?? null;
    if (!task) body.project_id = projectId;
    if (body.deadline === originalDeadline) delete body.deadline;
    else body.deadline = body.deadline ? new Date(body.deadline).toISOString() : null;
    await api(task ? `/tasks/${task.id}` : "/tasks", {
      method: task ? "PATCH" : "POST", body,
    });
    await showProjects(projectId);
  }, task ? "Задача сохранена." : "Задача создана.");
}

function updateTaskStatus(event, task) {
  event.preventDefault();
  const status = event.currentTarget.elements.status.value;
  run(async () => {
    await api(`/tasks/${task.id}`, { method: "PATCH", body: { status } });
    await showProjects(task.project_id);
  }, "Статус сохранён.");
}

function deleteTask(task) {
  if (!confirm(`Удалить задачу «${task.title}»?`)) return;
  run(async () => {
    await api(`/tasks/${task.id}`, { method: "DELETE" });
    await showProjects(task.project_id);
  }, "Задача удалена.");
}

function createBadge(text, variant) {
  const badge = document.createElement("span");
  badge.className = `badge ${variant}`;
  badge.textContent = text;
  return badge;
}

function renderTasks(project, tasks, assignees, manage) {
  const details = document.getElementById("create-task");
  details.open = false;
  details.hidden = !manage;
  details.querySelector("form")?.remove();
  if (manage) details.append(buildTaskForm(project.id, null, assignees));

  if (taskFilterProjectId !== project.id) resetProjectFilters();
  taskFilterProjectId = project.id;
  fillOptions(assigneeFilter, [
    ["", "Все исполнители"], ["none", "Без исполнителя"], ...personOptions(assignees),
  ], assigneeFilter.value);

  const rows = document.getElementById("task-rows");
  rows.replaceChildren();
  taskRows = [];
  for (const task of tasks) {
    const template = document.getElementById("task-row-template");
    const content = template.content.cloneNode(true);
    const title = content.firstElementChild;
    title.querySelector("strong").textContent = task.title;
    const description = title.querySelector("p");
    if (task.description) description.textContent = task.description;
    else description.remove();

    const actions = content.querySelector(".task-actions");
    const [statusAction, editAction] = actions.querySelectorAll("details");
    if (manage || task.assigned_to_id === user.id) {
      const statusForm = statusAction.querySelector("form");
      fillOptions(statusForm.elements.status, Object.entries(statuses), task.status);
      statusForm.addEventListener("submit", (event) => updateTaskStatus(event, task));
    } else {
      statusAction.remove();
    }
    if (manage) {
      const remove = editAction.querySelector("button");
      remove.before(buildTaskForm(project.id, task, assignees));
      remove.addEventListener("click", () => deleteTask(task));
    } else {
      editAction.remove();
    }

    const assignee = assignees.find((person) => person.id === task.assigned_to_id);
    let assigneeName = "Без исполнителя";
    if (task.assigned_to_id !== null) {
      assigneeName = assignee ? userName(assignee) : "Недоступен";
    }
    const taskActions = manage ? actions : actions.firstElementChild ?? "—";
    const deadline = task.deadline ? new Date(task.deadline).toLocaleString("ru-RU") : "—";
    const row = addTableRow(rows, [title, assigneeName,
      createBadge(statuses[task.status], task.status),
      createBadge(priorities[task.priority], task.priority),
      deadline, taskActions,
    ]);
    taskRows.push({ task, row });
  }
  filterTasks();
}

function resetProjectFilters() {
  taskFilterProjectId = null;
  statusFilter.value = priorityFilter.value = assigneeFilter.value = "";
}

function filterTasks() {
  const rows = document.getElementById("task-rows");
  const filtered = [];
  for (const { task, row } of taskRows) {
    if (statusFilter.value && task.status !== statusFilter.value) continue;
    if (priorityFilter.value && task.priority !== priorityFilter.value) continue;
    if (assigneeFilter.value && String(task.assigned_to_id ?? "none") !== assigneeFilter.value) continue;
    filtered.push(row);
  }
  rows.replaceChildren(...filtered);
  const empty = taskRows.length ? "Нет задач, подходящих под фильтры." : "В проекте пока нет задач.";
  showEmptyTable(taskPanel, filtered.length ? "" : empty);
}

fillOptions(statusFilter, [["", "Все статусы"], ...Object.entries(statuses)]);
fillOptions(priorityFilter, [["", "Все приоритеты"], ...Object.entries(priorities)]);
projectSelect.addEventListener("change", () => run(() => showProjects(selectedId(projectSelect, projects))));
document.getElementById("delete-project").addEventListener("click", deleteProject);
document.getElementById("task-filters").addEventListener("change", filterTasks);
