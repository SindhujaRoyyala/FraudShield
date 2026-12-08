// Beneficiaries: create, edit and delete through the JSON API.
import { api } from "../api.js";
import { motionEnabled } from "../animations.js";
import { clearErrors, setFieldError, setLoading, showApiError } from "../forms.js";
import { closeModal, confirmDialog, openModal } from "../components/modal.js";
import { flashNext, toast } from "../components/toast.js";

export function init() {
  const grid = document.querySelector("[data-beneficiary-grid]");
  const form = document.querySelector("[data-beneficiary-form]");
  const modal = document.getElementById("beneficiary-modal");
  const title = modal.querySelector("#beneficiary-modal-title");
  const submit = form.querySelector("[data-beneficiary-submit]");
  let editingId = null;

  function open(beneficiary = null) {
    editingId = beneficiary?.id ?? null;
    form.reset();
    clearErrors(form);
    title.textContent = beneficiary ? "Edit beneficiary" : "Add beneficiary";
    submit.textContent = beneficiary ? "Save changes" : "Save beneficiary";
    if (beneficiary) {
      form.elements.name.value = beneficiary.name;
      form.elements.account_number.value = beneficiary.account_number;
      form.elements.bank_name.value = beneficiary.bank_name;
      form.elements.nickname.value = beneficiary.nickname || "";
    }
    openModal("beneficiary-modal");
  }

  document.querySelectorAll("[data-beneficiary-new]").forEach((button) => button.addEventListener("click", () => open()));
  if (grid.dataset.openNew === "1") open();

  form.elements.account_number.addEventListener("input", (event) => {
    event.target.value = event.target.value.replace(/\D/g, "").slice(0, 18);
  });

  grid.addEventListener("click", async (event) => {
    const card = event.target.closest("[data-beneficiary]");
    if (!card) return;
    const beneficiary = JSON.parse(card.dataset.beneficiary);

    if (event.target.closest("[data-beneficiary-edit]")) open(beneficiary);

    if (event.target.closest("[data-beneficiary-delete]")) {
      const ok = await confirmDialog({
        title: `Remove ${beneficiary.name}?`,
        text: "They'll be removed from your saved beneficiaries. Past transactions are kept.",
        confirmLabel: "Remove",
      });
      if (!ok) return;
      try {
        await api(`/api/beneficiaries/${beneficiary.id}`, { method: "DELETE" });
        const remove = () => {
          card.remove();
          if (!grid.querySelector("[data-beneficiary]")) document.querySelector("[data-beneficiary-empty]").classList.remove("hidden");
        };
        if (motionEnabled()) window.gsap.to(card, { opacity: 0, scale: 0.94, duration: 0.25, ease: "power2.in", onComplete: remove });
        else remove();
        toast("Beneficiary removed.", "success");
      } catch (error) { toast(error.message, "error"); }
    }
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearErrors(form);
    const body = Object.fromEntries(new FormData(form).entries());
    let valid = true;
    if (body.name.trim().length < 2) { setFieldError(form, "name", "Enter the beneficiary's name."); valid = false; }
    if (!/^\d{9,18}$/.test(body.account_number)) { setFieldError(form, "account_number", "Account number must be 9–18 digits."); valid = false; }
    if (!body.bank_name) { setFieldError(form, "bank_name", "Choose a bank."); valid = false; }
    if (!valid) return;

    setLoading(submit, true);
    try {
      const data = editingId
        ? await api(`/api/beneficiaries/${editingId}`, { method: "PUT", body })
        : await api("/api/beneficiaries", { method: "POST", body });
      closeModal(modal);
      flashNext(data.message, "success");
      window.location.assign(window.location.pathname); // re-render the server-side cards
    } catch (error) {
      showApiError(form, error);
      setLoading(submit, false);
    }
  });
}
