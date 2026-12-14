document.addEventListener("DOMContentLoaded", () => {
  const toggle = document.querySelector("[data-mobile-menu-toggle]");
  const menu = document.querySelector("[data-mobile-menu]");
  if (toggle && menu) {
    const closeMenu = () => {
      toggle.setAttribute("aria-expanded", "false");
      menu.hidden = true;
    };

    toggle.addEventListener("click", () => {
      const expanded = toggle.getAttribute("aria-expanded") === "true";
      toggle.setAttribute("aria-expanded", String(!expanded));
      menu.hidden = expanded;
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !menu.hidden) {
        closeMenu();
        toggle.focus();
      }
    });

    document.addEventListener("click", (event) => {
      if (!menu.hidden && !menu.contains(event.target) && !toggle.contains(event.target)) {
        closeMenu();
      }
    });
  }

  document.querySelectorAll("[data-dismiss]").forEach((button) => {
    button.addEventListener("click", () => button.closest("[data-message]")?.remove());
  });

  const search = document.querySelector("[data-live-search]");
  const cards = [...document.querySelectorAll("[data-opportunity-card]")];
  const emptyNotice = document.querySelector("[data-live-search-empty]");
  if (search && cards.length) {
    search.addEventListener("input", () => {
      const term = search.value.trim().toLowerCase();
      let visibleCount = 0;
      cards.forEach((card) => {
        const match = card.textContent.toLowerCase().includes(term);
        card.hidden = !match;
        if (match) visibleCount += 1;
      });
      if (emptyNotice) {
        emptyNotice.hidden = visibleCount > 0;
      }
    });
  }

  document.querySelectorAll("[data-auto-submit]").forEach((select) => {
    select.addEventListener("change", () => {
      select.closest("form")?.submit();
    });
  });

  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      const message = form.getAttribute("data-confirm");
      if (message && !window.confirm(message)) {
        event.preventDefault();
      }
    });
  });

  const filterToggle = document.querySelector("[data-filter-toggle]");
  const filterBody = document.querySelector("[data-filter-body]");
  if (filterToggle && filterBody) {
    filterToggle.addEventListener("click", () => {
      const isOpen = filterBody.classList.toggle("is-open");
      filterToggle.setAttribute("aria-expanded", String(isOpen));
      filterToggle.textContent = isOpen ? "Hide filters" : "Filters";
    });
  }
});
