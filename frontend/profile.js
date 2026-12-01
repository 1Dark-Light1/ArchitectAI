const profilePanel = document.querySelector("#profile-panel");

try {
  const savedProfile = JSON.parse(localStorage.getItem("architectai-profile"));
  if (savedProfile) {
    const fullName = `${savedProfile.firstName || ""} ${savedProfile.lastName || ""}`.trim();
    if (fullName) {
      const nameElement = document.querySelector("#profile-name");
      const sidebarName = document.querySelector("#sidebar-profile-name");
      if (nameElement) nameElement.textContent = fullName;
      if (sidebarName) sidebarName.textContent = fullName;
    }
    if (savedProfile.email) {
      const sidebarEmail = document.querySelector("#sidebar-profile-email");
      const drawerEmail = profilePanel?.querySelector(".profile-identity p");
      if (sidebarEmail) sidebarEmail.textContent = savedProfile.email;
      if (drawerEmail) drawerEmail.textContent = savedProfile.email;
    }
  }
} catch {}

if (profilePanel) {
  const closeProfile = () => {
    profilePanel.classList.remove("open");
    profilePanel.setAttribute("aria-hidden", "true");
  };

  const openProfile = () => {
    profilePanel.classList.add("open");
    profilePanel.setAttribute("aria-hidden", "false");
    document.querySelector("#sidebar")?.classList.remove("open");
    profilePanel.querySelector(".profile-close")?.focus();
  };

  document.querySelectorAll(".open-profile,.profile-button").forEach((button) => {
    button.addEventListener("click", openProfile);
  });
  profilePanel.querySelector(".profile-close")?.addEventListener("click", closeProfile);
  profilePanel.querySelector(".profile-backdrop")?.addEventListener("click", closeProfile);

  profilePanel.querySelectorAll(".profile-menu-item").forEach((item) => {
    item.addEventListener("click", () => {
      profilePanel.querySelector(".profile-menu-item.active")?.classList.remove("active");
      item.classList.add("active");
      const label = item.textContent.toLowerCase();
      if (label.includes("overview") || label.includes("account settings")) {
        window.location.href = "profile.html";
      }
      if (label.includes("my projects")) {
        window.location.href = "projects.html";
      }
    });
  });

  profilePanel.querySelector(".profile-logout")?.addEventListener("click", closeProfile);

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && profilePanel.classList.contains("open")) {
      closeProfile();
    }
  });
}
