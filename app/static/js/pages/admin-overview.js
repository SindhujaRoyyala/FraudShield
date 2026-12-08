// Admin overview: KPIs and charts from /api/admin/overview, plus the live feed.
import { api } from "../api.js";
import { countUp, enter, motionEnabled } from "../animations.js";
import { COLORS, OUTCOME_LABELS, applyDefaults, axis, chartReady, legendHtml, setChartState } from "../components/charts.js";
import { startLiveFeed } from "../components/live-feed.js";
import { escapeHtml, money, percent, relativeTime } from "../components/time.js";

const SERIES = ["auto_approved", "otp_approved", "blocked"];
const REFRESH_MS = 15000;
const charts = {};
let root;

function setKpi(key, text, numeric = null, decimals = 0) {
  const el = root.querySelector(`[data-kpi="${key}"]`);
  if (!el) return;
  if (numeric !== null && el.dataset.loaded !== "1") {
    el.textContent = "";
    el.dataset.countup = String(numeric);
    el.dataset.decimals = String(decimals);
    countUp(el);
  } else el.textContent = text;
  el.dataset.loaded = "1";
}

function renderKpis(kpis) {
  setKpi("total", kpis.total.toLocaleString("en-IN"), kpis.total);
  setKpi("flagged", kpis.flagged.toLocaleString("en-IN"));
  setKpi("flag_rate", percent(kpis.flag_rate));
  ["auto_approved", "otp_approved", "blocked", "pending"].forEach((key) => setKpi(key, kpis[key].toLocaleString("en-IN"), kpis[key]));
  setKpi("blocked_amount", money(kpis.blocked_amount));
  setKpi("avg_detection_ms", kpis.avg_detection_ms === null ? "—" : `${kpis.avg_detection_ms.toLocaleString("en-IN")} ms`);
}

