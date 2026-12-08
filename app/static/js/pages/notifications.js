// Alerts inbox: mark read and delete, with the unread badge kept in sync.
import { api } from "../api.js";
import { motionEnabled } from "../animations.js";
import { toast } from "../components/toast.js";

function markRowRead(row) {
  row.dataset.read = "1";
  row.classList.remove("bg-lime-soft/30");
  row.querySelector("[data-unread-marker]")?.remove();
  row.querySelector("[data-mark-read]")?.remove();
}

export function init() {
  const list = document.querySelector("[data-notification-list]");
  document.addEventListener("notifications:read-all", () => {
    list?.querySelectorAll("[data-notification]").forEach(markRowRead);
    document.querySelectorAll("button[data-read-all]").forEach((button) => { button.disabled = true; });
    toast("All alerts marked as read.", "success");
  });
  if (!list) return;

  const syncUnread = async () => {
    const { setUnread } = await import("../components/bell.js");
    setUnread(list.querySelectorAll('[data-notification][data-read="0"]').length);
  };

  list.addEventListener("click", async (event) => {
    const row = event.target.closest("[data-notification]");
    if (!row) return;
    const id = row.dataset.notification;
    try {
      if (event.target.closest("[data-mark-read]")) {
        await api(`/api/notifications/${id}`, { method: "PATCH", body: { is_read: true } });
        markRowRead(row);
        syncUnread();
      } else if (event.target.closest("[data-delete-notification]")) {
        await api(`/api/notifications/${id}`, { method: "DELETE" });
        const remove = () => {
          row.remove();
          syncUnread();
          if (!list.querySelector("[data-notification]")) window.location.reload();
        };
        if (motionEnabled()) window.gsap.to(row, { opacity: 0, x: 24, duration: 0.25, ease: "power2.in", onComplete: remove });
        else remove();
      }
    } catch (error) { toast(error.message, "error"); }
  });
}
