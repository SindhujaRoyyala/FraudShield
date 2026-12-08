// Send money: submit a payment, follow it through the stream and the model in
// real time, and handle the alert -> OTP -> approve/block branch.
import { api } from "../api.js";
import { motionEnabled } from "../animations.js";
import { clearErrors, setFieldError, setLoading, shake, showApiError } from "../forms.js";
import { closeModal, confirmDialog, openModal } from "../components/modal.js";
import { toast } from "../components/toast.js";
import { money, percent } from "../components/time.js";

const POLL_MS = 600;
const STEP_GAP_MS = 380; // keeps each stage visible even when the pipeline answers instantly
const RING_LENGTH = 56.55;
const CHECK = '<svg class="h-3.5 w-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>';
const ICONS = {
  good: '<svg class="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>',
  warn: '<svg class="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 5v14M16 5v14"/></svg>',
  bad: '<svg class="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="m5.7 5.7 12.6 12.6"/></svg>',
};
const TONES = { good: "bg-lime text-forest-900", warn: "bg-[#F6C768] text-forest-950", bad: "bg-[#FF9A85] text-forest-950" };

const sleep = (ms) => new Promise((resolve) => window.setTimeout(resolve, ms));

export function init() {
  const root = document.querySelector("[data-send-root]");
  if (!root) return;
  const $ = (selector) => root.querySelector(selector);
  const form = $("[data-send-form]");
  const modal = document.getElementById("otp-modal");
  const cells = Array.from(modal.querySelectorAll("[data-otp-cell]"));
  const otpRow = modal.querySelector("[data-otp-row]");
  const otpSubmit = modal.querySelector("[data-otp-submit]");
  const otpError = modal.querySelector("[data-otp-error]");
  const pinModal = document.getElementById("pin-modal");
  const pinCells = Array.from(pinModal.querySelectorAll("[data-pin-cell]"));
  const pinRow = pinModal.querySelector("[data-pin-row]");
  const pinSubmit = pinModal.querySelector("[data-pin-submit]");
  const pinError = pinModal.querySelector("[data-pin-error]");
  const pinToggle = pinModal.querySelector("[data-pin-toggle]");
  const hasPin = root.dataset.hasPin === "1";

  const state = { balance: Number(root.dataset.balance), reference: null, txn: null, shown: new Set(), timer: null, expiresAt: 0, ttl: 0, busy: false, pendingPayload: null };

  // ---------------------------------------------------------------- tracker
  function resetTracker() {
    state.shown.clear();
    $("[data-track-idle]").classList.add("hidden");
    $("[data-track-steps]").classList.remove("hidden");
    $("[data-track-result]").classList.add("hidden");
    root.querySelectorAll("[data-track-step]").forEach((step) => {
      step.dataset.state = "waiting";
      step.querySelector("[data-track-dot]").className = "flex h-7 w-7 items-center justify-center rounded-full border border-white/20 text-white/40 transition-colors duration-300";
      step.querySelector("[data-track-dot]").innerHTML = '<span class="h-1.5 w-1.5 rounded-full bg-current"></span>';
      step.querySelector("[data-track-title]").className = "text-sm font-semibold text-white/50 transition-colors duration-300";
      step.querySelector("[data-track-detail]").textContent = "";
      const line = step.querySelector("[data-track-line]");
      if (line) line.style.transform = "scaleY(0)";
    });
  }

  async function markStep(key, detail, tone = "good", title = null) {
    if (state.shown.has(key)) return;
    if (state.shown.size) await sleep(STEP_GAP_MS);
    state.shown.add(key);
    const step = $(`[data-track-step="${key}"]`);
    const dot = step.querySelector("[data-track-dot]");
    step.dataset.state = "done";
    dot.className = `flex h-7 w-7 items-center justify-center rounded-full ${TONES[tone]}`;
    dot.innerHTML = CHECK;
    const heading = step.querySelector("[data-track-title]");
    heading.className = "text-sm font-semibold text-white";
    if (title) heading.textContent = title;
    step.querySelector("[data-track-detail]").textContent = detail;
    const previousLine = step.previousElementSibling?.querySelector("[data-track-line]");
    if (motionEnabled()) {
      if (previousLine) window.gsap.to(previousLine, { scaleY: 1, duration: 0.3, ease: "power2.out" });
      window.gsap.fromTo(dot, { scale: 0.4 }, { scale: 1, duration: 0.5, ease: "back.out(2.6)" });
      window.gsap.fromTo(step.querySelector(".pb-5"), { opacity: 0.4, x: -6 }, { opacity: 1, x: 0, duration: 0.4 });
    } else if (previousLine) previousLine.style.transform = "scaleY(1)";
  }

  function setActive(key) {
    const step = $(`[data-track-step="${key}"]`);
    if (!step || step.dataset.state !== "waiting") return;
    step.dataset.state = "active";
    step.querySelector("[data-track-dot]").innerHTML = '<span class="spinner !h-3.5 !w-3.5 text-lime"></span>';
    step.querySelector("[data-track-title]").className = "text-sm font-semibold text-white/80";
  }

  function showResult(tone, title, text, { reasons = [], otp = false } = {}) {
    const panel = $("[data-track-result]");
    const wasHidden = panel.classList.contains("hidden");
    panel.classList.remove("hidden");
    const icon = panel.querySelector("[data-result-icon]");
    icon.className = `flex h-11 w-11 shrink-0 items-center justify-center rounded-full ${TONES[tone]}`;
    icon.innerHTML = ICONS[tone];
    panel.querySelector("[data-result-title]").textContent = title;
    panel.querySelector("[data-result-text]").textContent = text;
    const list = panel.querySelector("[data-result-reasons]");
    list.classList.toggle("hidden", !reasons.length);
    list.replaceChildren(...reasons.map((reason) => Object.assign(document.createElement("li"), { textContent: `• ${reason}` })));
    panel.querySelector("[data-open-otp]").classList.toggle("hidden", !otp);
    panel.querySelector("[data-new-payment]").classList.toggle("hidden", otp);
    const link = panel.querySelector("[data-result-link]");
    link.classList.remove("hidden");
    link.href = `/app/transactions/${encodeURIComponent(state.reference)}`;
    if (motionEnabled()) {
      if (wasHidden) window.gsap.from(panel, { opacity: 0, y: 14, duration: 0.5, ease: "power3.out" });
      window.gsap.fromTo(icon, { scale: 0.3, rotation: -20 }, { scale: 1, rotation: 0, duration: 0.6, ease: "back.out(2.2)" });
    }
  }

  function updateBalance(balance) {
    if (typeof balance !== "number") return;
    state.balance = balance;
    root.querySelectorAll("[data-balance-text]").forEach((el) => { el.textContent = money(balance); });
  }

  // --------------------------------------------------------------- pipeline
  async function render(txn, extra = {}) {
    state.txn = txn;
    $("[data-track-ref]").textContent = txn.reference;
    await markStep("submitted", `${money(txn.amount)} to ${txn.counterparty_name}`);

    if (txn.stream_backend) {
      const where = { kafka: "Apache Kafka" }[txn.stream_backend] || txn.stream_backend;
      const offset = txn.stream_offset === null ? "" : ` · partition ${txn.stream_partition} · offset ${txn.stream_offset}`;
      await markStep("streamed", where + offset);
    } else setActive("streamed");

    if (txn.prediction) {
      const speed = txn.detection_ms === null ? "" : ` · decided in ${txn.detection_ms} ms`;
      await markStep("scored", `Fraud probability ${percent(txn.fraud_probability)} against a ${percent(txn.threshold, 0)} threshold${speed}`,
        txn.prediction === "suspicious" ? "warn" : "good");
    } else if (txn.stream_backend && txn.status === "queued") setActive("scored");

    if (txn.status === "approved") {
      const viaOtp = txn.verification_status === "verified";
      await markStep("decision", viaOtp ? "OTP verified" : "Predicted non-fraud", "good", "Approved");
      showResult("good", viaOtp ? "Verified and sent" : "Approved automatically",
        `${money(txn.amount)} is on its way to ${txn.counterparty_name}.`);
      finish();
    } else if (txn.status === "pending_otp") {
      await markStep("decision", "Alert sent · waiting for your one-time code", "warn", "Paused for verification");
      showResult("warn", "We paused this payment", "It looks unusual for your account. Enter the code we sent to release it.",
        { reasons: txn.risk_factors, otp: true });
      const sendButton = form?.querySelector("[data-send-submit]");
      if (sendButton) { setLoading(sendButton, false); sendButton.disabled = true; } // one payment at a time
      startChallenge(txn, extra.otp_message);
    } else if (txn.status === "blocked") {
      await markStep("decision", txn.decision_reason || "Blocked", "bad", "Blocked");
      showResult("bad", "Payment blocked", `${txn.decision_reason}. No money left your account.`);
      finish();
    } else if (txn.status === "failed") {
      await markStep("decision", txn.decision_reason || "Failed", "bad", "Failed");
      showResult("bad", "Payment failed", txn.decision_reason || "The payment could not be processed.");
      finish();
    }
  }

  function finish() {
    stopChallenge();
    closeModal("otp-modal");
    state.busy = false;
    if (form) setLoading(form.querySelector("[data-send-submit]"), false);
  }

  async function follow(reference) {
    state.reference = reference;
    let failures = 0;
    for (;;) {
      if (state.reference !== reference) return;
      try {
        const data = await api(`/api/transactions/${encodeURIComponent(reference)}`);
        failures = 0;
        updateBalance(data.balance);
        await render(data.transaction, data);
        if (data.transaction.status !== "queued") return;
      } catch (error) {
        failures += 1;
        if (failures >= 5) {
          showResult("bad", "Lost connection", `${error.message} Your payment is safe — check Transactions for its status.`);
          finish();
          return;
        }
      }
      await sleep(POLL_MS);
    }
  }

  // -------------------------------------------------------------------- OTP
  function stopChallenge() {
    window.clearInterval(state.timer);
    state.timer = null;
  }

  function startChallenge(txn, otpMessage) {
    const otp = txn.otp;
    if (!otp || otp.status !== "pending") return;
    modal.querySelector("[data-otp-amount]").textContent = money(txn.amount);
    modal.querySelector("[data-otp-payee]").textContent = txn.counterparty_name;
    modal.querySelector("[data-otp-reasons]").replaceChildren(
      ...txn.risk_factors.slice(0, 4).map((reason) => Object.assign(document.createElement("li"), { textContent: `• ${reason}` })));
    updateAttempts(otp);

    const sms = modal.querySelector("[data-sms-preview]");
    const code = otpMessage?.match(/verification code is (\d{6})/)?.[1];
    sms.classList.toggle("hidden", !otpMessage);
    if (otpMessage) {
      sms.querySelector("[data-sms-text]").textContent = otpMessage;
      const fill = sms.querySelector("[data-sms-fill]");
      fill.hidden = !code;
      fill.onclick = () => { setCode(code); };
    }

    if (!state.timer) {
      state.ttl = Math.max(otp.seconds_left, 1);
      state.expiresAt = Date.now() + otp.seconds_left * 1000;
      const ring = modal.querySelector("[data-otp-ring]");
      const label = modal.querySelector("[data-otp-timer]");
      const tick = () => {
        const left = Math.max(Math.ceil((state.expiresAt - Date.now()) / 1000), 0);
        label.textContent = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
        ring.style.strokeDashoffset = String(RING_LENGTH * (1 - left / state.ttl));
        ring.style.stroke = left <= 15 ? "#B93822" : "#1C6B50";
        if (left <= 0) {
          stopChallenge();
          follow(txn.reference); // the server has blocked it; fetch the verdict
        }
      };
      tick();
      state.timer = window.setInterval(tick, 500);
    }
    if (!modal.classList.contains("is-open")) {
      clearCode();
      openModal("otp-modal");
      if (sms && otpMessage && motionEnabled()) window.gsap.from(sms, { opacity: 0, y: 16, duration: 0.5, delay: 0.5, ease: "back.out(1.6)" });
    }
  }

  function updateAttempts(otp) {
    modal.querySelector("[data-otp-attempts]").textContent =
      `${otp.attempts_left} of ${otp.max_attempts} attempts left. The payment is blocked if the code expires.`;
  }

  const currentCode = () => cells.map((cell) => cell.value).join("");

  function syncCells() {
    cells.forEach((cell) => cell.classList.toggle("is-filled", Boolean(cell.value)));
    otpSubmit.disabled = currentCode().length !== cells.length;
  }

  function clearCode() {
    cells.forEach((cell) => { cell.value = ""; });
    otpRow.classList.remove("is-error");
    otpError.hidden = true;
    syncCells();
  }

  function setCode(code) {
    cells.forEach((cell, index) => { cell.value = code[index] || ""; });
    otpRow.classList.remove("is-error");
    otpError.hidden = true;
    syncCells();
    if (motionEnabled()) window.gsap.fromTo(cells, { y: -6 }, { y: 0, duration: 0.35, stagger: 0.04, ease: "back.out(2.5)" });
    otpSubmit.focus();
  }

  cells.forEach((cell, index) => {
    cell.addEventListener("input", () => {
      cell.value = cell.value.replace(/\D/g, "").slice(-1);
      otpRow.classList.remove("is-error");
      syncCells();
      if (cell.value && index < cells.length - 1) cells[index + 1].focus();
    });
    cell.addEventListener("keydown", (event) => {
      if (event.key === "Backspace" && !cell.value && index > 0) cells[index - 1].focus();
      if (event.key === "ArrowLeft" && index > 0) cells[index - 1].focus();
      if (event.key === "ArrowRight" && index < cells.length - 1) cells[index + 1].focus();
    });
    cell.addEventListener("focus", () => cell.select());
    cell.addEventListener("paste", (event) => {
      const digits = (event.clipboardData.getData("text") || "").replace(/\D/g, "").slice(0, cells.length);
      if (!digits) return;
      event.preventDefault();
      setCode(digits);
    });
  });

  async function submitCode() {
    if (otpSubmit.disabled) return;
    setLoading(otpSubmit, true);
    try {
      const data = await api(`/api/transactions/${encodeURIComponent(state.reference)}/verify`, { method: "POST", body: { code: currentCode() } });
      updateBalance(data.balance);
      if (data.result === "wrong") {
        otpRow.classList.add("is-error");
        otpError.hidden = false;
        otpError.querySelector("span").textContent = data.message;
        updateAttempts(data.transaction.otp);
        shake(otpRow);
        cells.forEach((cell) => { cell.value = ""; });
        syncCells();
        cells[0].focus();
      } else {
        toast(data.message, data.result === "verified" ? "success" : "error");
        await render(data.transaction);
      }
    } catch (error) {
      if (error.status === 409) { await follow(state.reference); }
      else { otpError.hidden = false; otpError.querySelector("span").textContent = error.message; }
    } finally {
      setLoading(otpSubmit, false);
      syncCells();
    }
  }

  modal.querySelector("[data-otp-form]").addEventListener("submit", (event) => { event.preventDefault(); submitCode(); });
  otpSubmit.addEventListener("click", submitCode);

  modal.querySelector("[data-otp-reject]").addEventListener("click", async () => {
    const ok = await confirmDialog({ title: "Block this payment?", text: "If you didn't start this payment, block it now. No money will leave your account.", confirmLabel: "Yes, block it" });
    if (!ok) return;
    try {
      const data = await api(`/api/transactions/${encodeURIComponent(state.reference)}/reject`, { method: "POST" });
      toast(data.message, "success");
      await render(data.transaction);
    } catch (error) {
      if (error.status === 409) await follow(state.reference);
      else toast(error.message, "error");
    }
  });

  $("[data-open-otp]").addEventListener("click", () => {
    if (state.txn?.status === "pending_otp") { clearCode(); openModal("otp-modal"); }
  });
  $("[data-new-payment]").addEventListener("click", () => {
    state.reference = null;
    $("[data-track-steps]").classList.add("hidden");
    $("[data-track-result]").classList.add("hidden");
    $("[data-track-idle]").classList.remove("hidden");
    $("[data-track-ref]").textContent = "";
    form?.reset();
    form?.elements.amount.focus();
  });

  // ------------------------------------------------------- Transaction PIN
  const currentPin = () => pinCells.map((cell) => cell.value).join("");

  function syncPinCells() {
    pinCells.forEach((cell) => cell.classList.toggle("is-filled", Boolean(cell.value)));
    pinSubmit.disabled = currentPin().length !== pinCells.length;
  }

  function clearPin() {
    pinCells.forEach((cell) => { cell.value = ""; cell.type = "password"; });
    if (pinToggle) pinToggle.textContent = "Show PIN";
    pinRow.classList.remove("is-error");
    pinError.hidden = true;
    syncPinCells();
  }

  function setPin(digits) {
    pinCells.forEach((cell, index) => { cell.value = digits[index] || ""; });
    pinRow.classList.remove("is-error");
    pinError.hidden = true;
    syncPinCells();
    if (digits.length === pinCells.length) pinSubmit.focus();
  }

  pinCells.forEach((cell, index) => {
    cell.addEventListener("input", () => {
      cell.value = cell.value.replace(/\D/g, "").slice(-1);
      pinRow.classList.remove("is-error");
      pinError.hidden = true;
      syncPinCells();
      if (cell.value && index < pinCells.length - 1) pinCells[index + 1].focus();
    });
    cell.addEventListener("keydown", (event) => {
      if (event.key === "Backspace" && !cell.value && index > 0) pinCells[index - 1].focus();
      if (event.key === "ArrowLeft" && index > 0) pinCells[index - 1].focus();
      if (event.key === "ArrowRight" && index < pinCells.length - 1) pinCells[index + 1].focus();
      if (event.key === "Enter" && !pinSubmit.disabled) { event.preventDefault(); submitWithPin(); }
    });
    cell.addEventListener("focus", () => cell.select());
    cell.addEventListener("paste", (event) => {
      const digits = (event.clipboardData.getData("text") || "").replace(/\D/g, "").slice(0, pinCells.length);
      if (!digits) return;
      event.preventDefault();
      setPin(digits);
    });
  });

  pinToggle?.addEventListener("click", () => {
    const show = pinCells[0]?.type === "password";
    pinCells.forEach((cell) => { cell.type = show ? "text" : "password"; });
    pinToggle.textContent = show ? "Hide PIN" : "Show PIN";
  });

  async function dispatchPayment(payload, button) {
    state.busy = true;
    setLoading(button, true);
    try {
      const data = await api("/api/transactions", { method: "POST", body: payload });
      closeModal("pin-modal");
      state.pendingPayload = null;
      resetTracker();
      if (window.innerWidth < 1024) $("[data-track-steps]").scrollIntoView({ behavior: "smooth", block: "center" });
      state.reference = data.transaction.reference;
      await render(data.transaction);
      if (data.transaction.status === "queued") await follow(data.transaction.reference);
    } catch (error) {
      if (payload.pin !== undefined && (error.fields?.pin || error.status === 429)) {
        pinRow.classList.add("is-error");
        pinError.hidden = false;
        pinError.querySelector("span").textContent = error.fields?.pin || error.message;
        shake(pinRow);
        pinCells.forEach((cell) => { cell.value = ""; });
        syncPinCells();
        pinCells[0]?.focus();
        state.busy = false;
        setLoading(button, false);
        return;
      }
      closeModal("pin-modal");
      showApiError(form, error);
      state.busy = false;
      setLoading(button, false);
    }
  }

  async function submitWithPin() {
    if (pinSubmit.disabled || !state.pendingPayload || state.busy) return;
    await dispatchPayment({ ...state.pendingPayload, pin: currentPin() }, pinSubmit);
    setLoading(pinSubmit, false);
    syncPinCells();
  }

  pinModal.querySelector("[data-pin-form]").addEventListener("submit", (event) => { event.preventDefault(); submitWithPin(); });
  pinSubmit.addEventListener("click", submitWithPin);

  // ------------------------------------------------------------------- form
  if (form) {
    const amount = form.elements.amount;
    const beneficiary = form.elements.beneficiary_id;
    const hint = $("[data-beneficiary-hint]");
    const updateHint = () => {
      const option = beneficiary.selectedOptions[0];
      hint.hidden = !option?.value || option.dataset.verified === "1";
    };
    beneficiary.addEventListener("change", () => { updateHint(); setFieldError(form, "beneficiary_id", ""); });
    updateHint();

    amount.addEventListener("input", () => {
      amount.value = amount.value.replace(/[^\d.]/g, "").replace(/(\..*)\./g, "$1").replace(/(\.\d{2})\d+/, "$1");
      setFieldError(form, "amount", "");
    });
    root.querySelectorAll("[data-quick-amount]").forEach((chip) => {
      chip.addEventListener("click", () => {
        amount.value = chip.dataset.quickAmount;
        setFieldError(form, "amount", "");
        if (motionEnabled()) window.gsap.fromTo(amount, { scale: 1.02 }, { scale: 1, duration: 0.4, ease: "back.out(3)" });
      });
    });

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (state.busy) return;
      clearErrors(form);
      const value = Number(amount.value);
      let valid = true;
      if (!beneficiary.value) { setFieldError(form, "beneficiary_id", "Choose a beneficiary."); valid = false; }
      if (!amount.value || !Number.isFinite(value) || value <= 0) { setFieldError(form, "amount", "Enter an amount greater than zero."); valid = false; }
      else if (value > state.balance) { setFieldError(form, "amount", `That's more than your balance of ${money(state.balance)}.`); valid = false; }
      if (!valid) { shake(form.querySelector(".has-error")); form.querySelector(".has-error input, .has-error select")?.focus(); return; }

      const payload = {
        beneficiary_id: Number(beneficiary.value), amount: value, txn_type: form.elements.txn_type.value,
        city: form.elements.city.value, note: form.elements.note.value,
      };
      if (hasPin) {
        state.pendingPayload = payload;
        const payeeLabel = beneficiary.selectedOptions[0]?.textContent?.split("·")[0]?.trim() || "Beneficiary";
        pinModal.querySelector("[data-pin-payee]").textContent = payeeLabel;
        pinModal.querySelector("[data-pin-amount]").textContent = money(value);
        clearPin();
        openModal("pin-modal");
        window.setTimeout(() => pinCells[0]?.focus(), 50);
        return;
      }
      await dispatchPayment(payload, form.querySelector("[data-send-submit]"));
    });
  }

  // Resume a paused payment (from the dashboard or an alert).
  if (root.dataset.resume) {
    resetTracker();
    follow(root.dataset.resume);
  }
}
