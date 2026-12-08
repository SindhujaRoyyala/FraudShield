// Dropdown menus: animated open/close, outside click and Esc to dismiss.
import { motionEnabled } from "../animations.js";

let current = null;

function setOpen(dropdown, open) {
  const menu = dropdown.querySelector("[data-dropdown-menu]");
  const toggle = dropdown.querySelector("[data-dropdown-toggle]");
  toggle.setAttribute("aria-expanded", String(open));
  if (open) {
    if (current && current !== dropdown) setOpen(current, false);
    current = dropdown;
    menu.style.visibility = "visible";
    if (motionEnabled()) window.gsap.fromTo(menu, { opacity: 0, y: -6, scale: 0.96 }, { opacity: 1, y: 0, scale: 1, duration: 0.32, ease: "back.out(1.7)" });
    else menu.style.opacity = "1";
    dropdown.dispatchEvent(new CustomEvent("dropdown:open"));
  } else {
    if (current === dropdown) current = null;
    const hide = () => { menu.style.visibility = "hidden"; menu.style.opacity = "0"; };
    if (motionEnabled()) window.gsap.to(menu, { opacity: 0, y: -4, scale: 0.98, duration: 0.15, ease: "power2.in", onComplete: hide });
    else hide();
  }
}

export function initDropdowns() {
  document.querySelectorAll("[data-dropdown]").forEach((dropdown) => {
    dropdown.querySelector("[data-dropdown-toggle]").addEventListener("click", (event) => {
      event.stopPropagation();
      setOpen(dropdown, current !== dropdown);
    });
  });
  document.addEventListener("click", (event) => {
    if (current && !current.contains(event.target)) setOpen(current, false);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && current) {
      const toggle = current.querySelector("[data-dropdown-toggle]");
      setOpen(current, false);
      toggle.focus();
    }
  });
}
