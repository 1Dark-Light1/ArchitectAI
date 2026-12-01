const storageKey = "architectai-projects";

const defaultProjects = [
  {
    id: "event-platform",
    name: "Student Event Platform",
    description: "Web application for creating events, registrations and participant communication.",
    status: "in-progress",
    date: "Updated today",
  },
  {
    id: "clothing-store",
    name: "E-commerce Clothing Store",
    description: "Online store with catalog, filtering, checkout and administrator panel.",
    status: "completed",
    date: "Updated yesterday",
  },
  {
    id: "task-manager",
    name: "Team Task Manager",
    description: "Real-time project planning and team task management system.",
    status: "in-progress",
    date: "Updated 3 days ago",
  },
];

function readProjects() {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey));
    return Array.isArray(saved) ? saved : [...defaultProjects];
  } catch {
    return [...defaultProjects];
  }
}

let projects = readProjects();
let activeFilter = "all";
let editingProjectId = null;
let viewingProjectId = null;

const grid = document.querySelector("#projects-grid");
const searchInput = document.querySelector("#project-search");
const modal = document.querySelector("#project-modal");

function saveProjects() {
  localStorage.setItem(storageKey, JSON.stringify(projects));
}

function statusLabel(status) {
  return status === "completed" ? "Completed" : "In progress";
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function renderProjects() {
  const query = searchInput.value.trim().toLowerCase();
  const filtered = projects.filter((project) => {
    const matchesFilter = activeFilter === "all" || project.status === activeFilter;
    const matchesSearch =
      !query ||
      project.name.toLowerCase().includes(query) ||
      project.description.toLowerCase().includes(query);
    return matchesFilter && matchesSearch;
  });

  if (!filtered.length) {
    grid.innerHTML = '<div class="projects-empty"><div><strong>No projects found</strong><p>Create a project or change the current filter.</p></div></div>';
    return;
  }

  grid.innerHTML = filtered.map((project) => `
    <article class="project-card" data-id="${project.id}">
      <div class="project-card-top">
        <span class="project-icon"><img src="../icon/folder.svg" alt=""></span>
        <div class="project-actions">
          <button class="project-menu" type="button" data-menu="${project.id}" aria-label="Actions for ${escapeHtml(project.name)}" aria-expanded="false">
            <img src="../icon/ellipsis.svg" alt="">
          </button>
          <div class="project-action-menu" data-action-menu="${project.id}">
            <button type="button" data-view-project="${project.id}"><img src="../icon/monitor.svg" alt="">View</button>
            <button type="button" data-edit-project="${project.id}"><img src="../icon/square-pen.svg" alt="">Edit</button>
            <button type="button" data-duplicate-project="${project.id}"><img src="../icon/layout-grid.svg" alt="">Duplicate</button>
            <button type="button" data-toggle-project="${project.id}">
              <img src="${project.status === "completed" ? "../icon/cog.svg" : "../icon/check.svg"}" alt="">
              ${project.status === "completed" ? "Move to in progress" : "Mark completed"}
            </button>
            <button type="button" class="project-action-delete" data-delete="${project.id}">
              <span aria-hidden="true">×</span>Delete
            </button>
          </div>
        </div>
      </div>
      <div class="project-card-copy">
        <h2>${escapeHtml(project.name)}</h2>
        <p class="project-card-description">${escapeHtml(project.description)}</p>
      </div>
      <div class="project-card-footer">
        <span class="project-status ${project.status}">${statusLabel(project.status)}</span>
        <span class="project-date"><span aria-hidden="true">◷</span>${project.date}</span>
      </div>
    </article>
  `).join("");

  grid.querySelectorAll("[data-menu]").forEach((button) => {
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      const id = button.dataset.menu;
      const menu = grid.querySelector(`[data-action-menu="${id}"]`);
      const isOpen = menu.classList.contains("open");
      grid.querySelectorAll(".project-action-menu.open").forEach((openMenu) => openMenu.classList.remove("open"));
      grid.querySelectorAll("[data-menu]").forEach((menuButton) => menuButton.setAttribute("aria-expanded", "false"));
      menu.classList.toggle("open", !isOpen);
      button.setAttribute("aria-expanded", String(!isOpen));
    });
  });

  grid.querySelectorAll("[data-view-project]").forEach((button) => {
    button.addEventListener("click", () => openDetails(button.dataset.viewProject));
  });

  grid.querySelectorAll("[data-edit-project]").forEach((button) => {
    button.addEventListener("click", () => openProjectModal(button.dataset.editProject));
  });

  grid.querySelectorAll("[data-duplicate-project]").forEach((button) => {
    button.addEventListener("click", () => {
      const id = button.dataset.duplicateProject;
      const source = projects.find((project) => project.id === id);
      if (!source) return;
      projects.unshift({
        ...source,
        id: `${Date.now()}-${source.name.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`,
        name: `${source.name} Copy`,
        date: "Duplicated just now",
      });
      saveProjects();
      renderProjects();
    });
  });

  grid.querySelectorAll("[data-toggle-project]").forEach((button) => {
    button.addEventListener("click", () => {
      const project = projects.find((item) => item.id === button.dataset.toggleProject);
      if (!project) return;
      project.status = project.status === "completed" ? "in-progress" : "completed";
      project.date = "Updated just now";
      saveProjects();
      renderProjects();
    });
  });

  grid.querySelectorAll("[data-delete]").forEach((button) => {
    button.addEventListener("click", () => {
      const id = button.dataset.delete;
      const project = projects.find((item) => item.id === id);
      if (project && confirm(`Delete "${project.name}"?`)) {
        projects = projects.filter((item) => item.id !== id);
        saveProjects();
        renderProjects();
      }
    });
  });
}

