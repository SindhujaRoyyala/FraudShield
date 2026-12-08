// Entry point: shared behaviour for every page, then the page's own module.
import { initMotion } from "./animations.js";
import { initNavigation } from "./navigation.js";
import { initForms } from "./forms.js";
import { initToasts } from "./components/toast.js";
import { initModals } from "./components/modal.js";
import { initDropdowns } from "./components/dropdown.js";
import { initMicro } from "./components/micro.js";
import { initLocalTimes } from "./components/time.js";

const PAGES = {
  landing: () => import("./pages/landing.js"),
  "customer-send": () => import("./pages/send.js"),
  "customer-beneficiaries": () => import("./pages/beneficiaries.js"),
  "customer-notifications": () => import("./pages/notifications.js"),
  "customer-profile": () => import("./pages/profile.js"),
  "admin-overview": () => import("./pages/admin-overview.js"),
  "admin-stream": () => import("./pages/admin-stream.js"),
  "admin-model": () => import("./pages/admin-model.js"),
  "admin-users": () => import("./pages/admin-users.js"),
  "admin-reports": () => import("./pages/admin-reports.js"),
  "admin-transaction": () => import("./pages/admin-transaction.js"),
};

async function start() {
  initLocalTimes();
  initToasts();
  initModals();
  initDropdowns();
  initNavigation();
  initForms();
  initMicro();
  initMotion();

  const { page, role } = document.body.dataset;
  const jobs = [];
  if (PAGES[page]) jobs.push(PAGES[page]().then((module) => module.init()));
  if (role === "customer" && document.querySelector("[data-bell-list]")) {
    jobs.push(import("./components/bell.js").then((module) => module.initBell()));
  }
  if (document.querySelector("[data-network-scene]")) {
    jobs.push(import("./components/network-scene.js").then((module) => module.initNetworkScenes()));
  }
  const results = await Promise.allSettled(jobs);
  results.filter((r) => r.status === "rejected").forEach((r) => console.error(r.reason));
}

start();
