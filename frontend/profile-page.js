const storageKey = "architectai-profile";

const defaultProfile = {
  firstName: "Artem",
  lastName: "Knysh",
  email: "artem@example.com",
  phone: "+380 67 000 0000",
  role: "Software Architect",
  location: "Kyiv, Ukraine",
  about: "Architecting practical software solutions and building modern, structured applications.",
};

function readProfile() {
  try {
    return { ...defaultProfile, ...(JSON.parse(localStorage.getItem(storageKey)) || {}) };
  } catch {
    return { ...defaultProfile };
  }
}

function saveProfile(profile) {
  localStorage.setItem(storageKey, JSON.stringify(profile));
}

let profile = readProfile();

function updateProfileText() {
  const fullName = `${profile.firstName} ${profile.lastName}`.trim();
  document.querySelector("#profile-page-name").textContent = fullName;
  document.querySelector("#profile-page-email").textContent = profile.email;
  document.querySelector("#profile-page-role").textContent = profile.role;
  document.querySelector("#sidebar-profile-name").textContent = fullName;
  document.querySelector("#sidebar-profile-email").textContent = profile.email;
  document.querySelector("#profile-first-name").value = profile.firstName;
  document.querySelector("#profile-last-name").value = profile.lastName;
  document.querySelector("#profile-email").value = profile.email;
  document.querySelector("#profile-phone").value = profile.phone;
  document.querySelector("#profile-role").value = profile.role;
  document.querySelector("#profile-location").value = profile.location;
  document.querySelector("#profile-about").value = profile.about;
}

updateProfileText();

document.querySelectorAll(".profile-settings-tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelector(".profile-settings-tab.active")?.classList.remove("active");
    tab.classList.add("active");
    document.querySelectorAll(".profile-tab-panel").forEach((panel) => panel.classList.remove("active"));
    document.querySelector(`[data-profile-panel="${tab.dataset.profileTab}"]`)?.classList.add("active");
  });
});

document.querySelector("#profile-form").addEventListener("submit", (event) => {
  event.preventDefault();
  profile = {
    firstName: document.querySelector("#profile-first-name").value.trim(),
    lastName: document.querySelector("#profile-last-name").value.trim(),
    email: document.querySelector("#profile-email").value.trim(),
    phone: document.querySelector("#profile-phone").value.trim(),
    role: document.querySelector("#profile-role").value.trim(),
    location: document.querySelector("#profile-location").value.trim(),
    about: document.querySelector("#profile-about").value.trim(),
  };
  saveProfile(profile);
  updateProfileText();
  document.querySelector(".profile-save-message").textContent = "Profile changes saved.";
});

document.querySelector("#profile-form").addEventListener("reset", () => {
  setTimeout(() => {
    profile = readProfile();
    updateProfileText();
  });
});

document.querySelectorAll("#profile-edit-button,#cover-edit-button").forEach((button) => {
  button.addEventListener("click", () => {
    document.querySelector('[data-profile-tab="personal"]').click();
    document.querySelector("#profile-first-name").focus();
  });
});

document.querySelector("#profile-share-button").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(window.location.href);
    const message = document.querySelector(".profile-save-message");
    message.textContent = "Profile link copied.";
  } catch {
    document.querySelector(".profile-save-message").textContent = "Share link: " + window.location.href;
  }
});

document.querySelector(".mobile-menu").addEventListener("click", () => {
  document.querySelector("#sidebar").classList.toggle("open");
});

document.querySelector(".theme-toggle").addEventListener("click", () => {
  document.body.classList.toggle("dark");
});
