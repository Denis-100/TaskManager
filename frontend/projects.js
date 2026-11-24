"use strict";

const statuses = { todo: "К выполнению", in_progress: "В работе", done: "Готово" };
const priorities = { low: "Низкий", medium: "Средний", high: "Высокий" };
const projectSelect = document.getElementById("project-select");
const createProjectDetails = document.getElementById("create-project");
const editProjectDetails = document.getElementById("edit-project");
const transferProjectDetails = document.getElementById("transfer-project");
const taskPanel = document.getElementById("project-tasks");
const projectStats = document.getElementById("project-stats");
const memberPanel = document.getElementById("project-members");
const statusFilter = document.getElementById("filter-status");
const priorityFilter = document.getElementById("filter-priority");
const assigneeFilter = document.getElementById("filter-assignee");
const createProjectForm = document.getElementById("create-project-form");
const editProjectForm = document.getElementById("edit-project-form");
const transferForm = document.getElementById("transfer-form");
const memberForm = document.getElementById("member-form");
const createTaskForm = document.getElementById("create-task-form");
let currentProject = null;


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

function setupUserPicker(form, select, people, selected, emptyLabel) {
  const search = form.querySelector('input[type="search"]');
  const roleFilter = form.elements.filter_role;

  function updateOptions(selectedValue) {
    const terms = search.value.toLocaleLowerCase().trim().split(/\s+/);
    const matches = [];
    let selectedPerson = null;

    for (const person of people) {
      if (roleFilter?.value && person.role !== roleFilter.value) continue;

      const name = userName(person).toLocaleLowerCase();
      let matchesSearch = true;
      for (const term of terms) {
        if (!name.includes(term)) {
          matchesSearch = false;
          break;
        }
      }

      if (matchesSearch) {
        matches.push(person);
      } else if (emptyLabel && String(person.id) === String(selectedValue)) {
        selectedPerson = person;
      }
    }

    // Keep an assignee selected while the user searches for a replacement.
    if (selectedPerson) matches.unshift(selectedPerson);
    const placeholder = emptyLabel || (matches.length ? "Выберите пользователя" : "Нет подходящих пользователей");
    fillOptions(select, [["", placeholder], ...personOptions(matches)], selectedValue);
  }

  updateOptions(selected);
  // Replace the old handler when the form is filled for a different project.
  search.oninput = () => updateOptions(select.value);
  if (roleFilter) roleFilter.onchange = () => updateOptions(select.value);
}

