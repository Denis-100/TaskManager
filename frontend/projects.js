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


const projectsView = document.getElementById("projects-view");
const projectMenu = document.getElementById("project-menu");
const openProject = document.getElementById("open-project");
const detailStats = document.getElementById("detail-stats");

function showProjectTab(name) {
  projectsView.dataset.projectTab = name;
  for (const button of document.querySelectorAll("[data-project-tab]")) {
    button.setAttribute("aria-pressed", String(button.dataset.projectTab === name));
  }
}

function showProjectMode(detail) {
  projectsView.classList.toggle("project-detail", detail);
  document.getElementById("back-to-projects").hidden = !detail;
  openProject.hidden = detail;
  if (detail) detailStats.append(projectStats);
  else openProject.before(projectStats);
  document.getElementById("project-mobile-tabs").hidden = !detail;
  projectMenu.removeAttribute("open");
  showProjectTab("tasks");
}

function renderProjectChoices(projects, selected, people) {
  const choices = document.getElementById("project-choices");
  choices.replaceChildren();
  for (const project of projects) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "project-choice";
    const active = project.id === selected.id;
    button.setAttribute("aria-pressed", String(active));
    const title = document.createElement("strong");
    title.textContent = project.name;
    const manager = people.find((person) => person.id === project.manager_id);
    button.append(title);
    if (manager) {
      const detail = document.createElement("small");
      detail.textContent = `${manager.first_name} ${manager.last_name}`;
      button.append(detail);
    }
    button.addEventListener("click", () => {
      if (!active) run(() => showProjects(project.id));
    });
    choices.append(button);
  }
}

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
  document.getElementById("project-sidebar").hidden = !project;
  if (!project) showProjectMode(false);
  document.getElementById("no-projects").hidden = Boolean(project);
  document.getElementById("project-info").hidden = !project;
  taskPanel.hidden = memberPanel.hidden = projectStats.hidden = !project;
  if (project) {
    fillOptions(projectSelect, availableProjects.map((item) => [item.id, item.name]), project.id);
    const manage = user.role === "admin" || (user.role === "manager" && project.manager_id === user.id);
    const projectPeople = members.map((member) => member.user);
    renderProjectChoices(availableProjects, project, people.length ? people : projectPeople);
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
  const managerInfo = document.getElementById("project-manager");
  managerInfo.replaceChildren(manager ? personCard(manager, "Руководитель проекта") : "Руководитель недоступен");
  document.getElementById("project-actions").hidden = !manage;
  projectMenu.removeAttribute("open");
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

async function transferProject(event) {
  event.preventDefault();
  const project = currentProject;
  const select = transferForm.elements.manager_id;
  if (!select.value) return;
  const managerName = select.selectedOptions[0].textContent;
  if (!await askConfirmation("Передать проект?", `«${project.name}» — ${managerName}.`, "Передать проект", false)) return;

  run(async () => {
    await api(`/projects/${project.id}`, {
      method: "PATCH",
      body: { manager_id: Number(select.value) },
    });
    await showProjects(project.id);
  }, "Проект передан.");
}

async function deleteProject() {
  const project = currentProject;
  if (!await askConfirmation("Удалить проект?", `Проект «${project.name}» и его задачи будут удалены.`, "Удалить проект")) return;
  run(async () => {
    await api(`/projects/${project.id}`, { method: "DELETE" });
    showProjectMode(false);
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
    addTableRow(rows, [personCell(person), createBadge(roles[person.role], "role"), action]);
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

async function removeMember(projectId, person) {
  if (!await askConfirmation("Исключить участника?", userName(person), "Исключить")) return;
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

function setDeadlineMinimum(input) {
  const minute = 60_000;
  const earliest = new Date().getTime() + 30 * minute;
  const minimum = new Date(Math.ceil(earliest / minute) * minute);
  input.min = localDateTime(minimum);
  return minimum;
}

function validateTaskForm(form, originalDeadline = "") {
  const input = form.elements.deadline;
  const minimum = setDeadlineMinimum(input);
  const unchanged = input.value === originalDeadline;
  input.setCustomValidity("");
  if (!unchanged && input.value) {
    const chosen = new Date(input.value);
    if (Number.isNaN(chosen.getTime()) || localDateTime(chosen) !== input.value) {
      input.setCustomValidity("Выберите корректное местное время с точностью до минут");
    } else if (chosen < minimum) {
      input.setCustomValidity("Дедлайн должен быть минимум через 30 минут от текущего времени");
    }
  }
  // An existing deadline can be below min. Still validate the rest of the form.
  if (unchanged) input.removeAttribute("min");
  const valid = form.reportValidity();
  input.min = localDateTime(minimum);
  return valid;
}

function fillTaskForm(form, assignees, task) {
  form.reset();
  form.elements.title.value = task?.title ?? "";
  form.elements.description.value = task?.description ?? "";
  form.elements.deadline.value = localDateTime(task?.deadline);
  form.elements.deadline.setCustomValidity("");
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
  if (!validateTaskForm(form)) return;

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
  const originalDeadline = localDateTime(task.deadline);
  if (!validateTaskForm(form, originalDeadline)) return;

  run(async () => {
    const body = readTaskForm(form);
    const deadline = form.elements.deadline.value;

    // An unchanged field preserves the original deadline, including seconds.
    if (deadline !== originalDeadline) {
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

async function deleteTask(task) {
  if (!await askConfirmation("Удалить задачу?", `Задача «${task.title}» будет удалена.`, "Удалить задачу")) return;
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
      bindFormDialog(statusAction);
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
      editButton.setAttribute("aria-haspopup", "dialog");
      editButton.addEventListener("click", () => openAction(editButton.textContent, editButton, [form]));
    } else {
      editButton.remove();
      editPanel.remove();
    }
    const actions = card.querySelector(".task-card-actions");
    if (!actions.children.length) actions.closest("details").hidden = true;

    const assignee = assignees.find((person) => person.id === task.assigned_to_id);
    let assigneeName = "Без исполнителя";
    if (task.assigned_to_id !== null) {
      assigneeName = assignee ? `${assignee.first_name} ${assignee.last_name}` : "Недоступен";
    }
    card.querySelector(".task-assignee strong").textContent = assigneeName;
    card.querySelector(".task-status").append(createBadge(statuses[task.status], task.status));
    card.querySelector(".task-priority").append(createBadge(priorities[task.priority], task.priority));
    card.querySelector(".task-deadline strong").textContent =
      task.deadline ? new Intl.DateTimeFormat("ru-RU", {
        day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
      }).format(new Date(task.deadline)) : "—";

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
for (const button of projectMenu.querySelectorAll("[data-project-action]")) {
  button.addEventListener("click", () => {
    const source = document.getElementById(button.dataset.projectAction);
    openAction(button.textContent, button, Array.from(source.children).slice(1).filter((node) => !node.hidden));
  });
}
document.getElementById("task-filters").addEventListener("change", filterTasks);
document.getElementById("open-project").addEventListener("click", () => {
  showProjectMode(true);
  document.getElementById("back-to-projects").focus();
});
document.getElementById("back-to-projects").addEventListener("click", () => {
  showProjectMode(false);
  document.getElementById("open-project").focus();
});
for (const button of document.querySelectorAll("[data-project-tab]")) {
  button.addEventListener("click", () => showProjectTab(button.dataset.projectTab));
}
const filterButton = document.getElementById("toggle-filters");
filterButton.addEventListener("click", () => {
  filterButton.setAttribute("aria-expanded", String(filterButton.getAttribute("aria-expanded") !== "true"));
});
document.addEventListener("click", (event) => {
  for (const menu of document.querySelectorAll(".action-menu[open]")) {
    if (!menu.contains(event.target)) menu.removeAttribute("open");
  }
});
