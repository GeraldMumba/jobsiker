document.addEventListener("DOMContentLoaded", () => {
  const toggle = document.querySelector("[data-mobile-menu-toggle]");
  const menu = document.querySelector("[data-mobile-menu]");
  if (toggle && menu) {
    toggle.addEventListener("click", () => {
      const expanded = toggle.getAttribute("aria-expanded") === "true";
      toggle.setAttribute("aria-expanded", String(!expanded));
      menu.hidden = expanded;
    });
  }

  document.querySelectorAll("[data-dismiss]").forEach((button) => {
    button.addEventListener("click", () => button.closest("[data-message]")?.remove());
  });

  const search = document.querySelector("[data-live-search]");
  const cards = [...document.querySelectorAll("[data-opportunity-card]")];
  if (search && cards.length) {
    search.addEventListener("input", () => {
      const term = search.value.trim().toLowerCase();
      cards.forEach((card) => {
        card.hidden = !card.textContent.toLowerCase().includes(term);
      });
    });
  }
});
