// Opens and closes the sidebar on small screens.
document.addEventListener("DOMContentLoaded", () => {
  const sidebar = document.getElementById("sidebar");
  const overlay = document.getElementById("sidebar-overlay");
  const toggle = document.getElementById("menu-toggle");
  if (!sidebar || !overlay || !toggle) return;

  const setOpen = (open) => {
    sidebar.classList.toggle("open", open);
    overlay.classList.toggle("show", open);
  };

  toggle.addEventListener("click", () => setOpen(!sidebar.classList.contains("open")));
  overlay.addEventListener("click", () => setOpen(false));
});