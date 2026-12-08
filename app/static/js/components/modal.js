// Accessible modal dialogs with spring-like enter/exit, focus trap and Esc to close.
import { getLenis, motionEnabled } from "../animations.js";

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
const stack = [];

export function openModal(id) {
  const modal = document.getElementById(id);
  if (!modal || modal.classList.contains("is-open")) return modal;
  modal.returnFocus = document.activeElement;
  modal.hidden = false;
  modal.classList.add("is-open");
  stack.push(modal);
  getLenis()?.stop();
  document.documentElement.style.overflow = "hidden";

  const panel = modal.querySelector(".modal-panel");
  if (motionEnabled()) {
    window.gsap.fromTo(modal.querySelector(".modal-backdrop"), { opacity: 0 }, { opacity: 1, duration: 0.25 });
    window.gsap.fromTo(panel, { opacity: 0, y: 28, scale: 0.96 }, { opacity: 1, y: 0, scale: 1, duration: 0.5, ease: "back.out(1.5)" });
  }
  const target = modal.querySelector("[autofocus]") || panel.querySelector('input:not([type="hidden"]):not([disabled]), select, textarea') || panel.querySelector(FOCUSABLE);
  window.setTimeout(() => target?.focus({ preventScroll: true }), 60);
  modal.dispatchEvent(new CustomEvent("modal:open"));
  return modal;
}

export function closeModal(id) {
  const modal = typeof id === "string" ? document.getElementById(id) : id;
  if (!modal || !modal.classList.contains("is-open")) return;
  const finish = () => {
    modal.classList.remove("is-open");
    modal.hidden = true;
    stack.splice(stack.indexOf(modal), 1);
    if (!stack.length) {
      getLenis()?.start();
      document.documentElement.style.overflow = "";
    }
    modal.returnFocus?.focus?.({ preventScroll: true });
    modal.dispatchEvent(new CustomEvent("modal:close"));
  };
  if (motionEnabled()) {
    window.gsap.to(modal.querySelector(".modal-backdrop"), { opacity: 0, duration: 0.2 });
    window.gsap.to(modal.querySelector(".modal-panel"), { opacity: 0, y: 16, scale: 0.97, duration: 0.2, ease: "power2.in", onComplete: finish });
  } else finish();
}

/** Promise-based confirmation using the shared #confirm-modal. */
export function confirmDialog({ title = "Are you sure?", text = "", confirmLabel = "Confirm", tone = "danger" } = {}) {
  const modal = document.getElementById("confirm-modal");
  if (!modal) return Promise.resolve(window.confirm(text || title));
  modal.querySelector("#confirm-modal-title").textContent = title;
  modal.querySelector("[data-confirm-text]").textContent = text;
  const accept = modal.querySelector("[data-confirm-accept]");
  accept.textContent = confirmLabel;
  accept.className = `btn ${tone === "danger" ? "btn-danger" : "btn-primary"}`;

  return new Promise((resolve) => {
    let result = false;
    const onAccept = () => { result = true; closeModal(modal); };
    const onClose = () => {
      accept.removeEventListener("click", onAccept);
      modal.removeEventListener("modal:close", onClose);
      resolve(result);
    };
    accept.addEventListener("click", onAccept);
    modal.addEventListener("modal:close", onClose);
    openModal("confirm-modal");
  });
}

export function initModals() {
  document.addEventListener("click", (event) => {
    const opener = event.target.closest("[data-modal-open]");
    if (opener) { openModal(opener.dataset.modalOpen); return; }
    const closer = event.target.closest("[data-modal-close]");
    if (closer) closeModal(closer.closest(".modal"));
  });

  document.addEventListener("keydown", (event) => {
    const modal = stack[stack.length - 1];
    if (!modal) return;
    if (event.key === "Escape" && !modal.hasAttribute("data-modal-locked")) { closeModal(modal); return; }
    if (event.key !== "Tab") return;
    const items = Array.from(modal.querySelectorAll(FOCUSABLE)).filter((el) => el.offsetParent !== null);
    if (!items.length) return;
    const first = items[0];
    const last = items[items.length - 1];
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  });
}
