// Profile: forget a recorded device.
import { api } from "../api.js";
import { confirmDialog } from "../components/modal.js";
import { toast } from "../components/toast.js";

export function init() {
  document.querySelectorAll("[data-device-forget]").forEach((button) => {
    button.addEventListener("click", async () => {
      const row = button.closest("[data-device]");
      const ok = await confirmDialog({
        title: "Forget this device?",
        text: `${button.dataset.label} will be treated as unrecognised the next time it is used, so payments from it are checked more carefully.`,
        confirmLabel: "Forget device",
      });
      if (!ok) return;
      try {
        await api(`/api/devices/${row.dataset.device}`, { method: "DELETE" });
        row.remove();
        toast("Device forgotten.", "success");
      } catch (error) { toast(error.message, "error"); }
    });
  });
}