function renderVolume(timeseries, total) {
  const canvas = root.querySelector('[data-chart="volume"]');
  root.querySelector("[data-volume-legend]").innerHTML = legendHtml(SERIES.map((key) => [OUTCOME_LABELS[key], COLORS[key]]));
  root.querySelector("[data-volume-caption]").textContent = `Scored transactions by outcome, per ${timeseries.granularity}`;

  // Table view of the same data (always available, also the accessible fallback).
  const rows = timeseries.labels.map((label, i) => `<tr><td>${escapeHtml(label)}</td>${SERIES.map((key) => `<td class="td-num">${timeseries.series[key][i]}</td>`).join("")}</tr>`).join("");
  root.querySelector('[data-view-panel="volume:table"]').innerHTML =
    `<table class="table !min-w-0"><thead><tr><th>${timeseries.granularity === "hour" ? "Hour" : "Day"}</th>${SERIES.map((key) => `<th class="text-right">${OUTCOME_LABELS[key]}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table>`;

  if (!chartReady()) { setChartState(canvas, "error", "The chart library failed to load. Use the table view."); return; }
  if (!total) { charts.volume?.destroy(); charts.volume = null; setChartState(canvas, "empty", "No scored transactions in this period yet."); return; }
  setChartState(canvas, "ready");

  const datasets = SERIES.map((key) => ({
    label: OUTCOME_LABELS[key], data: timeseries.series[key], backgroundColor: COLORS[key],
    borderColor: COLORS.surface, borderWidth: { top: 2, right: 0, bottom: 0, left: 0 }, // 2px surface gap between segments
    borderRadius: 3, maxBarThickness: 26, categoryPercentage: 0.72,
  }));
  if (charts.volume) {
    charts.volume.data.labels = timeseries.labels;
    charts.volume.data.datasets.forEach((dataset, i) => { dataset.data = datasets[i].data; });
    charts.volume.update();
    return;
  }
  charts.volume = new window.Chart(canvas, {
    type: "bar",
    data: { labels: timeseries.labels, datasets },
    options: {
      interaction: { mode: "index", intersect: false },
      scales: {
        x: axis({ stacked: true, grid: { display: false }, ticks: { maxRotation: 0, autoSkipPadding: 14, color: COLORS.muted } }),
        y: axis({ stacked: true, beginAtZero: true, ticks: { precision: 0, padding: 8, color: COLORS.muted } }),
      },
      plugins: { tooltip: { callbacks: { footer: (items) => `Total: ${items.reduce((sum, item) => sum + item.parsed.y, 0)}` } } },
    },
  });
}

function renderRisk(histogram, total) {
  const canvas = root.querySelector('[data-chart="risk"]');
  if (!chartReady()) { setChartState(canvas, "error", "The chart library failed to load."); return; }
  if (!total) { charts.risk?.destroy(); charts.risk = null; setChartState(canvas, "empty", "No scores yet."); return; }
  setChartState(canvas, "ready");
  const data = histogram.map((bucket) => bucket.count);
  if (charts.risk) { charts.risk.data.datasets[0].data = data; charts.risk.update(); return; }
  charts.risk = new window.Chart(canvas, {
    type: "bar",
    data: { labels: histogram.map((bucket) => bucket.bucket), datasets: [{ label: "Transactions", data, backgroundColor: COLORS.primary, borderRadius: 4, maxBarThickness: 30 }] },
    options: {
      scales: {
        x: axis({ grid: { display: false }, title: { display: true, text: "Fraud probability", color: COLORS.muted }, ticks: { maxRotation: 0, autoSkipPadding: 8, color: COLORS.muted } }),
        y: axis({ beginAtZero: true, ticks: { precision: 0, padding: 8, color: COLORS.muted } }),
      },
    },
  });
}

function barList(container, rows, emptyText) {
  if (!rows.some((row) => row.total)) {
    container.innerHTML = `<p class="py-6 text-center text-sm text-ink-muted">${emptyText}</p>`;
    return;
  }
  const first = !container.dataset.rendered;
  container.dataset.rendered = "1";
  container.innerHTML = rows.map((row) => `
    <div>
      <div class="flex items-baseline justify-between gap-3 text-sm"><span class="flex items-center gap-2 font-medium">${row.color ? `<span class="legend-swatch !mr-0" style="background:${row.color}"></span>` : ""}${escapeHtml(row.label)}</span>
        <span class="num text-ink-muted"><span class="font-semibold text-ink">${row.value}</span>${row.note ? ` · ${row.note}` : ""}</span></div>
      <div class="meter mt-2"><span style="width:${Math.max(row.share * 100, row.share ? 1.5 : 0).toFixed(1)}%;${row.color ? `background:${row.color}` : ""}" data-bar></span></div>
    </div>`).join("");
  if (first && motionEnabled()) window.gsap.from(container.querySelectorAll("[data-bar]"), { scaleX: 0, duration: 0.8, ease: "power2.out", stagger: 0.06 });
}

function renderConfusion(matrix) {
  const container = root.querySelector("[data-confusion]");
  if (!matrix) {
    container.innerHTML = '<p class="py-6 text-center text-sm text-ink-muted">No simulator traffic in this period. Run the simulator to compare predictions with its intended scenarios.</p>';
    return;
  }
  const cell = (value, label, tone) => `<div class="rounded-xl ${tone} p-3 text-center"><p class="num text-xl font-semibold">${value}</p><p class="caption">${label}</p></div>`;
  const precision = matrix.tp + matrix.fp ? matrix.tp / (matrix.tp + matrix.fp) : null;
  const recall = matrix.tp + matrix.fn ? matrix.tp / (matrix.tp + matrix.fn) : null;
  container.innerHTML = `
    <div class="grid grid-cols-2 gap-2">
      ${cell(matrix.tn, "Legit · approved", "bg-good-soft text-good")}${cell(matrix.fp, "Legit · sent to OTP", "bg-warn-soft text-warn")}
      ${cell(matrix.fn, "Fraud · missed", "bg-bad-soft text-bad")}${cell(matrix.tp, "Fraud · flagged", "bg-good-soft text-good")}
    </div>
    <p class="caption mt-4">Of flagged simulator transactions, <span class="num font-semibold text-ink">${percent(precision)}</span> were fraud scenarios; <span class="num font-semibold text-ink">${percent(recall)}</span> of fraud scenarios were flagged.</p>`;
}

async function load() {
  try {
    const tz = -new Date().getTimezoneOffset();
    const data = await api(`/api/admin/overview?range=${encodeURIComponent(root.dataset.range)}&tz=${tz}`);
    const total = data.kpis.total;
    renderKpis(data.kpis);
    renderVolume(data.timeseries, total);
    renderRisk(data.risk_histogram, total);
    barList(root.querySelector("[data-outcomes]"), data.outcomes.map((o) => ({
      label: o.label, value: o.count.toLocaleString("en-IN"), total: o.count, share: total ? o.count / total : 0,
      note: total ? percent(o.count / total) : "", color: COLORS[o.key],
    })), "No outcomes yet.");
    barList(root.querySelector("[data-channels]"), data.channels.map((c) => ({
      label: c.channel.toUpperCase(), value: percent(c.flag_rate), total: c.total, share: c.flag_rate || 0,
      note: `${c.flagged} of ${c.total}`,
    })), "No channel data yet.");
    renderConfusion(data.sim_confusion);
  } catch (error) {
    root.querySelectorAll("canvas[data-chart]").forEach((canvas) => setChartState(canvas, "error", escapeHtml(error.message)));
    root.querySelectorAll("[data-outcomes], [data-channels], [data-confusion]").forEach((el) => {
      el.innerHTML = `<p class="py-6 text-center text-sm text-bad">${escapeHtml(error.message)}</p>`;
    });
    root.querySelectorAll("[data-kpi] .skeleton").forEach((el) => { el.parentElement.textContent = "—"; });
  }
}

function initViewToggle() {
  document.querySelectorAll("[data-view-toggle]").forEach((tabs) => {
    const name = tabs.dataset.viewToggle;
    tabs.querySelectorAll("[data-view]").forEach((tab) => {
      tab.addEventListener("click", () => {
        tabs.querySelectorAll("[data-view]").forEach((other) => other.setAttribute("aria-selected", String(other === tab)));
        tabs.dispatchEvent(new CustomEvent("tabchange"));
        document.querySelectorAll(`[data-view-panel^="${name}:"]`).forEach((panel) => {
          panel.classList.toggle("hidden", panel.dataset.viewPanel !== `${name}:${tab.dataset.view}`);
        });
      });
    });
  });
}

function prependActivity(logs) {
  const list = document.querySelector("[data-activity]");
  if (!list || !logs.length) return;
  list.querySelector("[data-activity-empty]")?.remove();
  const tones = { success: "bg-good", warning: "bg-warn", danger: "bg-bad", info: "bg-info" };
  const added = [];
  logs.slice().reverse().forEach((log) => {
    list.insertAdjacentHTML("afterbegin", `<li class="flex gap-3 px-5 py-3.5 sm:px-6"><span class="mt-1.5 h-2 w-2 shrink-0 rounded-full ${tones[log.level] || tones.info}"></span>
      <div class="min-w-0"><p class="text-sm leading-5">${escapeHtml(log.detail)}</p><p class="mt-0.5 text-xs text-ink-faint">${relativeTime(log.created_at)} · ${escapeHtml(log.actor)}</p></div></li>`);
    added.push(list.firstElementChild);
  });
  while (list.children.length > 12) list.lastElementChild.remove();
  enter(added, { y: -10 });
}

export function init() {
  root = document.querySelector("[data-overview]");
  if (chartReady()) applyDefaults();
  initViewToggle();
  load();
  window.setInterval(() => { if (!document.hidden) load(); }, REFRESH_MS);

  const feed = document.querySelector("[data-live-feed]");
  if (feed) {
    startLiveFeed(feed, {
      onData: (data, { added }) => {
        prependActivity(data.activity);
        if (added && feed.dataset.primed === "1") load(); // new decisions: refresh the figures now
        feed.dataset.primed = "1";
      },
    });
  }
}
