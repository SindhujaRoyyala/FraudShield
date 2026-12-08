// Reports: generate a PDF/CSV report and manage the generated files.
import { api } from "../api.js";
import { clearErrors, setFieldError, setLoading, showApiError } from "../forms.js";
import { confirmDialog } from "../components/modal.js";
import { flashNext, toast } from "../components/toast.js";

const isoDate = (date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;

export function init() {
  const form = document.querySelector("[data-report-form]");
  const from = form.elements.date_from;
  const to = form.elements.date_to;

  const setRange = (days) => {
    const end = new Date();
    const start = new Date();
    start.setDate(end.getDate() - (days - 1));
    from.value = isoDate(start);
    to.value = isoDate(end);
  };
  setRange(7);
  to.max = isoDate(new Date());

  const chips = form.querySelectorAll("[data-report-range]");
  chips.forEach((chip) => {
    chip.addEventListener("click", () => {
      setRange(Number(chip.dataset.reportRange));
      chips.forEach((other) => other.classList.toggle("is-active", other === chip));
      clearErrors(form);
    });
  });
  chips[1].classList.add("is-active");
  [from, to].forEach((input) => input.addEventListener("input", () => chips.forEach((chip) => chip.classList.remove("is-active"))));

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearErrors(form);
    let valid = true;
    if (!from.value) { setFieldError(form, "date_from", "Choose a start date."); valid = false; }
    if (!to.value) { setFieldError(form, "date_to", "Choose an end date."); valid = false; }
    if (valid && from.value > to.value) { setFieldError(form, "date_to", "End date must be on or after the start date."); valid = false; }
    if (!valid) return;

    const button = form.querySelector('[type="submit"]');
    setLoading(button, true);
    try {
      const data = await api("/api/admin/reports", { method: "POST", body: {
        fmt: form.elements.fmt.value, date_from: from.value, date_to: to.value, status: form.elements.status.value,
      } });
      flashNext(`${data.message} ${data.report.row_count} transaction(s) included.`, "success");
      window.location.reload();
    } catch (error) {
      showApiError(form, error);
      setLoading(button, false);
    }
  });

  document.querySelectorAll("[data-report-delete]").forEach((button) => {
    button.addEventListener("click", async () => {
      const row = button.closest("[data-report]");
      const ok = await confirmDialog({ title: "Delete this report?", text: "The generated file is removed permanently.", confirmLabel: "Delete" });
      if (!ok) return;
      try {
        await api(`/api/admin/reports/${row.dataset.report}`, { method: "DELETE" });
        row.remove();
        if (!document.querySelector("[data-report]")) {
          document.querySelector("[data-report-table]").classList.add("hidden");
          document.querySelector("[data-report-empty]").classList.remove("hidden");
        }
        toast("Report deleted.", "success");
      } catch (error) { toast(error.message, "error"); }
    });
  });
}
