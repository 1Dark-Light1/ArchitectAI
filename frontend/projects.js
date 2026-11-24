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

const grid = document.querySelector("#projects-grid");
const searchInput = document.querySelector("#project-search");
const modal = document.querySelector("#project-modal");

function saveProjects() {
  localStorage.setItem(storageKey, JSON.stringify(projects));
}

function statusLabel(status) {
  return status === "completed" ? "Completed" : "In progress";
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
        <span class="project-icon"><svg><use href="#i-folder"/></svg></span>
        <button class="project-menu" type="button" data-delete="${project.id}" aria-label="Delete ${project.name}">•••</button>
      </div>
      <div class="project-card-copy">
        <h2>${project.name}</h2>
        <p class="project-card-description">${project.description}</p>
      </div>
      <div class="project-card-footer">
        <span class="project-status ${project.status}">${statusLabel(project.status)}</span>
        <span class="project-date"><svg><use href="#i-clock"/></svg>${project.date}</span>
      </div>
    </article>
  `).join("");

  grid.querySelectorAll("[data-delete]").forEach((button) => {
    button.addEventListener("click", () => {
      const id = button.dataset.delete;
      if (confirm("Delete this project?")) {
        projects = projects.filter((project) => project.id !== id);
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
  modal.classList.add("open");
  modal.setAttribute("aria-hidden", "false");
  document.querySelector("#new-project-name").focus();
}

function closeModal() {
  modal.classList.remove("open");
  modal.setAttribute("aria-hidden", "true");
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

  projects.unshift({
    id: `${Date.now()}-${name.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`,
    name,
    description,
    status,
    date: "Created just now",
  });
  saveProjects();
  closeModal();
  activeFilter = "all";
  document.querySelector(".filter-button.active")?.classList.remove("active");
  document.querySelector('[data-filter="all"]').classList.add("active");
  searchInput.value = "";
  renderProjects();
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
    document.querySelector("#sidebar").classList.remove("open");
  }
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    searchInput.focus();
  }
});

renderProjects();
