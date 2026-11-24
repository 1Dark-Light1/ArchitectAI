const profilePanel = document.querySelector("#profile-panel");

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
    });
  });

  profilePanel.querySelector(".profile-logout")?.addEventListener("click", closeProfile);

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && profilePanel.classList.contains("open")) {
      closeProfile();
    }
  });
}
