// Transaction detail (admin): manually block a payment that is awaiting OTP.
import { api } from "../api.js";
import { setLoading } from "../forms.js";
import { confirmDialog } from "../components/modal.js";
import { flashNext, toast } from "../components/toast.js";

export function init() {
  document.querySelectorAll("[data-block-transaction]").forEach((button) => {
    button.addEventListener("click", async () => {
      const ok = await confirmDialog({ title: "Block this transaction?", text: "The payment is blocked immediately and the customer is notified. This cannot be undone.", confirmLabel: "Block transaction" });
      if (!ok) return;
      setLoading(button, true);
      try {
        const data = await api(`/api/admin/transactions/${encodeURIComponent(button.dataset.blockTransaction)}/block`, { method: "POST" });
        flashNext(data.message, "success");
        window.location.reload();
      } catch (error) {
        toast(error.message, "error");
        setLoading(button, false);
      }
    });
  });
}
