// Toast notifications. Also shows server flash messages and messages queued
// across a page reload (see flashNext).
import { motionEnabled } from "../animations.js";

const ICONS = {
  success: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  error: '<circle cx="12" cy="12" r="9"/><path d="m9 9 6 6M15 9l-6 6"/>',
  warning: '<path d="M12 4 2.5 20h19L12 4Z"/><path d="M12 10v4.5"/><path d="M12 17.5h.01"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><path d="M12 7.8h.01"/>',
};
const QUEUE_KEY = "fs:toast";

function dismiss(element) {
  if (!element.isConnected) return;
  if (motionEnabled()) {
    window.gsap.to(element, { opacity: 0, y: 8, scale: 0.97, duration: 0.25, ease: "power2.in", onComplete: () => element.remove() });
  } else element.remove();
}

/** @param {string} message @param {"success"|"error"|"warning"|"info"} type */
export function toast(message, type = "info", { duration = 4500 } = {}) {
  const stack = document.getElementById("toast-stack");
  if (!stack || !message) return;
  const kind = ICONS[type] ? type : "info";
  const element = document.createElement("div");
  element.className = `toast toast-${kind}`;
  element.setAttribute("role", kind === "error" ? "alert" : "status");
  element.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[kind]}</svg><p class="flex-1 leading-5"></p><button type="button" class="-mr-1 rounded-full p-1 text-white/50 transition-colors hover:text-white" aria-label="Dismiss"><svg class="h-3.5 w-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button>`;
  element.querySelector("p").textContent = message;
  element.querySelector("button").addEventListener("click", () => dismiss(element));
  stack.append(element);
  if (motionEnabled()) {
    window.gsap.from(element, { opacity: 0, y: 18, scale: 0.94, duration: 0.5, ease: "back.out(1.8)" });
  }
  window.setTimeout(() => dismiss(element), duration);
}

/** Queue a toast to show after the next page load (used before reloading). */
export function flashNext(message, type = "success") {
  try { sessionStorage.setItem(QUEUE_KEY, JSON.stringify({ message, type })); } catch { /* storage unavailable */ }
}

export function initToasts() {
  const categories = { success: "success", error: "error", danger: "error", warning: "warning", info: "info", message: "info" };
  try {
    const flashes = JSON.parse(document.getElementById("flash-data")?.textContent || "[]");
    flashes.forEach(([category, message]) => toast(message, categories[category] || "info"));
    const queued = JSON.parse(sessionStorage.getItem(QUEUE_KEY) || "null");
    if (queued) { sessionStorage.removeItem(QUEUE_KEY); toast(queued.message, queued.type); }
  } catch { /* malformed flash data is not worth breaking the page for */ }
}
