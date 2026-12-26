"use strict";
/* BASTION theme engine. Loaded synchronously in <head> (before paint) so the
   saved theme and accent are applied with no colour flash. Everything ice-blue
   in the UI derives from a small accent family of CSS variables, so recolouring
   the GUI is just a matter of overriding them:
     --accent --accent-strong --accent-ink --accent-wash --glow --focus
   Semantic colours (--ok/--bad/--warn) and the categorical VLAN cable colours
   are deliberately left alone, so success/error/warning stay recognisable.

   Exposed as window.LabTheme for app.js (the picker UI) and bg.js (the canvas). */
(() => {
  // Per-preset base hues, hand-picked per theme. accent = the main colour,
  // strong = the gradient's lighter/stronger end, ink = text on an accent fill.
  // wash/glow/focus are derived from accent so the table stays small.
  const PALETTES = {
    ice:      { name: "Ice",      dark: ["#38bdf8", "#7dd3fc", "#04202f"], light: ["#0ea5e9", "#0284c7", "#ffffff"] },
    crimson:  { name: "Crimson",  dark: ["#f87171", "#fca5a5", "#2a0a0a"], light: ["#ef4444", "#dc2626", "#ffffff"] },
    ember:    { name: "Ember",    dark: ["#fb923c", "#fdba74", "#2a1405"], light: ["#f97316", "#ea580c", "#ffffff"] },
    viridian: { name: "Viridian", dark: ["#4ade80", "#86efac", "#052e16"], light: ["#16a34a", "#15803d", "#ffffff"] },
    aqua:     { name: "Aqua",     dark: ["#22d3ee", "#67e8f9", "#042f2e"], light: ["#06b6d4", "#0891b2", "#ffffff"] },
    violet:   { name: "Violet",   dark: ["#a78bfa", "#c4b5fd", "#1e1b4b"], light: ["#8b5cf6", "#7c3aed", "#ffffff"] },
    magenta:  { name: "Magenta",  dark: ["#e879f9", "#f0abfc", "#2e0a32"], light: ["#d946ef", "#c026d3", "#ffffff"] },
  };
  const DEFAULT = "ice";

  const hexToRgb = (h) => {
    h = String(h || "").trim().replace(/^#/, "");
    if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    if (!/^[0-9a-f]{6}$/i.test(h)) return null;
    return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
  };
  const toHex = (rgb) => "#" + rgb.map((v) => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, "0")).join("");
  const rgba = (rgb, a) => `rgba(${rgb[0]},${rgb[1]},${rgb[2]},${a})`;
  const mix = (rgb, target, amt) => rgb.map((v, i) => v + (target[i] - v) * amt);
  const luminance = (rgb) => (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255;

  function currentTheme() {
    const attr = document.documentElement.getAttribute("data-theme");
    if (attr === "light" || attr === "dark") return attr;
    return matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  }

  // Resolve an accent key (preset name, or "custom:#rrggbb") into the full var set
  // for the given theme. Custom colours derive strong/ink/etc. so any hue works.
  function resolve(key, theme) {
    const dark = theme === "dark";
    let accentHex, strongHex, inkHex;
    if (typeof key === "string" && key.indexOf("custom:") === 0) {
      const rgb = hexToRgb(key.slice(7));
      if (!rgb) return resolve(DEFAULT, theme);
      accentHex = toHex(rgb);
      // strong = the gradient's far end: lighter in dark, deeper in light.
      strongHex = toHex(mix(rgb, dark ? [255, 255, 255] : [0, 0, 0], dark ? 0.22 : 0.18));
      // ink = text on an accent fill: pick whichever contrasts.
      inkHex = luminance(rgb) > 0.55 ? "#0a1420" : "#ffffff";
    } else {
      const p = PALETTES[key] || PALETTES[DEFAULT];
      [accentHex, strongHex, inkHex] = dark ? p.dark : p.light;
    }
    const accent = hexToRgb(accentHex);
    return {
      "--accent": accentHex,
      "--accent-strong": strongHex,
      "--accent-ink": inkHex,
      "--accent-wash": rgba(accent, dark ? 0.15 : 0.12),
      "--glow": rgba(accent, dark ? 0.55 : 0.45),
      "--focus": accentHex,
    };
  }

  function accentPref() {
    try { return localStorage.getItem("lab-accent") || DEFAULT; } catch { return DEFAULT; }
  }

  function applyAccent(key) {
    const vars = resolve(key || accentPref(), currentTheme());
    const s = document.documentElement.style;
    if (key && key !== DEFAULT) {
      for (const k in vars) s.setProperty(k, vars[k]);
    } else {
      // Default: clear overrides so the stylesheet's own values win (keeps the
      // two built-in themes exactly as designed).
      for (const k in vars) s.removeProperty(k);
    }
    try { window.dispatchEvent(new Event("lab-accent")); } catch { /* older engines */ }
  }

  function setAccent(key) {
    try { localStorage.setItem("lab-accent", key); } catch { /* private mode */ }
    applyAccent(key);
  }

  // Early apply, before first paint: theme first (so currentTheme() is right),
  // then accent. app.js owns the theme toggle; we only seed it here.
  try {
    const t = localStorage.getItem("lab-theme");
    if (t === "light" || t === "dark") document.documentElement.setAttribute("data-theme", t);
  } catch { /* private mode */ }
  applyAccent(accentPref());

  // In auto theme, re-derive the accent when the system flips light/dark.
  try {
    matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => {
      const t = (() => { try { return localStorage.getItem("lab-theme"); } catch { return null; } })();
      if (t !== "light" && t !== "dark") applyAccent(accentPref());
    });
  } catch { /* Safari <14 */ }

  window.LabTheme = { PALETTES, DEFAULT, resolve, currentTheme, accentPref, applyAccent, setAccent };
})();
