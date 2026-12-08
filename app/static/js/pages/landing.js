// Landing page: hero card choreography and the scroll-driven workflow story.
import { motionEnabled } from "../animations.js";

function heroCard() {
  const card = document.querySelector("[data-hero-card]");
  if (!card) return;
  const { gsap } = window;
  const timeline = gsap.timeline({ delay: 0.35 });
  timeline
    .fromTo(card, { opacity: 0, y: 40, rotationX: 10, transformPerspective: 900 },
      { opacity: 1, y: 0, rotationX: 0, duration: 0.9, ease: "power3.out" })
    .from("[data-hero-meter]", { scaleX: 0, duration: 0.9, ease: "power2.out" }, "-=0.4")
    .from("[data-hero-digit]", { opacity: 0, y: 10, duration: 0.3, stagger: 0.07, ease: "back.out(2)" }, "-=0.2")
    .from("[data-hero-check]", { scale: 0, duration: 0.5, ease: "back.out(2.4)" }, "-=0.05");
}

function story() {
  const root = document.querySelector("[data-story]");
  if (!root) return;
  const panes = Array.from(root.querySelectorAll("[data-story-pane]"));
  const steps = Array.from(root.querySelectorAll("[data-story-step]"));
  const ticks = Array.from(root.querySelectorAll("[data-story-tick]"));
  const counter = root.querySelector("[data-story-count]");
  const animated = motionEnabled();
  let active = -1;

  const show = (index) => {
    if (index === active) return;
    const previous = active;
    active = index;
    counter.textContent = String(index + 1);
    ticks.forEach((tick, i) => tick.classList.toggle("!bg-lime", i <= index));
    panes.forEach((pane, i) => {
      if (!animated) { pane.style.visibility = i === index ? "visible" : "hidden"; return; }
      if (i === index) {
        window.gsap.fromTo(pane, { autoAlpha: 0, y: previous < index ? 24 : -24, scale: 0.98 },
          { autoAlpha: 1, y: 0, scale: 1, duration: 0.5, ease: "power3.out", overwrite: true });
      } else {
        window.gsap.to(pane, { autoAlpha: 0, y: i < index ? -16 : 16, duration: 0.25, ease: "power2.in", overwrite: true });
      }
    });
  };

  panes.forEach((pane, i) => { pane.style.visibility = i === 0 ? "visible" : "hidden"; if (animated) window.gsap.set(pane, { autoAlpha: i === 0 ? 1 : 0 }); });
  show(0);

  if (typeof window.ScrollTrigger !== "undefined") {
    steps.forEach((step, index) => {
      window.ScrollTrigger.create({
        trigger: step, start: "top 55%", end: "bottom 55%",
        onToggle: (self) => { if (self.isActive) show(index); },
      });
      if (animated) {
        window.gsap.fromTo(step.firstElementChild, { opacity: 0.25 }, {
          opacity: 1, ease: "none",
          scrollTrigger: { trigger: step, start: "top 80%", end: "top 45%", scrub: true },
        });
      }
    });
  } else {
    // No ScrollTrigger: fall back to IntersectionObserver so the stage still follows.
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => { if (entry.isIntersecting) show(steps.indexOf(entry.target)); });
    }, { rootMargin: "-45% 0px -45% 0px" });
    steps.forEach((step) => observer.observe(step));
  }
}

export function init() {
  if (motionEnabled()) heroCard();
  story();
}
