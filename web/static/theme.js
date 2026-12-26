"use strict";
/* BASTION theme engine. Loaded synchronously in <head> (before paint) so the
   saved theme and accent are applied with no colour flash.

   The stylesheet is the single source of truth for the default "Ice" look. For
   any other accent, everything blue in it is re-derived in the chosen hue:
     - the accent family (buttons, nav, glows, focus rings)
     - the neutrals: page, panels, borders, text greys and shadows are all
       navy-tinted, so they keep their lightness and just change hue. Lightness
       is what sets contrast, so text stays as readable as it was in Ice.
     - the VLAN colours, OS/tool logos (via html[data-accent]) and the shield mark
   Only --ok/--bad/--warn stay fixed: they mean something.

   Exposed as window.LabTheme for app.js (picker, shield) and bg.js (canvas). */
(() => {
  // accent = the main colour, strong = the gradient's other end, ink = text on it.
  const PALETTES = {
    ice:      { name: "Ice",      dark: ["#38bdf8", "#7dd3fc", "#04202f"], light: ["#0ea5e9", "#0284c7", "#ffffff"] },
    crimson:  { name: "Crimson",  dark: ["#ff4d4d", "#ff7a7a", "#240404"], light: ["#dc2626", "#b91c1c", "#ffffff"] },
    ember:    { name: "Ember",    dark: ["#fb923c", "#fdba74", "#2a1405"], light: ["#ea580c", "#c2410c", "#ffffff"] },
    viridian: { name: "Viridian", dark: ["#4ade80", "#86efac", "#052e16"], light: ["#15803d", "#166534", "#ffffff"] },
    aqua:     { name: "Aqua",     dark: ["#22d3ee", "#67e8f9", "#042f2e"], light: ["#0e7490", "#155e75", "#ffffff"] },
    violet:   { name: "Violet",   dark: ["#a78bfa", "#c4b5fd", "#1e1b4b"], light: ["#7c3aed", "#6d28d9", "#ffffff"] },
    magenta:  { name: "Magenta",  dark: ["#e879f9", "#f0abfc", "#2e0a32"], light: ["#c026d3", "#a21caf", "#ffffff"] },
  };
  const DEFAULT = "ice";
  const ACCENT_VARS = ["--accent", "--accent-strong", "--accent-ink", "--accent-wash", "--glow", "--focus"];
  const NEUTRAL_VARS = ["--bg", "--bg-deep", "--surface", "--surface-solid", "--raised", "--sunk", "--line", "--line-soft",
    "--glass-edge", "--ink", "--ink-2", "--ink-3", "--shadow-1", "--shadow-2", "--shadow-pop",
    "--term-bg", "--term-ink", "--scrim", "--cable-5"];
  const LANE_VARS = ["--cable-1", "--cable-2", "--cable-3", "--cable-4", "--cable-tools", "--cable-attack"];
  const ALL_VARS = [...ACCENT_VARS, ...NEUTRAL_VARS, ...LANE_VARS];
  const root = document.documentElement;

  // ------------------------------------------------------------ colour maths
  // OKLCH keeps perceived lightness steady while the hue changes; HSL does not.
  const hexToRgb = (h) => {
    h = String(h || "").trim().replace(/^#/, "");
    if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    if (!/^[0-9a-f]{6}$/i.test(h)) return null;
    return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
  };
  const toHex = (rgb) => "#" + rgb.map((v) => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, "0")).join("");
  const rgba = (rgb, a) => `rgba(${rgb.map((v) => Math.round(v)).join(", ")}, ${a})`;
  const toLin = (v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
  const toSrgb = (v) => 255 * (v <= 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055);
  const hueGap = (a, b) => Math.abs(((a - b + 540) % 360) - 180);

  function rgbToLch(rgb) {
    const [r, g, b] = rgb.map(toLin);
    const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
    const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
    const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
    const A = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s;
    const B = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s;
    return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, Math.hypot(A, B), (Math.atan2(B, A) * 180 / Math.PI + 360) % 360];
  }
  function lchToRgb(L, C, H) {   // drops chroma until the colour fits in sRGB
    for (let c = C; ; c -= 0.004) {
      const A = Math.max(0, c) * Math.cos(H * Math.PI / 180), B = Math.max(0, c) * Math.sin(H * Math.PI / 180);
      const l = (L + 0.3963377774 * A + 0.2158037573 * B) ** 3;
      const m = (L - 0.1055613458 * A - 0.0638541728 * B) ** 3;
      const s = (L - 0.0894841775 * A - 1.291485548 * B) ** 3;
      const lin = [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
        -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
        -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s];
      if (c <= 0 || lin.every((v) => v >= -0.0005 && v <= 1.0005)) return lin.map((v) => toSrgb(Math.max(0, Math.min(1, v))));
    }
  }
  const relLum = (rgb) => { const [r, g, b] = rgb.map(toLin); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const contrast = (a, b) => { const x = relLum(a), y = relLum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };

  // Re-hue every colour literal inside a string (a CSS value, a shadow, an SVG).
  // `sat` fades the tint for near-grey accents, so a grey pick gives a grey GUI.
  function rehue(text, hue, sat) {
    const turn = (rgb) => { const [L, C] = rgbToLch(rgb); return lchToRgb(L, C * sat, hue); };
    return String(text)
      .replace(/#(?:[0-9a-f]{6}|[0-9a-f]{3})\b/gi, (m) => toHex(turn(hexToRgb(m))))
      .replace(/rgba?\(\s*([\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)\s*(?:[,/]\s*([\d.]+%?)\s*)?\)/gi,
        (m, r, g, b, a) => rgba(turn([+r, +g, +b]), a === undefined ? 1 : a));
  }

  // ------------------------------------------------------------ resolving
  function currentTheme() {
    const attr = root.getAttribute("data-theme");
    if (attr === "light" || attr === "dark") return attr;
    return matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  function accentTriple(key, theme) {   // -> [accent, strong, ink] hexes
    const dark = theme === "dark";
    const rgb = String(key).startsWith("custom:") ? hexToRgb(key.slice(7)) : null;
    if (!rgb) return (Object.hasOwn(PALETTES, key) ? PALETTES[key] : PALETTES[DEFAULT])[theme];
    // The accent is also used for text and icons, so nudge a pick that would
    // vanish (near-black on dark, near-white on light) back to a readable level.
    let [L, C, H] = rgbToLch(rgb);
    L = dark ? Math.max(0.62, Math.min(0.9, L)) : Math.max(0.3, Math.min(0.56, L));
    const accent = lchToRgb(L, C, H), strong = lchToRgb(dark ? Math.min(0.95, L + 0.09) : L - 0.08, C, H);
    const deep = lchToRgb(0.2, Math.min(C, 0.05), H), white = [255, 255, 255];
    return [toHex(accent), toHex(strong), contrast(deep, accent) >= contrast(white, accent) ? toHex(deep) : "#ffffff"];
  }
  // VLAN colours: relatives of the accent, kept clear of each other and of the
  // amber (tools) and rose (attacker) lanes so the range map can still be read.
  function lanes(accentHex, base) {
    const [L, C, H] = rgbToLch(hexToRgb(accentHex));
    const lch = (name, fallback) => rgbToLch(hexToRgb(base[name]) || hexToRgb(fallback));
    const tools = lch("--cable-tools", "#fbbf24"), attack = lch("--cable-attack", "#fb5e7e");
    const grey = C < 0.03;
    if (!grey && hueGap(tools[2], H) < 24) tools[2] = 45;
    if (!grey && hueGap(attack[2], H) < 24) attack[2] = 335;
    const taken = [H, tools[2], attack[2]], pick = [];
    for (const off of [34, -34, 50, -50, 66, -66, 20, -20]) {
      const h = (H + off + 360) % 360;
      if (pick.length < 2 && taken.every((t) => hueGap(t, h) >= 18)) { pick.push(h); taken.push(h); }
    }
    while (pick.length < 2) pick.push(H);
    const up = L < 0.7 ? 1 : -1, hex = (l, c, h) => toHex(lchToRgb(Math.max(0.3, Math.min(0.94, l)), c, h));
    return { "--cable-1": accentHex, "--cable-2": hex(L + 0.06 * up, C * 0.85, pick[0]), "--cable-3": hex(L - 0.07 * up, C * 0.85, pick[1]),
      "--cable-4": hex(L + 0.17 * up, C * 0.45, H), "--cable-tools": hex(...tools), "--cable-attack": hex(...attack) };
  }
  // Full variable set for an accent. `base` holds the stylesheet's own values.
  function resolve(key, theme, base) {
    const dark = theme === "dark", [accent, strong, ink] = accentTriple(key, theme);
    const rgb = hexToRgb(accent), [, C, H] = rgbToLch(rgb), sat = Math.min(1, C / 0.1);
    const out = { "--accent": accent, "--accent-strong": strong, "--accent-ink": ink,
      "--accent-wash": rgba(rgb, dark ? 0.15 : 0.12), "--glow": rgba(rgb, dark ? 0.55 : 0.45), "--focus": accent };
    for (const k of NEUTRAL_VARS) if (base[k]) out[k] = rehue(base[k], H, sat);
    return Object.assign(out, lanes(accent, base));
  }

  // ------------------------------------------------------------ applying
  function accentPref() {
    let key = null;
    try { key = localStorage.getItem("lab-accent"); } catch { /* private mode */ }
    return key && (Object.hasOwn(PALETTES, key) || /^custom:#[0-9a-f]{6}$/i.test(key)) ? key : DEFAULT;
  }

  // The shield mark and favicon are <img>/<link> SVGs that CSS can't reach, so
  // fetch their source once and hand out recoloured copies as data: URIs.
  const art = { mark: { url: "/static/bastion-mark.svg" }, icon: { url: "/static/favicon.svg" } };
  let tint = null;   // { hue, sat } while a non-default accent is on
  const artUrl = (a) => (tint && a.src ? "data:image/svg+xml," + encodeURIComponent(rehue(a.src, tint.hue, tint.sat)) : a.url);
  const markUrl = () => artUrl(art.mark);
  function paintArt() {
    if (tint) for (const a of Object.values(art)) {
      if (!a.src && !a.loading) {
        a.loading = fetch(a.url).then((r) => (r.ok ? r.text() : Promise.reject())).then((t) => { a.src = t; paintArt(); })
          .catch(() => { a.loading = null; });   // the blue original stays; retried on the next change
      }
    }
    const url = markUrl();
    for (const img of document.querySelectorAll("img.brand-logo, .about-mark img")) if (img.getAttribute("src") !== url) img.setAttribute("src", url);
    const link = document.querySelector('link[rel="icon"][type="image/svg+xml"]');
    if (link && link.getAttribute("href") !== artUrl(art.icon)) link.setAttribute("href", artUrl(art.icon));
  }
  function paintChrome(bg) {   // browser UI around the page (Android bar, installed app title bar)
    for (const m of document.querySelectorAll('meta[name="theme-color"]')) {
      if (!m.dataset.base) m.dataset.base = m.content;
      m.content = bg || m.dataset.base;
    }
  }

  function applyAccent(key) {
    key = key || accentPref();
    for (const k of ALL_VARS) root.style.removeProperty(k);   // back to the stylesheet's own values
    root.toggleAttribute("data-accent", key !== DEFAULT);
    tint = null;
    if (key !== DEFAULT) {
      const cs = getComputedStyle(root), base = {};
      for (const k of ALL_VARS) base[k] = cs.getPropertyValue(k).trim();
      const vars = resolve(key, currentTheme(), base);
      for (const k in vars) root.style.setProperty(k, vars[k]);
      const [, C, H] = rgbToLch(hexToRgb(vars["--accent"]));
      tint = { hue: H, sat: Math.min(1, C / 0.1) };
      paintChrome(vars["--bg"]);
    } else paintChrome(null);
    paintArt();
    window.dispatchEvent(new Event("lab-accent"));
  }
  function setAccent(key) {
    try { localStorage.setItem("lab-accent", key); } catch { /* private mode */ }
    applyAccent(key);
  }

  // Before first paint: theme first (so currentTheme() is right), then accent.
  const savedTheme = () => { try { return localStorage.getItem("lab-theme"); } catch { return null; } };
  if (savedTheme() === "light" || savedTheme() === "dark") root.setAttribute("data-theme", savedTheme());
  applyAccent();
  // On "match system", re-derive when the system flips between light and dark.
  matchMedia("(prefers-color-scheme: dark)").addEventListener?.("change", () => {
    if (savedTheme() !== "light" && savedTheme() !== "dark") applyAccent();
  });

  window.LabTheme = { PALETTES, DEFAULT, currentTheme, accentPref, applyAccent, setAccent, markUrl };
})();
