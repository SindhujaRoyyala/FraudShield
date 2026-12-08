// Three.js background: a slowly drifting transaction network. Most nodes are
// calm; now and then one is "flagged" (amber), then resolves to verified (lime)
// or blocked (red) — the story of the product, as ambient motion.
//
// Kept cheap: one Points draw call + one LineSegments draw call, capped pixel
// ratio, paused when off-screen or the tab is hidden, and a single still frame
// when the user prefers reduced motion. Skipped entirely on small screens.
import * as THREE from "../../vendor/three.module.min.js";
import { reducedMotion } from "../animations.js";

const CALM = new THREE.Color("#7FB59C");
const FLAGGED = new THREE.Color("#F6C768");
const VERIFIED = new THREE.Color("#C8F169");
const BLOCKED = new THREE.Color("#FF8A73");
const LINK_DISTANCE = 2.1;

function buildScene(canvas) {
  const count = Number(canvas.dataset.density || 120);
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "low-power" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.75));
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(50, 1, 0.1, 100);
  camera.position.set(0, 0, 13);

  const positions = new Float32Array(count * 3);
  const colors = new Float32Array(count * 3);
  const base = [];
  for (let i = 0; i < count; i += 1) {
    const point = new THREE.Vector3((Math.random() - 0.5) * 22, (Math.random() - 0.5) * 12, (Math.random() - 0.5) * 8);
    base.push({ point, phase: Math.random() * Math.PI * 2, speed: 0.25 + Math.random() * 0.35, state: null });
    point.toArray(positions, i * 3);
    CALM.toArray(colors, i * 3);
  }

  const nodeGeometry = new THREE.BufferGeometry();
  nodeGeometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  nodeGeometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));
  const sprite = (() => {
    const size = 64;
    const element = document.createElement("canvas");
    element.width = element.height = size;
    const context = element.getContext("2d");
    const gradient = context.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
    gradient.addColorStop(0, "rgba(255,255,255,1)");
    gradient.addColorStop(0.35, "rgba(255,255,255,.9)");
    gradient.addColorStop(1, "rgba(255,255,255,0)");
    context.fillStyle = gradient;
    context.fillRect(0, 0, size, size);
    return new THREE.CanvasTexture(element);
  })();
  const nodes = new THREE.Points(nodeGeometry, new THREE.PointsMaterial({
    size: 0.24, map: sprite, vertexColors: true, transparent: true, opacity: 0.95, depthWrite: false,
  }));

  // Links between nodes that start close together (computed once).
  const pairs = [];
  for (let a = 0; a < count; a += 1) {
    for (let b = a + 1; b < count; b += 1) {
      if (base[a].point.distanceTo(base[b].point) < LINK_DISTANCE) pairs.push(a, b);
    }
  }
  const linkPositions = new Float32Array(pairs.length * 3);
  const linkGeometry = new THREE.BufferGeometry();
  linkGeometry.setAttribute("position", new THREE.BufferAttribute(linkPositions, 3));
  const links = new THREE.LineSegments(linkGeometry, new THREE.LineBasicMaterial({ color: 0x7fb59c, transparent: true, opacity: 0.16 }));

  const group = new THREE.Group();
  group.add(links, nodes);
  scene.add(group);

  const pointer = { x: 0, y: 0 };
  const color = new THREE.Color();
  let nextFlagAt = 1.2;

  function resize() {
    const { clientWidth: width, clientHeight: height } = canvas.parentElement;
    renderer.setSize(width, height, false);
    camera.aspect = width / Math.max(height, 1);
    camera.updateProjectionMatrix();
  }

  function update(time) {
    // Start a new "transaction under review" every so often.
    if (time > nextFlagAt) {
      const node = base[Math.floor(Math.random() * count)];
      if (!node.state) node.state = { start: time, outcome: Math.random() < 0.6 ? VERIFIED : BLOCKED };
      nextFlagAt = time + 0.7 + Math.random() * 1.1;
    }
    for (let i = 0; i < count; i += 1) {
      const node = base[i];
      const offset = i * 3;
      positions[offset] = node.point.x + Math.sin(time * node.speed + node.phase) * 0.28;
      positions[offset + 1] = node.point.y + Math.cos(time * node.speed * 0.8 + node.phase) * 0.28;
      positions[offset + 2] = node.point.z;

      if (node.state) {
        const age = time - node.state.start;
        if (age < 1.6) color.copy(CALM).lerp(FLAGGED, Math.min(age / 0.3, 1));
        else if (age < 3.4) color.copy(FLAGGED).lerp(node.state.outcome, Math.min((age - 1.6) / 0.4, 1));
        else if (age < 4.6) color.copy(node.state.outcome).lerp(CALM, (age - 3.4) / 1.2);
        else { color.copy(CALM); node.state = null; }
        color.toArray(colors, offset);
      }
    }
    for (let i = 0; i < pairs.length; i += 1) {
      const source = pairs[i] * 3;
      linkPositions[i * 3] = positions[source];
      linkPositions[i * 3 + 1] = positions[source + 1];
      linkPositions[i * 3 + 2] = positions[source + 2];
    }
    nodeGeometry.attributes.position.needsUpdate = true;
    nodeGeometry.attributes.color.needsUpdate = true;
    linkGeometry.attributes.position.needsUpdate = true;

    group.rotation.y += (pointer.x * 0.12 - group.rotation.y) * 0.04;
    group.rotation.x += (-pointer.y * 0.08 - group.rotation.x) * 0.04;
    renderer.render(scene, camera);
  }

  resize();
  update(0);
  if (reducedMotion) return; // one still frame is enough

  let visible = true;
  let frame = null;
  const clock = new THREE.Clock();
  const loop = () => {
    frame = null;
    if (!visible || document.hidden) return;
    update(clock.getElapsedTime());
    frame = requestAnimationFrame(loop);
  };
  const wake = () => { if (frame === null && visible && !document.hidden) frame = requestAnimationFrame(loop); };

  new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; wake(); }).observe(canvas);
  document.addEventListener("visibilitychange", wake);
  window.addEventListener("resize", resize);
  window.addEventListener("pointermove", (event) => {
    pointer.x = (event.clientX / window.innerWidth) * 2 - 1;
    pointer.y = (event.clientY / window.innerHeight) * 2 - 1;
  }, { passive: true });
  wake();
}

export function initNetworkScenes() {
  if (window.innerWidth < 640) return; // phones get the static gradient instead
  document.querySelectorAll("[data-network-scene]").forEach((canvas) => {
    if (canvas.offsetParent === null) return; // hidden at this breakpoint
    try { buildScene(canvas); } catch (error) { console.warn("3D background unavailable:", error); }
  });
}
