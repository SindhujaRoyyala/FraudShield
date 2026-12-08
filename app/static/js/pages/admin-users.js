// Users: create, activate/deactivate and delete.
import { api } from "../api.js";
import { clearErrors, setFieldError, setLoading, showApiError } from "../forms.js";
import { confirmDialog } from "../components/modal.js";
import { flashNext, toast } from "../components/toast.js";

export function init() {
  const form = document.querySelector("[data-user-form]");
  const role = form.querySelector("[data-user-role]");
  const cityField = form.querySelector("[data-user-city]");
  role.addEventListener("change", () => cityField.classList.toggle("hidden", role.value !== "customer"));

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearErrors(form);
    const body = Object.fromEntries(new FormData(form).entries());
    let valid = true;
    if (!body.full_name.trim()) { setFieldError(form, "full_name", "Full name is required."); valid = false; }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(body.email.trim())) { setFieldError(form, "email", "Enter a valid email address."); valid = false; }
    if (body.role === "customer" && !body.home_city) { setFieldError(form, "home_city", "Choose a city."); valid = false; }
    if (body.password.length < 8 || !/[A-Za-z]/.test(body.password) || !/\d/.test(body.password)) {
      setFieldError(form, "password", "At least 8 characters with a letter and a number."); valid = false;
    }
    if (!valid) return;

    const button = form.querySelector('[type="submit"]');
    setLoading(button, true);
    try {
      const data = await api("/api/admin/users", { method: "POST", body });
      flashNext(data.message, "success");
      window.location.reload();
    } catch (error) {
      showApiError(form, error);
      setLoading(button, false);
    }
  });

  document.querySelectorAll("[data-user-toggle]").forEach((toggle) => {
    toggle.addEventListener("click", async () => {
      const row = toggle.closest("[data-user]");
      const next = toggle.getAttribute("aria-checked") !== "true";
      if (!next) {
        const ok = await confirmDialog({ title: `Deactivate ${row.dataset.name}?`, text: "They won't be able to sign in until the account is reactivated.", confirmLabel: "Deactivate" });
        if (!ok) return;
      }
      toggle.setAttribute("aria-checked", String(next)); // optimistic; reverted on failure
      try {
        await api(`/api/admin/users/${row.dataset.user}`, { method: "PATCH", body: { is_active: next } });
        toast(`${row.dataset.name} ${next ? "activated" : "deactivated"}.`, "success");
      } catch (error) {
        toggle.setAttribute("aria-checked", String(!next));
        toast(error.message, "error");
      }
    });
  });

  document.querySelectorAll("[data-user-delete]").forEach((button) => {
    button.addEventListener("click", async () => {
      const row = button.closest("[data-user]");
      const ok = await confirmDialog({ title: `Delete ${row.dataset.name}?`, text: "The user, their account, beneficiaries, transactions and alerts are deleted permanently.", confirmLabel: "Delete user" });
      if (!ok) return;
      try {
        await api(`/api/admin/users/${row.dataset.user}`, { method: "DELETE" });
        row.remove();
        toast("User deleted.", "success");
      } catch (error) { toast(error.message, "error"); }
    });
  });
}