searchInput.addEventListener("input", renderProjects);

document.querySelectorAll(".filter-button").forEach((button) => {
  button.addEventListener("click", () => {
    document.querySelector(".filter-button.active")?.classList.remove("active");
    button.classList.add("active");
    activeFilter = button.dataset.filter;
    renderProjects();
  });
});

document.querySelectorAll(".view-button").forEach((button) => {
  button.addEventListener("click", () => {
    document.querySelector(".view-button.active")?.classList.remove("active");
    button.classList.add("active");
    grid.classList.toggle("list-view", button.dataset.view === "list");
  });
});

function openModal() {
  editingProjectId = null;
  const title = document.querySelector("#project-modal-title");
  const eyebrow = document.querySelector("#project-modal .eyebrow");
  if (title) title.textContent = "Create project";
  if (eyebrow) eyebrow.textContent = "NEW PROJECT";
  modal.classList.add("open");
  modal.setAttribute("aria-hidden", "false");
  document.querySelector("#new-project-name").focus();
}

function openProjectModal(id) {
  const project = projects.find((item) => item.id === id);
  if (!project) return;
  editingProjectId = id;
  document.querySelector("#project-modal-title").textContent = "Edit project";
  document.querySelector("#project-modal .eyebrow").textContent = "PROJECT SETTINGS";
  document.querySelector("#new-project-name").value = project.name;
  document.querySelector("#new-project-description").value = project.description;
  document.querySelector("#new-project-status").value = project.status;
  modal.classList.add("open");
  modal.setAttribute("aria-hidden", "false");
  document.querySelector("#new-project-name").focus();
}

function closeModal() {
  modal.classList.remove("open");
  modal.setAttribute("aria-hidden", "true");
  editingProjectId = null;
  document.querySelector("#create-project-form").reset();
  document.querySelector(".create-project-button").focus();
}

document.querySelector(".create-project-button").addEventListener("click", openModal);
document.querySelector(".project-modal-close").addEventListener("click", closeModal);
document.querySelector(".project-modal-cancel").addEventListener("click", closeModal);
document.querySelector(".project-modal-backdrop").addEventListener("click", closeModal);

document.querySelector("#create-project-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const name = document.querySelector("#new-project-name").value.trim();
  const description = document.querySelector("#new-project-description").value.trim();
  const status = document.querySelector("#new-project-status").value;
  if (!name || !description) return;

  if (editingProjectId) {
    const project = projects.find((item) => item.id === editingProjectId);
    if (project) {
      project.name = name;
      project.description = description;
      project.status = status;
      project.date = "Updated just now";
    }
  } else {
    projects.unshift({
      id: `${Date.now()}-${name.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`,
      name,
      description,
      status,
      date: "Created just now",
    });
  }
  saveProjects();
  closeModal();
  activeFilter = "all";
  document.querySelector(".filter-button.active")?.classList.remove("active");
  document.querySelector('[data-filter="all"]').classList.add("active");
  searchInput.value = "";
  renderProjects();
});

const detailsModal = document.querySelector("#project-details-modal");

function closeDetails() {
  detailsModal.classList.remove("open");
  detailsModal.setAttribute("aria-hidden", "true");
  viewingProjectId = null;
}

function openDetails(id) {
  const project = projects.find((item) => item.id === id);
  if (!project) return;
  viewingProjectId = id;
  document.querySelector("#project-details-title").textContent = project.name;
  document.querySelector(".project-details-description").textContent = project.description;
  document.querySelector(".project-details-status").textContent = statusLabel(project.status);
  document.querySelector(".project-details-date").textContent = project.date;
  detailsModal.classList.add("open");
  detailsModal.setAttribute("aria-hidden", "false");
  document.querySelector(".project-details-close").focus();
}

document.querySelector(".project-details-close").addEventListener("click", closeDetails);
document.querySelector(".project-details-backdrop").addEventListener("click", closeDetails);
document.querySelector(".project-details-edit").addEventListener("click", () => {
  const id = viewingProjectId;
  closeDetails();
  if (id) openProjectModal(id);
});
document.querySelector(".project-details-open").addEventListener("click", () => {
  const id = viewingProjectId;
  const project = projects.find((item) => item.id === id);
  closeDetails();
  if (project) alert(`Opening "${project.name}"`);
});
document.querySelector(".project-details-delete").addEventListener("click", () => {
  const id = viewingProjectId;
  const project = projects.find((item) => item.id === id);
  if (!project) return;
  if (confirm(`Delete "${project.name}"?`)) {
    projects = projects.filter((item) => item.id !== id);
    saveProjects();
    closeDetails();
    renderProjects();
  }
});

document.querySelector(".mobile-menu").addEventListener("click", () => {
  document.querySelector("#sidebar").classList.toggle("open");
});

document.querySelector(".theme-toggle").addEventListener("click", () => {
  document.body.classList.toggle("dark");
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    if (modal.classList.contains("open")) closeModal();
    if (detailsModal.classList.contains("open")) closeDetails();
    grid.querySelectorAll(".project-action-menu.open").forEach((openMenu) => openMenu.classList.remove("open"));
    document.querySelector("#sidebar").classList.remove("open");
  }
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    searchInput.focus();
  }
});

document.addEventListener("click", (event) => {
  if (!event.target.closest(".project-actions")) {
    grid.querySelectorAll(".project-action-menu.open").forEach((openMenu) => openMenu.classList.remove("open"));
  }
});

renderProjects();
