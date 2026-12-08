// Runs synchronously in <head>. Decides, before first paint, whether entrance
// animations will run, so animated elements can start hidden without a flash.
(function () {
  var root = document.documentElement;
  var reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  root.classList.add("js");
  if (reduced) return;
  root.classList.add("motion-ok");
  // Failsafe: if the animation code never reports in, show everything.
  setTimeout(function () {
    if (!window.__motionReady) root.classList.remove("motion-ok");
  }, 2500);
  // Evict any stale Service Worker / CacheStorage left on this localhost port by another app.
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.getRegistrations().then(function (regs) {
      if (!regs.length) return;
      Promise.all(regs.map(function (r) { return r.unregister(); })).then(function () {
        var clear = "caches" in window
          ? caches.keys().then(function (ks) { return Promise.all(ks.map(function (k) { return caches.delete(k); })); })
          : Promise.resolve();
        clear.then(function () {
          if (!sessionStorage.getItem("fs_sw_cleared")) {
            sessionStorage.setItem("fs_sw_cleared", "1");
            location.reload();
          }
        });
      });
    });
  }
})();
