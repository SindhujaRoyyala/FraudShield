// Copies the browser builds of third-party libraries and fonts from node_modules
// into app/static/vendor so the app runs offline with no CDN.
const fs = require("fs");
const path = require("path");

const root = path.resolve(__dirname, "..");
const out = path.join(root, "app", "static", "vendor");
const mod = (...parts) => path.join(root, "node_modules", ...parts);

const files = [
  [mod("gsap", "dist", "gsap.min.js"), "gsap.min.js"],
  [mod("gsap", "dist", "ScrollTrigger.min.js"), "ScrollTrigger.min.js"],
  [mod("lenis", "dist", "lenis.min.js"), "lenis.min.js"],
  [mod("three", "build", "three.module.min.js"), "three.module.min.js"],
  [mod("chart.js", "dist", "chart.umd.min.js"), "chart.umd.min.js"],
  [mod("@fontsource-variable", "inter-tight", "files", "inter-tight-latin-wght-normal.woff2"), "fonts/inter-tight.woff2"],
  [mod("@fontsource", "instrument-serif", "files", "instrument-serif-latin-400-normal.woff2"), "fonts/instrument-serif.woff2"],
  [mod("@fontsource", "instrument-serif", "files", "instrument-serif-latin-400-italic.woff2"), "fonts/instrument-serif-italic.woff2"],
  [mod("@fontsource-variable", "jetbrains-mono", "files", "jetbrains-mono-latin-wght-normal.woff2"), "fonts/jetbrains-mono.woff2"],
];

for (const [from, to] of files) {
  const target = path.join(out, to);
  fs.mkdirSync(path.dirname(target), { recursive: true });
  fs.copyFileSync(from, target);
  console.log("vendored", to);
}
