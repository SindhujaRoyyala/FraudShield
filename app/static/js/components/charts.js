// Chart.js theme shared by the admin charts: palette, thin marks, recessive
// axes, tooltips. The outcome palette was checked for colour-vision separation;
// amber sits just under 3:1 against white, so every chart using it also has a
// legend, tooltips and a table view.
import { reducedMotion } from "../animations.js";

export const COLORS = {
  auto_approved: "#16946A",
  otp_approved: "#C98A10",
  blocked: "#C8452F",
  pending: "#8A928C",
  primary: "#1C6B50",
  ink: "#0E1512",
  muted: "#5A645E",
  grid: "rgba(14,21,18,.07)",
  surface: "#FFFFFF",
};

export const OUTCOME_LABELS = {
  auto_approved: "Auto-approved", otp_approved: "Approved after OTP", blocked: "Blocked", pending: "Awaiting OTP",
};

export function chartReady() {
  return typeof window.Chart !== "undefined";
}

export function applyDefaults() {
  const { Chart } = window;
  Chart.defaults.font.family = '"Inter Tight", system-ui, sans-serif';
  Chart.defaults.font.size = 12;
  Chart.defaults.color = COLORS.muted;
  Chart.defaults.animation = reducedMotion ? false : { duration: 700, easing: "easeOutQuart" };
  Chart.defaults.maintainAspectRatio = false;
  Chart.defaults.plugins.legend.display = false; // legends are rendered in HTML
  Object.assign(Chart.defaults.plugins.tooltip, {
    backgroundColor: "#061F18", titleColor: "#FFFFFF", bodyColor: "rgba(255,255,255,.82)",
    padding: 12, cornerRadius: 12, boxPadding: 6, usePointStyle: true, displayColors: true,
    titleFont: { weight: "600", size: 12 }, bodyFont: { size: 12 },
  });
}

export const axis = (overrides = {}) => ({
  grid: { color: COLORS.grid, drawTicks: false },
  border: { display: false },
  ticks: { padding: 8, color: COLORS.muted },
  ...overrides,
});

export function legendHtml(items) {
  return items.map(([label, color, dashed]) => `<span><span class="legend-swatch" style="background:${dashed ? "transparent" : color};${dashed ? `border-top:2px dashed ${color};height:0;width:.875rem;vertical-align:middle;border-radius:0` : ""}"></span>${label}</span>`).join("");
}

/** Mark a chart container as loaded / empty / failed, replacing its skeleton. */
export function setChartState(canvas, state, message = "") {
  const box = canvas.closest(".chart-box");
  box.querySelector(".skeleton")?.remove();
  box.querySelector("[data-chart-message]")?.remove();
  canvas.hidden = state !== "ready";
  if (state === "ready") return;
  const tone = state === "error" ? "text-bad" : "text-ink-muted";
  box.insertAdjacentHTML("beforeend", `<div class="absolute inset-0 flex items-center justify-center rounded-xl bg-paper/70 px-6 text-center text-sm ${tone}" data-chart-message>${message}</div>`);
}
