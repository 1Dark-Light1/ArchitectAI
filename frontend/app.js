const description = document.querySelector("#project-description");
const characterCount = document.querySelector("#character-count");
const form = document.querySelector("#project-form");
const formMessage = document.querySelector("#form-message");
const submitButton = form.querySelector(".primary-button");
const searchInput = document.querySelector("#search-input");
const sidebar = document.querySelector("#sidebar");

description.addEventListener("input", () => {
  characterCount.textContent = `${description.value.length}/2000`;
});

document.querySelectorAll(".chip:not(.more-chip)").forEach((chip) => {
  chip.addEventListener("click", () => {
    chip.classList.toggle("selected");
    chip.setAttribute("aria-pressed", chip.classList.contains("selected"));
  });
});

document.querySelector(".more-chip").addEventListener("click", (event) => {
  const chips = document.querySelector(".suggestion-chips");
  const existing = chips.querySelectorAll(".extra-chip");
  if (existing.length) {
    existing.forEach((chip) => chip.remove());
    event.currentTarget.textContent = "＋ More";
    return;
  }

  ["Analytics", "AI-powered", "Social"].forEach((label) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "chip extra-chip";
    chip.textContent = label;
    chip.setAttribute("aria-pressed", "false");
    chip.addEventListener("click", () => {
      chip.classList.toggle("selected");
      chip.setAttribute("aria-pressed", chip.classList.contains("selected"));
    });
    event.currentTarget.before(chip);
  });
  event.currentTarget.textContent = "− Less";
});

form.addEventListener("submit", (event) => {
  event.preventDefault();
  if (!description.value.trim()) {
    formMessage.textContent = "Describe your project to get started.";
    description.focus();
    return;
  }

  formMessage.textContent = "Your project description is ready. Connect an AI service to generate the technical plan.";
});

document.querySelector(".theme-toggle").addEventListener("click", () => {
  document.body.classList.toggle("dark");
});

document.querySelector(".mobile-menu").addEventListener("click", () => {
  sidebar.classList.toggle("open");
});

document.querySelectorAll(".nav-link").forEach((link) => {
  link.addEventListener("click", (event) => {
    if (link.getAttribute("href") === "projects.html") return;
    event.preventDefault();
    document.querySelector(".nav-link.active")?.classList.remove("active");
    link.classList.add("active");
    sidebar.classList.remove("open");
  });
});

document.querySelector(".help-links a[href='#examples']").addEventListener("click", (event) => {
  event.preventDefault();
  description.value = "I want to build a web application where users can create accounts, browse and filter products, add items to a shopping cart, and place secure orders.";
  description.dispatchEvent(new Event("input"));
  description.focus();
});

document.querySelector(".help-links a[href='#tips']").addEventListener("click", (event) => {
  event.preventDefault();
  formMessage.textContent = "Include who will use your project, its key features, and any important requirements such as payments or mobile support.";
  description.focus();
});

document.querySelector(".help-links a[href='#documentation']").addEventListener("click", (event) => {
  event.preventDefault();
  formMessage.textContent = "Documentation will be available when the project analysis service is connected.";
});

searchInput.addEventListener("input", () => {
  const query = searchInput.value.trim().toLowerCase();
  document.querySelectorAll(".step-card").forEach((card) => {
    card.hidden = query !== "" && !card.textContent.toLowerCase().includes(query);
  });
  document.querySelectorAll(".tech-card span").forEach((technology) => {
    technology.hidden = query !== "" && !technology.textContent.toLowerCase().includes(query);
  });
});

document.addEventListener("keydown", (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    searchInput.focus();
  }
  if (event.key === "Escape") {
    sidebar.classList.remove("open");
  }
});
