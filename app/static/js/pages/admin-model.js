// Fraud model page: metric charts, training, dataset upload and run management.
import { api, upload } from "../api.js";
import { motionEnabled } from "../animations.js";
import { clearErrors, setFieldError, setLoading, showApiError } from "../forms.js";
import { COLORS, applyDefaults, axis, chartReady, legendHtml } from "../components/charts.js";
import { confirmDialog } from "../components/modal.js";
import { flashNext, toast } from "../components/toast.js";
import { escapeHtml } from "../components/time.js";

function renderImportance(run) {
  const container = document.querySelector("[data-importance]");
  if (!container) return;
  const top = run.metrics.feature_importance.slice(0, 10);
  const max = top[0]?.importance || 1;
  container.innerHTML = top.map((item) => `
    <div class="grid grid-cols-[minmax(0,11rem)_1fr_3.25rem] items-center gap-3 text-sm" title="${escapeHtml(item.feature)}">
      <span class="truncate font-medium">${escapeHtml(item.label)}</span>
      <span class="meter"><span style="width:${((item.importance / max) * 100).toFixed(1)}%" data-bar></span></span>
      <span class="num text-right text-[0.8125rem] text-ink-muted">${(item.importance * 100).toFixed(1)}%</span>
    </div>`).join("");
  if (motionEnabled()) {
    window.gsap.from(container.querySelectorAll("[data-bar]"), {
      scaleX: 0, duration: 0.9, ease: "power2.out", stagger: 0.05,
      scrollTrigger: { trigger: container, start: "top 90%", once: true },
    });
  }
}

function renderCharts(run) {
  if (!chartReady()) {
    document.querySelectorAll("canvas[data-chart]").forEach((canvas) => {
      canvas.closest(".chart-box").innerHTML = '<p class="flex h-full items-center justify-center text-sm text-bad">The chart library failed to load.</p>';
    });
    return;
  }
  applyDefaults();
  const { Chart } = window;
  const line = (label, data, color, extra = {}) => ({ label, data, borderColor: color, backgroundColor: color, borderWidth: 2, pointRadius: 0, pointHoverRadius: 5, pointHitRadius: 14, tension: 0.25, ...extra });

  const sweep = run.metrics.threshold_sweep;
  const series = [["F1-score", "f1", COLORS.primary], ["Precision", "precision", "#2A629B"], ["Recall", "recall", "#C98A10"]];
  document.querySelector('[data-legend="threshold"]').innerHTML =
    legendHtml([...series.map(([label, , color]) => [label, color]), [`Chosen threshold ${run.threshold.toFixed(2)}`, COLORS.ink, true]]);
  const chosen = {
    id: "chosenThreshold",
    afterDatasetsDraw(chart) {
      const x = chart.scales.x.getPixelForValue(run.threshold);
      const { top, bottom } = chart.chartArea;
      const { ctx } = chart;
      ctx.save(); ctx.setLineDash([4, 4]); ctx.strokeStyle = COLORS.ink; ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.moveTo(x, top); ctx.lineTo(x, bottom); ctx.stroke(); ctx.restore();
    },
  };
  new Chart(document.querySelector('[data-chart="threshold"]'), {
    type: "line",
    data: { datasets: series.map(([label, key, color]) => line(label, sweep.map((p) => ({ x: p.threshold, y: p[key] })), color)) },
    options: {
      interaction: { mode: "index", intersect: false },
      scales: {
        x: axis({ type: "linear", min: 0.05, max: 0.95, title: { display: true, text: "Decision threshold", color: COLORS.muted }, grid: { display: false } }),
        y: axis({ min: 0, max: 1, ticks: { stepSize: 0.25, padding: 8, color: COLORS.muted, callback: (value) => Number(value).toFixed(2) } }),
      },
      plugins: { tooltip: { callbacks: { title: (items) => `Threshold ${items[0].parsed.x.toFixed(2)}`, label: (item) => ` ${item.dataset.label}: ${item.parsed.y.toFixed(3)}` } } },
    },
    plugins: [chosen],
  });

  new Chart(document.querySelector('[data-chart="pr"]'), {
    type: "line",
    data: { datasets: [line("Precision", run.metrics.pr_curve.map((p) => ({ x: p.recall, y: p.precision })), COLORS.primary, { fill: { target: "origin", above: "rgba(28,107,80,.08)" } })] },
    options: {
      interaction: { mode: "nearest", axis: "x", intersect: false },
      scales: {
        x: axis({ type: "linear", min: 0, max: 1, title: { display: true, text: "Recall", color: COLORS.muted }, grid: { display: false } }),
        y: axis({ min: 0, max: 1, title: { display: true, text: "Precision", color: COLORS.muted }, ticks: { stepSize: 0.25, padding: 8, color: COLORS.muted, callback: (value) => Number(value).toFixed(2) } }),
      },
      plugins: { tooltip: { callbacks: { title: (items) => `Recall ${items[0].parsed.x.toFixed(3)}`, label: (item) => ` Precision: ${item.parsed.y.toFixed(3)}` } } },
    },
  });
}

