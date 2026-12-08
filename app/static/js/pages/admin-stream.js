// Live stream page: broker health, the stream simulator and the decision feed.
import { api } from "../api.js";
import { motionEnabled } from "../animations.js";
import { clearErrors, setLoading, showApiError } from "../forms.js";
import { startLiveFeed } from "../components/live-feed.js";
import { toast } from "../components/toast.js";
import { escapeHtml } from "../components/time.js";

const HEALTH_MS = 5000;

function pulse(stageKey) {
  const dot = document.querySelector(`[data-stage="${stageKey}"] [data-stage-dot]`);
  if (!dot) return;
  dot.classList.add("!bg-lime");
  if (motionEnabled()) {
    window.gsap.fromTo(dot, { scale: 2.4, opacity: 1 }, { scale: 1, duration: 0.6, ease: "power2.out", onComplete: () => dot.classList.remove("!bg-lime") });
  } else window.setTimeout(() => dot.classList.remove("!bg-lime"), 600);
}

function setStage(key, value, caption) {
  const stage = document.querySelector(`[data-stage="${key}"]`);
  if (!stage) return;
  const valueEl = stage.querySelector("[data-stage-value]");
  if (valueEl.textContent !== String(value)) {
    valueEl.textContent = value;
    pulse(key);
  }
  stage.querySelector("[data-stage-caption]").textContent = caption;
}

function renderHealth(container, health) {
  const topics = health.topics.length
    ? `<div class="table-wrap mt-4 rounded-xl border border-line"><table class="table !min-w-0"><thead><tr><th>Topic</th><th class="text-right">Published</th><th class="text-right">Consumed here</th></tr></thead><tbody>${
      health.topics.map((topic) => `<tr><td class="num text-[0.8125rem]">${escapeHtml(topic.name)}</td><td class="td-num">${topic.published}</td><td class="td-num">${topic.consumed ?? "—"}</td></tr>`).join("")
    }</tbody></table></div>`
    : '<p class="caption mt-4">No topics have carried messages yet.</p>';
  container.innerHTML = `
    <dl class="dl">
      <dt>Backend</dt><dd>${health.backend === "kafka" ? "Apache Kafka" : escapeHtml(health.backend)}</dd>
      <dt>Connection</dt><dd><span class="badge badge-dot ${health.connected ? "badge-good" : "badge-bad"}">${health.connected ? "Connected" : "Unreachable"}</span></dd>
      <dt>Bootstrap</dt><dd class="num">${escapeHtml(health.bootstrap)}</dd>
      ${health.group_id ? `<dt>Consumer group</dt><dd class="num">${escapeHtml(health.group_id)}</dd>` : ""}
      <dt>Detector</dt><dd>${health.worker_running ? "Consuming inside the web process" : "External worker (python worker.py)"}</dd>
      <dt>Waiting to be scored</dt><dd class="num">${health.queued}</dd>
    </dl>
    ${health.error ? `<p class="alert alert-bad mt-4"><span>${escapeHtml(health.error)}</span></p>` : ""}
    ${topics}`;

  const [transactions, decisions] = [health.topics.find((t) => t.name.includes("transactions")), health.topics.find((t) => t.name.includes("decisions"))];
  setStage("publish", transactions?.published ?? 0, "messages published");
  setStage("broker", health.queued, `queued · ${health.backend === "kafka" ? "Apache Kafka" : health.backend}`);
  setStage("model", transactions?.consumed ?? "—", "transactions scored here");
  setStage("decision", decisions?.published ?? 0, "decision events stored");
}

export function init() {
  const healthBox = document.querySelector("[data-health]");
  const form = document.querySelector("[data-sim-form]");
  const startButton = form.querySelector("[data-sim-start]");
  const stopButton = form.querySelector("[data-sim-stop]");
  const badge = document.querySelector("[data-sim-badge]");
  const progress = form.querySelector("[data-sim-progress]");
  const respond = form.querySelector("[data-sim-respond]");
  let wasRunning = false;

  async function loadHealth(manual = false) {
    try {
      const health = await api("/api/admin/stream");
      renderHealth(healthBox, health);
      if (manual) toast("Broker status refreshed.", "info", { duration: 2000 });
    } catch (error) {
      healthBox.innerHTML = `<p class="alert alert-bad"><span>${escapeHtml(error.message)}</span></p>`;
    }
  }

  function renderSimulator(sim) {
    badge.textContent = sim.running ? "Running" : "Idle";
    badge.className = `badge ${sim.running ? "badge-good badge-dot badge-live" : "badge-neutral"}`;
    progress.classList.toggle("hidden", !sim.running && !sim.sent);
    form.querySelector("[data-sim-count]").textContent = `${sim.sent} / ${sim.total}`;
    form.querySelector("[data-sim-bar]").style.transform = `scaleX(${sim.total ? Math.min(sim.sent / sim.total, 1) : 0})`;
    progress.querySelector("span").textContent = sim.running ? "Publishing…" : "Last run";
    startButton.disabled = sim.running;
    stopButton.classList.toggle("hidden", !sim.running);
    if (wasRunning && !sim.running) {
      if (sim.error) toast(`Simulator stopped: ${sim.error}`, "error");
      else toast(`Simulation finished: ${sim.sent} transactions published.`, "success");
      loadHealth();
    }
    wasRunning = sim.running;
  }
  renderSimulator({ running: false, sent: 0, total: 0 });

  const fraud = form.elements.fraud_percent;
  fraud.addEventListener("input", () => { form.querySelector("[data-sim-fraud-value]").textContent = `${fraud.value}%`; });
  respond.addEventListener("click", () => respond.setAttribute("aria-checked", String(respond.getAttribute("aria-checked") !== "true")));

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearErrors(form);
    setLoading(startButton, true);
    try {
      const data = await api("/api/admin/simulator", { method: "POST", body: {
        total: form.elements.total.value, rate: form.elements.rate.value, fraud_percent: fraud.value,
        respond: respond.getAttribute("aria-checked") === "true",
      } });
      setLoading(startButton, false);
      renderSimulator(data.simulator);
      toast("Simulation started. Watch the feed.", "success");
    } catch (error) {
      setLoading(startButton, false);
      showApiError(form, error);
    }
  });

  stopButton.addEventListener("click", async () => {
    try { await api("/api/admin/simulator", { method: "DELETE" }); toast("Stopping the simulator…", "info"); }
    catch (error) { toast(error.message, "error"); }
  });
  document.querySelector("[data-refresh-health]").addEventListener("click", () => loadHealth(true));

  loadHealth();
  window.setInterval(() => { if (!document.hidden) loadHealth(); }, HEALTH_MS);
  startLiveFeed(document.querySelector("[data-live-feed]"), { onData: (data) => renderSimulator(data.simulator) });
}
