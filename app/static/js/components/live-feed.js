// Live transaction feed for the admin console. Polls /api/admin/live, inserts
// new rows with an entrance animation and updates rows whose status changed.
import { api } from "../api.js";
import { enter, motionEnabled } from "../animations.js";
import { escapeHtml, money, percent, relativeTime } from "./time.js";

const POLL_MS = 2000;
const STATUS = {
  approved: ["badge-good", "Approved"], pending_otp: ["badge-warn", "Awaiting OTP"],
  blocked: ["badge-bad", "Blocked"], failed: ["badge-neutral", "Failed"], queued: ["badge-info", "Queued"],
};
const SETTLED = new Set(["approved", "blocked", "failed"]);

function rowHtml(txn, detailUrl) {
  const [tone, label] = STATUS[txn.status] || ["badge-neutral", txn.status];
  const flagged = txn.prediction === "suspicious";
  const risk = txn.fraud_probability === null ? "" : `
    <span class="hidden items-center gap-2 md:inline-flex" title="Fraud probability">
      <span class="meter !w-14"><span class="${flagged ? "!bg-warn" : "!bg-forest-500"}" style="width:${(txn.fraud_probability * 100).toFixed(1)}%"></span></span>
      <span class="num w-12 text-right text-[0.8125rem] ${flagged ? "font-semibold text-warn" : "text-ink-muted"}">${percent(txn.fraud_probability)}</span>
    </span>`;
  return `
    <a href="${detailUrl.replace("__REF__", encodeURIComponent(txn.reference))}" class="flex items-center gap-4 border-b border-line/70 px-5 py-3.5 transition-colors duration-150 hover:bg-paper/70 sm:px-6" data-feed-row="${txn.id}" data-status="${txn.status}">
      <span class="h-2 w-2 shrink-0 rounded-full ${flagged ? "bg-warn" : txn.prediction ? "bg-good" : "bg-info"}"></span>
      <span class="min-w-0 flex-1">
        <span class="block truncate text-sm font-semibold">${escapeHtml(txn.customer)} <span class="font-normal text-ink-muted">→ ${escapeHtml(txn.counterparty_name)}</span></span>
        <span class="block truncate text-xs text-ink-muted"><span class="num">${escapeHtml(txn.reference)}</span> · ${escapeHtml(txn.channel)} · ${escapeHtml(txn.city)}${txn.source === "simulator" ? " · simulator" : ""} · <span data-feed-time="${txn.created_at}">${relativeTime(txn.created_at)}</span></span>
      </span>
      ${risk}
      <span class="num hidden w-28 text-right text-sm font-semibold sm:block">${money(txn.amount)}</span>
      <span class="badge ${tone} w-[6.75rem] justify-center">${label}</span>
    </a>`;
}

const EMPTY_HTML = `
  <div class="empty" data-feed-empty><div class="empty-icon"><svg class="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 12h4l3-8 4 16 3-8h4"/></svg></div>
  <h3>Waiting for transactions</h3><p>Run the simulator or make a payment as a customer — decisions appear here within seconds.</p></div>`;

/**
 * @param {HTMLElement} container element with data-detail-url (and optional data-limit)
 * @param {{onData?: (data: object) => void}} hooks
 */
export function startLiveFeed(container, { onData } = {}) {
  const detailUrl = container.dataset.detailUrl;
  const limit = Number(container.dataset.limit || 8);
  let lastId = 0;
  let lastLogId = Number(document.querySelector("[data-activity]")?.dataset.lastId || 0);
  let first = true;
  let failures = 0;

  async function tick() {
    if (document.hidden) return;
    const watch = Array.from(container.querySelectorAll("[data-feed-row]"))
      .filter((row) => !SETTLED.has(row.dataset.status)).map((row) => row.dataset.feedRow);
    try {
      const data = await api(`/api/admin/live?after=${lastId}&after_log=${lastLogId}&watch=${watch.join(",")}`);
      failures = 0;
      if (first) container.innerHTML = "";
      container.querySelector("[data-feed-error]")?.remove();

      const fresh = data.transactions.slice().reverse(); // oldest first, so newest ends on top
      const added = [];
      fresh.forEach((txn) => {
        if (container.querySelector(`[data-feed-row="${txn.id}"]`)) return;
        container.insertAdjacentHTML("afterbegin", rowHtml(txn, detailUrl));
        added.push(container.firstElementChild);
        lastId = Math.max(lastId, txn.id);
      });
      data.updated.forEach((txn) => {
        const row = container.querySelector(`[data-feed-row="${txn.id}"]`);
        if (!row || row.dataset.status === txn.status) return;
        row.outerHTML = rowHtml(txn, detailUrl);
        const replaced = container.querySelector(`[data-feed-row="${txn.id}"]`);
        if (motionEnabled()) window.gsap.fromTo(replaced, { backgroundColor: "rgba(200,241,105,.35)" }, { backgroundColor: "rgba(200,241,105,0)", duration: 1.2, clearProps: "backgroundColor" });
      });

      if (added.length) {
        container.querySelector("[data-feed-empty]")?.remove();
        if (!first) enter(added.reverse(), { y: -14, stagger: 0.05 });
        else enter(added.reverse(), { y: 10, stagger: 0.03 });
      }
      const rows = container.querySelectorAll("[data-feed-row]");
      rows.forEach((row, index) => { if (index >= limit) row.remove(); });
      if (!rows.length && !container.querySelector("[data-feed-empty]")) container.innerHTML = EMPTY_HTML;
      container.querySelectorAll("[data-feed-time]").forEach((el) => { el.textContent = relativeTime(el.dataset.feedTime); });

      if (data.activity.length) lastLogId = Math.max(lastLogId, ...data.activity.map((log) => log.id));
      first = false;
      onData?.(data, { added: added.length });
    } catch (error) {
      failures += 1;
      if (failures === 3 && !container.querySelector("[data-feed-error]")) {
        container.insertAdjacentHTML("afterbegin", `<p class="alert alert-bad m-4" data-feed-error><span>Live updates paused: ${escapeHtml(error.message)} Retrying…</span></p>`);
        container.querySelectorAll(".skeleton").forEach((el) => el.parentElement.remove());
      }
    }
  }

  tick();
  window.setInterval(tick, POLL_MS);
}