async function showProjects(projectId) {
  const canCreate = user.role === "admin" || user.role === "manager";
  const availableProjects = await api("/projects");
  const people = canCreate ? await api("/users/directory") : [];
  const project = availableProjects.find((item) => item.id === projectId) ?? availableProjects[0];

  let tasks = [];
  let members = [];
  if (project) {
    tasks = await api(`/tasks?project_id=${project.id}`);
    members = await api(`/projects/${project.id}/members`);
  }

  if (currentProject?.id !== project?.id) resetProjectFilters();
  currentProject = project ?? null;
  createProjectDetails.hidden = !canCreate;
  createProjectDetails.open = false;
  createProjectForm.reset();

  const managerPicker = createProjectForm.querySelector(".user-picker");
  managerPicker.hidden = user.role !== "admin";
  createProjectForm.elements.manager_id.disabled = managerPicker.hidden;
  if (!managerPicker.hidden) {
    const managers = people.filter((person) => person.role !== "user");
    setupUserPicker(createProjectForm, createProjectForm.elements.manager_id, managers, user.id);
  }

  projectSelect.closest("label").hidden = !project;
  document.getElementById("project-controls").hidden = !project && !canCreate;
  document.getElementById("no-projects").hidden = Boolean(project);
  document.getElementById("project-info").hidden = !project;
  taskPanel.hidden = memberPanel.hidden = projectStats.hidden = !project;
  if (project) {
    fillOptions(projectSelect, availableProjects.map((item) => [item.id, item.name]), project.id);
    const manage = user.role === "admin" || (user.role === "manager" && project.manager_id === user.id);
    const projectPeople = members.map((member) => member.user);
    renderProject(project, projectPeople, people, manage);
    renderTaskCounts(tasks);
    renderTasks(tasks, projectPeople, manage);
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
  if (!manage) return;

  editProjectForm.elements.name.value = project.name;
  editProjectForm.elements.description.value = project.description ?? "";
  const managers = people.filter((person) => person.role === "manager" && person.id !== project.manager_id);
  transferForm.reset();
  transferForm.hidden = managers.length === 0;
  document.getElementById("no-managers").hidden = !transferForm.hidden;
  setupUserPicker(transferForm, transferForm.elements.manager_id, managers);
}

function createProject(event) {
  event.preventDefault();
  const body = formValues(createProjectForm);
  body.description = body.description || null;
  body.manager_id = user.id;
  if (user.role === "admin") {
    body.manager_id = Number(createProjectForm.elements.manager_id.value);
  }

  run(async () => {
    const project = await api("/projects", { method: "POST", body });
    await showProjects(project.id);
  }, "Проект создан.");
}

function saveProject(event) {
  event.preventDefault();
  const projectId = currentProject.id;
  const body = formValues(editProjectForm);
  body.description = body.description || null;

  run(async () => {
    await api(`/projects/${projectId}`, { method: "PATCH", body });
    await showProjects(projectId);
  }, "Проект сохранён.");
}

function transferProject(event) {
  event.preventDefault();
  const project = currentProject;
  const select = transferForm.elements.manager_id;
  if (!select.value) return;
  const managerName = select.selectedOptions[0].textContent;
  if (!confirm(`Передать проект «${project.name}» пользователю ${managerName}?`)) return;

  run(async () => {
    await api(`/projects/${project.id}`, {
      method: "PATCH",
      body: { manager_id: Number(select.value) },
    });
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
    memberForm.reset();
    setupUserPicker(memberForm, memberForm.elements.user_id, available);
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

function addMember(event) {
  event.preventDefault();
  const projectId = currentProject.id;
  const userId = Number(memberForm.elements.user_id.value);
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

function fillTaskForm(form, assignees, task) {
  form.reset();
  form.elements.title.value = task?.title ?? "";
  form.elements.description.value = task?.description ?? "";
  form.elements.deadline.value = localDateTime(task?.deadline);
  form.elements.status.value = task?.status ?? "todo";
  form.elements.priority.value = task?.priority ?? "medium";
  setupUserPicker(form, form.elements.assigned_to_id, assignees, task?.assigned_to_id, "Без исполнителя");
}

function readTaskForm(form) {
  const assignee = form.elements.assigned_to_id.value;
  return {
    title: form.elements.title.value,
    description: form.elements.description.value || null,
    assigned_to_id: assignee ? Number(assignee) : null,
    status: form.elements.status.value,
    priority: form.elements.priority.value,
  };
}

function createTask(event) {
  event.preventDefault();
  const projectId = currentProject.id;
  const form = event.currentTarget;

  run(async () => {
    const body = readTaskForm(form);
    body.project_id = projectId;
    const deadline = form.elements.deadline.value;
    if (deadline) body.deadline = new Date(deadline).toISOString();

    await api("/tasks", { method: "POST", body });
    await showProjects(projectId);
  }, "Задача создана.");
}

function updateTask(event, task) {
  event.preventDefault();
  const form = event.currentTarget;

  run(async () => {
    const body = readTaskForm(form);
    const deadline = form.elements.deadline.value;

    // An unchanged field preserves the original deadline, including seconds.
    if (deadline !== localDateTime(task.deadline)) {
      body.deadline = deadline ? new Date(deadline).toISOString() : null;
    }

    await api(`/tasks/${task.id}`, { method: "PATCH", body });
    await showProjects(task.project_id);
  }, "Задача сохранена.");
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

function renderTaskCounts(tasks) {
  const counts = { total: tasks.length, todo: 0, in_progress: 0, done: 0 };
  for (const task of tasks) counts[task.status]++;
  for (const counter of projectStats.querySelectorAll("[data-count]")) {
    counter.textContent = counts[counter.dataset.count];
  }
}

function renderTasks(tasks, assignees, manage) {
  const details = document.getElementById("create-task");
  details.open = false;
  details.hidden = !manage;
  if (manage) fillTaskForm(createTaskForm, assignees);

  fillOptions(assigneeFilter, [
    ["", "Все исполнители"], ["none", "Без исполнителя"], ...personOptions(assignees),
  ], assigneeFilter.value);

  const list = document.getElementById("task-list");
  const template = document.getElementById("task-card-template");
  list.replaceChildren();
  for (const task of tasks) {
    const card = template.content.firstElementChild.cloneNode(true);
    const title = card.querySelector(".task-title-toggle");
    const description = card.querySelector(".task-description");
    title.textContent = task.title;
    description.textContent = task.description || "Описание отсутствует.";
    title.addEventListener("click", () => {
      description.hidden = !description.hidden;
      title.setAttribute("aria-expanded", String(!description.hidden));
    });

    const statusAction = card.querySelector(".task-status-action");
    if (manage || task.assigned_to_id === user.id) {
      const statusForm = statusAction.querySelector("form");
      statusForm.elements.status.value = task.status;
      statusForm.addEventListener("submit", (event) => updateTaskStatus(event, task));
    } else {
      statusAction.remove();
    }

    const editPanel = card.querySelector(".task-edit-panel");
    const editButton = card.querySelector(".task-edit-trigger");
    if (manage) {
      const form = editPanel.querySelector("form");
      fillTaskForm(form, assignees, task);
      form.addEventListener("submit", (event) => updateTask(event, task));
      form.querySelector(".task-remove-button").addEventListener("click", () => deleteTask(task));
      editButton.addEventListener("click", () => {
        editPanel.hidden = !editPanel.hidden;
        editButton.setAttribute("aria-expanded", String(!editPanel.hidden));
      });
      form.querySelector(".task-edit-cancel").addEventListener("click", () => {
        editPanel.hidden = true;
        editButton.setAttribute("aria-expanded", "false");
        editButton.focus();
      });
    } else {
      editButton.remove();
      editPanel.remove();
    }
    const actions = card.querySelector(".task-card-actions");
    if (!actions.children.length) actions.hidden = true;

    const assignee = assignees.find((person) => person.id === task.assigned_to_id);
    let assigneeName = "Без исполнителя";
    if (task.assigned_to_id !== null) {
      assigneeName = assignee ? userName(assignee) : "Недоступен";
    }
    card.querySelector(".task-assignee strong").textContent = assigneeName;
    card.querySelector(".task-status").append(createBadge(statuses[task.status], task.status));
    card.querySelector(".task-priority").append(createBadge(priorities[task.priority], task.priority));
    card.querySelector(".task-deadline strong").textContent =
      task.deadline ? new Date(task.deadline).toLocaleString("ru-RU") : "—";

    card.dataset.status = task.status;
    card.dataset.priority = task.priority;
    card.dataset.assignee = task.assigned_to_id ?? "none";
    list.append(card);
  }
  filterTasks();
}

function resetProjectFilters() {
  statusFilter.value = priorityFilter.value = assigneeFilter.value = "";
}

function filterTasks() {
  const cards = document.querySelectorAll("#task-list .task-card");
  let visibleCount = 0;
  for (const card of cards) {
    const matchesStatus = !statusFilter.value || card.dataset.status === statusFilter.value;
    const matchesPriority = !priorityFilter.value || card.dataset.priority === priorityFilter.value;
    const matchesAssignee = !assigneeFilter.value || card.dataset.assignee === assigneeFilter.value;
    card.hidden = !(matchesStatus && matchesPriority && matchesAssignee);
    if (!card.hidden) visibleCount++;
  }
  const empty = taskPanel.querySelector(".empty");
  empty.hidden = visibleCount > 0;
  empty.textContent = cards.length ? "Нет задач, подходящих под фильтры." : "В проекте пока нет задач.";
}

projectSelect.addEventListener("change", () => run(() => showProjects(Number(projectSelect.value))));
createProjectForm.addEventListener("submit", createProject);
editProjectForm.addEventListener("submit", saveProject);
transferForm.addEventListener("submit", transferProject);
memberForm.addEventListener("submit", addMember);
createTaskForm.addEventListener("submit", createTask);
document.getElementById("delete-project").addEventListener("click", deleteProject);
document.getElementById("task-filters").addEventListener("change", filterTasks);
