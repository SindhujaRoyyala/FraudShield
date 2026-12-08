// Pointer micro-interactions: spotlight cards, magnetic buttons and a tilt card.
// All are skipped for touch input and when motion is reduced.
import { motionEnabled } from "../animations.js";

const finePointer = window.matchMedia("(hover: hover) and (pointer: fine)").matches;

function initSpotlight() {
  document.addEventListener("pointermove", (event) => {
    const card = event.target.closest?.("[data-spotlight]");
    if (!card) return;
    const rect = card.getBoundingClientRect();
    card.style.setProperty("--mx", `${event.clientX - rect.left}px`);
    card.style.setProperty("--my", `${event.clientY - rect.top}px`);
  }, { passive: true });
}

function initMagnetic() {
  document.querySelectorAll("[data-magnetic]").forEach((element) => {
    const moveX = window.gsap.quickTo(element, "x", { duration: 0.4, ease: "power3.out" });
    const moveY = window.gsap.quickTo(element, "y", { duration: 0.4, ease: "power3.out" });
    element.addEventListener("pointermove", (event) => {
      const rect = element.getBoundingClientRect();
      moveX((event.clientX - rect.left - rect.width / 2) * 0.25);
      moveY((event.clientY - rect.top - rect.height / 2) * 0.35);
    });
    element.addEventListener("pointerleave", () => {
      window.gsap.to(element, { x: 0, y: 0, duration: 0.7, ease: "elastic.out(1, 0.4)" });
    });
  });
}

function initTilt() {
  document.querySelectorAll("[data-tilt]").forEach((element) => {
    window.gsap.set(element, { transformPerspective: 900 });
    const rotateX = window.gsap.quickTo(element, "rotationX", { duration: 0.5, ease: "power3.out" });
    const rotateY = window.gsap.quickTo(element, "rotationY", { duration: 0.5, ease: "power3.out" });
    element.addEventListener("pointermove", (event) => {
      const rect = element.getBoundingClientRect();
      rotateY(((event.clientX - rect.left) / rect.width - 0.5) * 9);
      rotateX(-((event.clientY - rect.top) / rect.height - 0.5) * 9);
    });
    element.addEventListener("pointerleave", () => { rotateX(0); rotateY(0); });
  });
}

export function initMicro() {
  if (!finePointer) return;
  initSpotlight();
  if (!motionEnabled()) return;
  initMagnetic();
  initTilt();
}
