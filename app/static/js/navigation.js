// Navigation chrome: public navbar, mobile menu, app drawer, clickable rows, filters.
import { getLenis, motionEnabled } from "./animations.js";

function initNavbar() {
  const inner = document.querySelector("[data-navbar-inner]");
  if (!inner) return;
  const update = () => {
    const scrolled = window.scrollY > 24;
    inner.classList.toggle("bg-forest-950/90", scrolled);
    inner.classList.toggle("shadow-pop", scrolled);
    inner.classList.toggle("bg-forest-900/70", !scrolled);
  };
  update();
  window.addEventListener("scroll", update, { passive: true });
}

function initTopbar() {
  const bar = document.querySelector("[data-topbar]");
  if (!bar) return;
  const update = () => {
    const scrolled = window.scrollY > 8;
    bar.classList.toggle("border-line", scrolled);
    bar.classList.toggle("border-transparent", !scrolled);
  };
  update();
  window.addEventListener("scroll", update, { passive: true });
}

function initMobileMenu() {
  const toggle = document.querySelector("[data-mobile-menu-toggle]");
  const menu = document.querySelector("[data-mobile-menu]");
  if (!toggle || !menu) return;
  const links = menu.querySelectorAll("[data-mobile-menu-link], .btn");
  let open = false;

  const set = (next) => {
    open = next;
    toggle.setAttribute("aria-expanded", String(open));
    toggle.setAttribute("aria-label", open ? "Close menu" : "Open menu");
    if (open) {
      menu.classList.remove("hidden");
      getLenis()?.stop();
      if (motionEnabled()) {
        window.gsap.fromTo(menu, { opacity: 0 }, { opacity: 1, duration: 0.25 });
        window.gsap.fromTo(links, { opacity: 0, y: 24 }, { opacity: 1, y: 0, duration: 0.5, stagger: 0.05, delay: 0.05 });
      }
    } else {
      getLenis()?.start();
      if (motionEnabled()) window.gsap.to(menu, { opacity: 0, duration: 0.2, onComplete: () => menu.classList.add("hidden") });
      else menu.classList.add("hidden");
    }
  };
  toggle.addEventListener("click", () => set(!open));
  menu.addEventListener("click", (event) => { if (event.target.closest("a")) set(false); });
  document.addEventListener("keydown", (event) => { if (event.key === "Escape" && open) set(false); });
}

function initDrawer() {
  const drawer = document.querySelector("[data-drawer]");
  const backdrop = document.querySelector("[data-drawer-backdrop]");
  if (!drawer) return;
  const set = (open) => {
    drawer.classList.toggle("-translate-x-full", !open);
    backdrop?.classList.toggle("hidden", !open);
    if (open) getLenis()?.stop(); else getLenis()?.start();
  };
  document.querySelector("[data-drawer-open]")?.addEventListener("click", () => set(true));
  document.querySelector("[data-drawer-close]")?.addEventListener("click", () => set(false));
  backdrop?.addEventListener("click", () => set(false));
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") set(false); });
}

function initRowsAndFilters() {
  // Whole table row opens its detail page (unless a control inside it was clicked).
  document.addEventListener("click", (event) => {
    const row = event.target.closest("tr[data-href]");
    if (!row || event.target.closest("a, button, input, select, label")) return;
    window.location.assign(row.dataset.href);
  });
  document.querySelectorAll("[data-filter-form] [data-autosubmit]").forEach((control) => {
    control.addEventListener("change", () => control.form.requestSubmit());
  });
  document.querySelectorAll("[data-history-back]").forEach((button) => {
    button.addEventListener("click", () => window.history.back());
  });
}

export function initNavigation() {
  initNavbar();
  initTopbar();
  initMobileMenu();
  initDrawer();
  initRowsAndFilters();
}
