// Customer notification bell: unread badge, dropdown list and live fraud-alert toasts.
import { api } from "../api.js";
import { toast } from "./toast.js";
import { escapeHtml, relativeTime } from "./time.js";

const POLL_MS = 8000;
const DOTS = { fraud_alert: "bg-warn", otp: "bg-info", approved: "bg-good", blocked: "bg-bad", info: "bg-ink-faint" };
let latestId = 0;

export function setUnread(count) {
  document.querySelectorAll("[data-unread-badge]").forEach((badge) => { badge.hidden = !count; badge.textContent = count; });
  document.querySelectorAll("[data-unread-dot]").forEach((dot) => { dot.hidden = !count; });
}

function render(list, notifications) {
  if (!notifications.length) {
    list.innerHTML = '<p class="px-4 py-8 text-center text-sm text-ink-muted">No alerts yet.</p>';
    return;
  }
  list.innerHTML = notifications.map((note) => `
    <a href="/app/notifications" class="flex gap-3 border-b border-line/70 px-4 py-3 transition-colors last:border-b-0 hover:bg-paper ${note.is_read ? "" : "bg-lime-soft/30"}">
      <span class="mt-0.5 h-2 w-2 shrink-0 rounded-full ${DOTS[note.kind] || DOTS.info}"></span>
      <span class="min-w-0"><span class="block text-[0.8125rem] font-semibold">${escapeHtml(note.title)}</span>
      <span class="line-clamp-2 block text-xs leading-5 text-ink-muted">${escapeHtml(note.body)}</span>
      <span class="mt-0.5 block text-[0.6875rem] text-ink-faint">${relativeTime(note.created_at)}</span></span>
    </a>`).join("");
}

async function poll(announce) {
  try {
    const data = await api(`/api/notifications?after=${latestId}`);
    setUnread(data.unread);
    if (announce) {
      data.notifications.filter((n) => n.kind === "fraud_alert").forEach((n) => toast(n.body, "warning", { duration: 7000 }));
    }
    latestId = Math.max(latestId, data.latest_id);
  } catch { /* transient network errors are retried on the next tick */ }
}

export async function initBell() {
  const list = document.querySelector("[data-bell-list]");
  const dropdown = list.closest("[data-dropdown]");

  dropdown.addEventListener("dropdown:open", async () => {
    try {
      const data = await api("/api/notifications?after=0");
      render(list, data.notifications);
    } catch (error) {
      list.innerHTML = `<p class="px-4 py-8 text-center text-sm text-bad">${escapeHtml(error.message)}</p>`;
    }
  });

  document.querySelectorAll("[data-read-all]").forEach((button) => {
    button.addEventListener("click", async () => {
      try {
        await api("/api/notifications/read-all", { method: "POST" });
        setUnread(0);
        list.querySelectorAll("a").forEach((item) => item.classList.remove("bg-lime-soft/30"));
        document.dispatchEvent(new CustomEvent("notifications:read-all"));
      } catch (error) { toast(error.message, "error"); }
    });
  });

  await poll(false); // establish the baseline without replaying old alerts
  // The send page shows its own alert UI, so it skips duplicate toasts.
  const announce = document.body.dataset.page !== "customer-send";
  window.setInterval(() => { if (!document.hidden) poll(announce); }, POLL_MS);
}
