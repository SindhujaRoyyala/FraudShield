// Formatting helpers shared by pages: local dates, relative time, money, HTML escaping.

const currency = () => document.body.dataset.currency || "₹";

export function money(value) {
  return currency() + Number(value || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export function percent(value, digits = 1) {
  return value === null || value === undefined ? "—" : `${(value * 100).toFixed(digits)}%`;
}

export function escapeHtml(text) {
  const span = document.createElement("span");
  span.textContent = text ?? "";
  return span.innerHTML;
}

export function relativeTime(iso) {
  const seconds = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
  if (seconds < 10) return "just now";
  if (seconds < 60) return `${seconds}s ago`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.round(hours / 24);
  if (days < 7) return `${days} d ago`;
  return new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

export function formatLocal(iso, mode = "datetime") {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  if (mode === "relative") return relativeTime(iso);
  const options = mode === "full"
    ? { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" }
    : { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" };
  return date.toLocaleString("en-IN", options);
}

/** Rewrite server-rendered UTC <time data-local> elements in the viewer's time zone. */
export function initLocalTimes(root = document) {
  root.querySelectorAll("time[data-local]").forEach((element) => {
    const iso = element.getAttribute("datetime");
    element.title = new Date(iso).toLocaleString("en-IN");
    element.textContent = formatLocal(iso, element.dataset.local);
  });
}
