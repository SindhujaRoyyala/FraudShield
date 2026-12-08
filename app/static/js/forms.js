// Client-side validation (mirrors the server rules) and shared form helpers.
import { confirmDialog } from "./components/modal.js";
import { motionEnabled } from "./animations.js";

const RULES = {
  required: (value) => (value.trim() ? "" : "This field is required."),
  email: (value) => (!value.trim() ? "Email is required." : /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(value.trim()) ? "" : "Enter a valid email address."),
  name: (value) => {
    const text = value.trim();
    if (!text) return "Full name is required.";
    return /^[A-Za-z][A-Za-z .'-]{1,118}$/.test(text) ? "" : "Use letters, spaces, dots, apostrophes and hyphens only.";
  },
  phone: (value) => {
    const digits = value.replace(/[\s\-()]/g, "");
    return !digits || /^\+?\d{10,14}$/.test(digits) ? "" : "Enter a valid phone number (10–14 digits).";
  },
  password: (value) => {
    if (value.length < 8) return "Password must be at least 8 characters.";
    return /[A-Za-z]/.test(value) && /\d/.test(value) ? "" : "Include at least one letter and one number.";
  },
  pin: (value) => (/^\d{4}$/.test(value.trim()) ? "" : "Enter a 4-digit numeric PIN."),
  match: (value, input) => (value === input.form.elements[input.dataset.match]?.value ? "" : (input.dataset.matchMessage || "Passwords do not match.")),
  checked: (_value, input) => (input.checked ? "" : "Please tick the box to continue."),
};

const fieldOf = (input) => input.closest(".field");

export function setFieldError(form, name, message) {
  const input = form.elements[name];
  const field = input instanceof Element ? fieldOf(input) : form.querySelector(`[data-error-for="${name}"]`)?.closest(".field");
  const slot = form.querySelector(`[data-error-for="${name}"]`);
  field?.classList.toggle("has-error", Boolean(message));
  if (input instanceof Element) input.setAttribute("aria-invalid", message ? "true" : "false");
  if (slot) {
    slot.hidden = !message;
    slot.querySelector("span").textContent = message || "";
  }
}

export function clearErrors(form) {
  form.querySelectorAll("[data-error-for]").forEach((slot) => setFieldError(form, slot.dataset.errorFor, ""));
  const banner = form.querySelector("[data-form-error]");
  if (banner) banner.hidden = true;
}

/** Show an ApiError on a form: field messages inline, anything else in the banner. */
export function showApiError(form, error) {
  const fields = error.fields || {};
  let placed = false;
  Object.entries(fields).forEach(([name, message]) => {
    if (form.querySelector(`[data-error-for="${name}"]`)) { setFieldError(form, name, message); placed = true; }
  });
  const banner = form.querySelector("[data-form-error]");
  if (banner && !placed) {
    banner.hidden = false;
    banner.querySelector("span").textContent = error.message;
  }
  const firstInvalid = form.querySelector(".has-error input, .has-error select, .has-error textarea");
  firstInvalid?.focus();
  shake(firstInvalid?.closest(".field") || banner);
}

export function shake(element) {
  if (!element || !motionEnabled()) return;
  window.gsap.fromTo(element, { x: -6 }, { x: 0, duration: 0.5, ease: "elastic.out(1.2, 0.3)", clearProps: "transform" });
}

export function setLoading(button, loading) {
  if (!button) return;
  button.classList.toggle("is-loading", loading);
  button.disabled = loading;
  button.setAttribute("aria-busy", String(loading));
}

function validateInput(input) {
  const rule = RULES[input.dataset.rule];
  if (!rule) return true;
  const message = rule(input.value, input);
  setFieldError(input.form, input.name, message);
  fieldOf(input)?.classList.toggle("is-valid", !message && input.value !== "" && input.type !== "checkbox");
  return !message;
}

function initStrengthMeter(input) {
  const meter = document.getElementById(input.dataset.strength);
  if (!meter) return;
  const bar = meter.querySelector(".meter > span");
  const label = meter.querySelector("[data-strength-label]");
  const levels = [["0%", "", ""], ["25%", "Weak", "#B93822"], ["50%", "Fair", "#A9670B"], ["75%", "Good", "#1C6B50"], ["100%", "Strong", "#1E7F4B"]];
  input.addEventListener("input", () => {
    const value = input.value;
    let score = 0;
    if (value.length >= 8) score += 1;
    if (/[A-Za-z]/.test(value) && /\d/.test(value)) score += 1;
    if (value.length >= 12) score += 1;
    if (/[^A-Za-z0-9]/.test(value) && /[a-z]/.test(value) && /[A-Z]/.test(value)) score += 1;
    if (!value) score = 0; else score = Math.max(score, 1);
    const [width, text, color] = levels[score];
    bar.style.width = width;
    bar.style.backgroundColor = color;
    label.textContent = text;
  });
}

export function initForms() {
  document.querySelectorAll("form[data-validate]").forEach((form) => {
    const inputs = Array.from(form.querySelectorAll("[data-rule]"));
    inputs.forEach((input) => {
      input.addEventListener("blur", () => validateInput(input));
      input.addEventListener("input", () => { if (fieldOf(input)?.classList.contains("has-error")) validateInput(input); });
      if (input.type === "checkbox" || input.tagName === "SELECT") input.addEventListener("change", () => validateInput(input));
    });

    let confirmed = false;
    form.addEventListener("submit", async (event) => {
      const valid = inputs.map(validateInput).every(Boolean);
      if (!valid) {
        event.preventDefault();
        const first = form.querySelector(".has-error input, .has-error select");
        first?.focus();
        shake(first?.closest(".field"));
        return;
      }
      if (form.dataset.confirmSubmit && !confirmed) {
        event.preventDefault();
        const ok = await confirmDialog({ title: "Please confirm", text: form.dataset.confirmSubmit, confirmLabel: "Yes, continue" });
        if (ok) { confirmed = true; form.requestSubmit(); }
        return;
      }
      setLoading(form.querySelector('[type="submit"]'), true);
    });
  });

  document.querySelectorAll("[data-strength]").forEach(initStrengthMeter);

  document.querySelectorAll("[data-toggle-password]").forEach((button) => {
    button.addEventListener("click", () => {
      const input = document.getElementById(button.dataset.togglePassword);
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      button.setAttribute("aria-label", show ? "Hide password" : "Show password");
      button.classList.toggle("text-forest-600", show);
    });
  });

  // A page restored from the back/forward cache must not keep a spinning button.
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) document.querySelectorAll(".btn.is-loading").forEach((button) => setLoading(button, false));
  });
}
