// Motion system: Lenis smooth scroll + GSAP entrances and ScrollTrigger reveals.
// Only transform and opacity are animated. Everything is skipped (content shown
// immediately) when the user prefers reduced motion or GSAP failed to load.

export const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
export const hasGsap = () => typeof window.gsap !== "undefined";
export const motionEnabled = () => !reducedMotion && hasGsap();

const EASE = "power3.out";
let lenis = null;

export const getLenis = () => lenis;

function initLenis() {
  if (typeof window.Lenis === "undefined") return;
  const { gsap, ScrollTrigger } = window;
  // A short lerp keeps scrolling responsive; touch devices keep native scrolling.
  lenis = new window.Lenis({ lerp: 0.14, wheelMultiplier: 1, smoothWheel: true });
  lenis.on("scroll", ScrollTrigger.update);
  gsap.ticker.add((time) => lenis.raf(time * 1000));
  gsap.ticker.lagSmoothing(0);

  document.addEventListener("click", (event) => {
    const link = event.target.closest('a[href*="#"]');
    if (!link) return;
    const url = new URL(link.href, window.location.href);
    if (url.pathname !== window.location.pathname || !url.hash) return;
    const target = document.querySelector(url.hash);
    if (!target) return;
    event.preventDefault();
    lenis.scrollTo(target, { offset: -72, duration: 0.9 });
    history.replaceState(null, "", url.hash);
  });
}

/** Number that counts up to its value the first time it scrolls into view. */
export function countUp(element, to = Number(element.dataset.countup), decimals = Number(element.dataset.decimals || 0)) {
  const format = (value) => value.toLocaleString("en-IN", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
  if (!motionEnabled() || !Number.isFinite(to)) {
    if (Number.isFinite(to)) element.textContent = format(to);
    return;
  }
  const state = { value: 0 };
  element.textContent = format(0);
  window.gsap.to(state, {
    value: to,
    duration: 1.1,
    ease: "power2.out",
    scrollTrigger: { trigger: element, start: "top 92%", once: true },
    onUpdate: () => { element.textContent = format(state.value); },
  });
}

/** Staggered entrance for elements added after load (lists, cards, rows). */
export function enter(elements, { y = 14, stagger = 0.045, duration = 0.5 } = {}) {
  const list = Array.from(elements);
  if (!list.length || !motionEnabled()) return;
  window.gsap.from(list, { opacity: 0, y, duration, ease: EASE, stagger, clearProps: "opacity,transform" });
}

/** Slide a pill behind the selected tab (Framer-style shared layout). */
export function initTabPills(root = document) {
  root.querySelectorAll("[data-tabs]").forEach((tabs) => {
    const pill = tabs.querySelector("[data-tab-pill]");
    if (!pill) return;
    const place = (animate) => {
      const selected = tabs.querySelector('[aria-selected="true"]');
      if (!selected) return;
      const props = { x: selected.offsetLeft, width: selected.offsetWidth };
      if (animate && motionEnabled()) window.gsap.to(pill, { ...props, duration: 0.45, ease: "back.out(1.6)" });
      else if (hasGsap()) window.gsap.set(pill, props);
      else Object.assign(pill.style, { transform: `translateX(${props.x}px)`, width: `${props.width}px` });
    };
    place(false);
    tabs.addEventListener("tabchange", () => place(true));
    window.addEventListener("resize", () => place(false));
  });
}

export function initMotion() {
  initTabPills();

  if (!motionEnabled()) {
    document.documentElement.classList.remove("motion-ok");
    window.__motionReady = true;
    document.querySelectorAll("[data-countup]").forEach((el) => countUp(el));
    return;
  }

  const { gsap, ScrollTrigger } = window;
  gsap.registerPlugin(ScrollTrigger);
  gsap.defaults({ ease: EASE, duration: 0.6 });
  initLenis();

  // Page entrance: hero children first, then anything marked for load.
  const hero = gsap.utils.toArray("[data-hero] > *");
  const onLoad = gsap.utils.toArray("[data-reveal-load]");
  const timeline = gsap.timeline({ defaults: { ease: EASE } });
  if (hero.length) timeline.fromTo(hero, { opacity: 0, y: 22 }, { opacity: 1, y: 0, duration: 0.7, stagger: 0.07 }, 0.05);
  if (onLoad.length) timeline.fromTo(onLoad, { opacity: 0, y: 16 }, { opacity: 1, y: 0, duration: 0.55, stagger: 0.06, clearProps: "transform" }, hero.length ? 0.2 : 0.02);

  // Scroll reveals.
  ScrollTrigger.batch("[data-reveal]", {
    start: "top 88%",
    once: true,
    onEnter: (batch) => gsap.fromTo(batch, { opacity: 0, y: 24 }, { opacity: 1, y: 0, duration: 0.7, stagger: 0.08, clearProps: "transform" }),
  });
  gsap.utils.toArray("[data-reveal-group]").forEach((group) => {
    const items = group.querySelectorAll("[data-reveal-item]");
    gsap.fromTo(items, { opacity: 0, y: 26 }, {
      opacity: 1, y: 0, duration: 0.65, stagger: 0.07, clearProps: "transform",
      scrollTrigger: { trigger: group, start: "top 85%", once: true },
    });
  });

  gsap.utils.toArray("[data-grow]").forEach((bar) => {
    gsap.from(bar, { scaleX: 0, transformOrigin: "left center", duration: 1, ease: "power2.out",
      scrollTrigger: { trigger: bar, start: "top 95%", once: true } });
  });
  document.querySelectorAll("[data-countup]").forEach((el) => countUp(el));

  window.__motionReady = true;
  window.addEventListener("load", () => ScrollTrigger.refresh());
}