function initTrainForm() {
  const form = document.querySelector("[data-train-form]");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearErrors(form);
    const button = form.querySelector('[type="submit"]');
    setLoading(button, true);
    try {
      const data = await api("/api/admin/models/train", { method: "POST", body: { rows: form.elements.rows.value, fraud_percent: form.elements.fraud_percent.value } });
      flashNext(data.message, "success");
      window.location.reload();
    } catch (error) {
      showApiError(form, error);
      setLoading(button, false);
    }
  });
}

function initUploadForm() {
  const form = document.querySelector("[data-upload-form]");
  const input = form.elements.file;
  const zone = form.querySelector("[data-dropzone]");
  const submit = form.querySelector("[data-upload-submit]");
  const maxBytes = Number(input.dataset.maxMb) * 1024 * 1024;
  const progress = form.querySelector("[data-upload-progress]");

  function choose(file) {
    setFieldError(form, "file", "");
    submit.disabled = true;
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".csv")) { setFieldError(form, "file", "Only .csv files are accepted."); return; }
    if (file.size === 0) { setFieldError(form, "file", "The file is empty."); return; }
    if (file.size > maxBytes) { setFieldError(form, "file", `The file is larger than ${input.dataset.maxMb} MB.`); return; }
    form.querySelector("[data-dropzone-title]").textContent = file.name;
    form.querySelector("[data-dropzone-hint]").textContent = `${(file.size / 1024).toFixed(0)} KB · ready to upload`;
    submit.disabled = false;
  }
  input.addEventListener("change", () => choose(input.files[0]));
  ["dragenter", "dragover"].forEach((name) => zone.addEventListener(name, (event) => { event.preventDefault(); zone.classList.add("!border-forest-500", "!bg-forest-50"); }));
  ["dragleave", "drop"].forEach((name) => zone.addEventListener(name, (event) => { event.preventDefault(); zone.classList.remove("!border-forest-500", "!bg-forest-50"); }));
  zone.addEventListener("drop", (event) => {
    const file = event.dataTransfer.files[0];
    if (!file) return;
    const transfer = new DataTransfer();
    transfer.items.add(file);
    input.files = transfer.files;
    choose(file);
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!input.files[0]) { setFieldError(form, "file", "Choose a CSV file."); return; }
    const data = new FormData();
    data.append("file", input.files[0]);
    data.append("activate", form.elements.activate.checked ? "1" : "0");
    setLoading(submit, true);
    progress.classList.remove("hidden");
    const stage = form.querySelector("[data-upload-stage]");
    try {
      const result = await upload("/api/admin/datasets", data, (fraction) => {
        form.querySelector("[data-upload-bar]").style.transform = `scaleX(${fraction})`;
        form.querySelector("[data-upload-percent]").textContent = `${Math.round(fraction * 100)}%`;
        if (fraction >= 1) stage.textContent = "Validating and training…";
      });
      flashNext(result.message, "success");
      window.location.reload();
    } catch (error) {
      progress.classList.add("hidden");
      setFieldError(form, "file", error.message);
      setLoading(submit, false);
    }
  });
}

function initRunActions() {
  document.querySelectorAll("[data-run-activate]").forEach((button) => {
    button.addEventListener("click", async () => {
      const id = button.closest("[data-run]").dataset.run;
      const ok = await confirmDialog({ title: `Activate ${button.dataset.version}?`, text: "New transactions will be scored by this model and its threshold immediately.", confirmLabel: "Activate", tone: "primary" });
      if (!ok) return;
      setLoading(button, true);
      try {
        const data = await api(`/api/admin/models/${id}/activate`, { method: "POST" });
        flashNext(data.message, "success");
        window.location.reload();
      } catch (error) { toast(error.message, "error"); setLoading(button, false); }
    });
  });
  document.querySelectorAll("[data-run-delete]").forEach((button) => {
    button.addEventListener("click", async () => {
      const row = button.closest("[data-run]");
      const ok = await confirmDialog({ title: `Delete ${button.dataset.version}?`, text: "The training run and its model file are removed permanently.", confirmLabel: "Delete" });
      if (!ok) return;
      try {
        await api(`/api/admin/models/${row.dataset.run}`, { method: "DELETE" });
        row.remove();
        toast("Training run deleted.", "success");
      } catch (error) { toast(error.message, "error"); }
    });
  });
}

export function init() {
  const dataElement = document.getElementById("model-data");
  if (dataElement) {
    const run = JSON.parse(dataElement.textContent);
    renderImportance(run);
    renderCharts(run);
  }
  initTrainForm();
  initUploadForm();
  initRunActions();
}
