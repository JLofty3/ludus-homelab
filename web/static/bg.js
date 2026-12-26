"use strict";
/* BASTION live background — a drifting range-network constellation drawn on a
   full-viewport canvas behind the app. Ice-cyan nodes and links, a slow current,
   and the occasional signal pulse travelling an edge. Cheap: a few dozen nodes,
   capped by viewport area, paused when the tab is hidden, and reduced to a single
   static frame when the viewer prefers reduced motion. */
(() => {
  const canvas = document.getElementById("bg-canvas");
  if (!canvas || !canvas.getContext) return;
  const ctx = canvas.getContext("2d", { alpha: true });
  const reduce = matchMedia("(prefers-reduced-motion: reduce)");

  let W = 0, H = 0, dpr = 1, nodes = [], links = [], pulses = [], raf = 0, running = false;
  let accent = [120, 200, 250], violet = [160, 140, 240];

  function readColours() {
    const cs = getComputedStyle(document.documentElement);
    const a = parseColour(cs.getPropertyValue("--accent"));
    const v = parseColour(cs.getPropertyValue("--cable-3"));
    // Mutate in place so existing nodes (which hold these arrays by reference)
    // recolour too, not just lines and new nodes.
    if (a) accent.splice(0, 3, a[0], a[1], a[2]);
    if (v) violet.splice(0, 3, v[0], v[1], v[2]);
  }
  // Accept #rgb/#rrggbb; anything else keeps the last good colour.
  function parseColour(s) {
    s = (s || "").trim();
    const m = s.match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/i);
    if (!m) return null;
    let h = m[1];
    if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
  }
  const rgba = (c, a) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;

  function resize() {
    dpr = Math.min(2, window.devicePixelRatio || 1);
    W = window.innerWidth; H = window.innerHeight;   // CSS sizes the element to 100%; set the backing store
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    build();
  }

  function build() {
    // One node per ~26k px², clamped — denser screens stay light.
    const count = Math.max(14, Math.min(64, Math.round((W * H) / 26000)));
    nodes = [];
    for (let i = 0; i < count; i++) {
      nodes.push({
        x: Math.random() * W, y: Math.random() * H,
        vx: (Math.random() - 0.5) * 0.14, vy: (Math.random() - 0.5) * 0.14,
        r: Math.random() * 1.6 + 1.1,
        hue: Math.random() < 0.25 ? violet : accent,
      });
    }
    pulses = [];
  }

  const LINK = 168;            // px: nodes closer than this are wired together
  function step() {
    ctx.clearRect(0, 0, W, H);
    // drift
    for (const n of nodes) {
      n.x += n.vx; n.y += n.vy;
      if (n.x < -20) n.x = W + 20; else if (n.x > W + 20) n.x = -20;
      if (n.y < -20) n.y = H + 20; else if (n.y > H + 20) n.y = -20;
    }
    // links
    links = [];
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const a = nodes[i], b = nodes[j];
        const dx = a.x - b.x, dy = a.y - b.y;
        const d2 = dx * dx + dy * dy;
        if (d2 < LINK * LINK) {
          const t = 1 - Math.sqrt(d2) / LINK;
          links.push([a, b, t]);
          ctx.strokeStyle = rgba(accent, 0.16 * t);
          ctx.lineWidth = 1;
          ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
        }
      }
    }
    // nodes
    for (const n of nodes) {
      ctx.beginPath(); ctx.arc(n.x, n.y, n.r, 0, 6.2832);
      ctx.fillStyle = rgba(n.hue, 0.6); ctx.fill();
      ctx.beginPath(); ctx.arc(n.x, n.y, n.r * 2.4, 0, 6.2832);
      ctx.fillStyle = rgba(n.hue, 0.06); ctx.fill();
    }
    // occasional signal pulse down a live link
    if (links.length && Math.random() < 0.045) {
      const [a, b] = links[(Math.random() * links.length) | 0];
      pulses.push({ a, b, t: 0 });
    }
    for (let i = pulses.length - 1; i >= 0; i--) {
      const p = pulses[i]; p.t += 0.03;
      if (p.t >= 1) { pulses.splice(i, 1); continue; }
      const x = p.a.x + (p.b.x - p.a.x) * p.t, y = p.a.y + (p.b.y - p.a.y) * p.t;
      ctx.beginPath(); ctx.arc(x, y, 2, 0, 6.2832);
      ctx.fillStyle = rgba(accent, 0.9 * (1 - p.t)); ctx.fill();
    }
    raf = requestAnimationFrame(step);
  }

  function staticFrame() {   // reduced-motion: one calm frame, no loop
    step();
    cancelAnimationFrame(raf); raf = 0;
  }

  function start() {
    if (running) return; running = true;
    if (reduce.matches) staticFrame(); else { cancelAnimationFrame(raf); raf = requestAnimationFrame(step); }
  }
  function stop() { running = false; cancelAnimationFrame(raf); raf = 0; }

  readColours();
  resize();
  start();

  let rt;
  window.addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(resize, 150); });
  document.addEventListener("visibilitychange", () => { if (document.hidden) stop(); else start(); });
  reduce.addEventListener?.("change", () => { stop(); start(); });
  // Re-sample palette when the theme toggle flips data-theme.
  new MutationObserver(() => { readColours(); }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  // Re-sample when the accent colour changes (theme.js sets CSS vars, not data-theme).
  window.addEventListener("lab-accent", () => { readColours(); stop(); start(); });
})();
