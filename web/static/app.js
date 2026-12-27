"use strict";
/* BASTION - front end for the Ludus homelab launcher.
   Plain DOM, no framework. Everything shown comes from /api/* on the same
   server; text is always set with textContent, never as HTML. */
(() => {
  const app = document.getElementById("app");
  const toasts = document.getElementById("toasts");

  // ---------------------------------------------------------------- helpers
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === undefined || v === null || v === false) continue;
      if (k === "class") el.className = v;
      else if (k === "text") el.textContent = v;
      else if (k === "vars") for (const [name, val] of Object.entries(v)) el.style.setProperty(name, val);
      else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else if (v === true) el.setAttribute(k, "");
      else el.setAttribute(k, v);
    }
    for (const kid of kids.flat(Infinity)) {
      if (kid === null || kid === undefined || kid === false) continue;
      el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    }
    return el;
  }

  const gb = (n) => (n === null || n === undefined ? "?" : (Math.round(n * 10) / 10).toString()) + " GB";
  const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
  const when = (iso) => {
    if (!iso || iso.startsWith("0001")) return "never";
    const d = new Date(iso);
    return isNaN(d) ? "never" : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  };

  const diffLabel = (k) => k ? k.charAt(0).toUpperCase() + k.slice(1) : "";
  const ago = (ts) => {
    const s = Math.max(0, Date.now() / 1000 - ts);
    if (s < 60) return "just now";
    if (s < 3600) return Math.floor(s / 60) + "m ago";
    if (s < 86400) return Math.floor(s / 3600) + "h ago";
    return Math.floor(s / 86400) + "d ago";
  };

  // Loading affordances: a shimmer skeleton and an indeterminate progress bar.
  function skeletonStack(lines) {
    return h("div", { class: "sk-stack", "aria-hidden": "true" },
      Array.from({ length: lines || 3 }, () => h("div", { class: "skeleton sk-line" })));
  }
  function loadingBar(label, calm) {
    return h("div", { class: "loading", role: "status" },
      h("div", { class: "progress" + (calm ? " calm" : "") }, h("span")),
      label ? h("p", { class: "muted", text: label }) : null);
  }
  // A table that scrolls sideways on a narrow screen instead of overflowing it.
  function scrollTable(...kids) { return h("div", { class: "table-wrap" }, h("table", {}, ...kids)); }
  // Like scrollTable, but the table collapses into stacked cards on phones (see the
  // table.cardify CSS). Tag each body <td> with data-label="Column" so the card view
  // can show "Column: value"; the first cell is treated as the card's title.
  function cardTable(...kids) { return h("div", { class: "table-wrap" }, h("table", { class: "cardify" }, ...kids)); }

  // ---------------------------------------------------------------- icons
  // Original line glyphs, drawn on a 24x24 grid. Not any product's logo.
  const SVGNS = "http://www.w3.org/2000/svg";
  const ICONS = {
    dot: [["circle", { cx: 12, cy: 12, r: 3 }]],
    windows: [["rect", { x: 3, y: 4, width: 18, height: 13, rx: 1.5 }], ["path", { d: "M8 20h8M12 17v3" }]],
    linux: [["rect", { x: 3, y: 4, width: 18, height: 16, rx: 1.5 }], ["path", { d: "M7 9l3 3-3 3M13 16h4" }]],
    kali: [["circle", { cx: 12, cy: 12, r: 7 }], ["path", { d: "M12 2v3M12 19v3M2 12h3M19 12h3" }], ["circle", { cx: 12, cy: 12, r: 2 }]],
    tool: [["path", { d: "M12 3l7 3v5c0 4.5-3 7.6-7 9-4-1.4-7-4.5-7-9V6z" }]],
    server: [["rect", { x: 4, y: 4, width: 16, height: 7, rx: 1.5 }], ["rect", { x: 4, y: 13, width: 16, height: 7, rx: 1.5 }], ["path", { d: "M7 7.5h.01M7 16.5h.01" }]],
    dc: [["rect", { x: 4, y: 4, width: 16, height: 7, rx: 1.5 }], ["rect", { x: 4, y: 13, width: 16, height: 7, rx: 1.5 }], ["path", { d: "M7 7.5h.01M7 16.5h.01M16 7.5l1 1 2-2" }]],
    router: [["circle", { cx: 12, cy: 12, r: 3 }], ["path", { d: "M12 2v4M12 18v4M2 12h4M18 12h4M5 5l2.5 2.5M19 5l-2.5 2.5M5 19l2.5-2.5M19 19l-2.5-2.5" }]],
    siem: [["path", { d: "M3 12h4l2-6 4 12 2-6h6" }]],
    edr: [["path", { d: "M12 3l7 3v5c0 4.5-3 7.6-7 9-4-1.4-7-4.5-7-9V6z" }], ["path", { d: "M9 12l2 2 4-4" }]],
    dfir: [["circle", { cx: 11, cy: 11, r: 6 }], ["path", { d: "M20 20l-4.6-4.6" }]],
    activity: [["circle", { cx: 12, cy: 7, r: 3 }], ["path", { d: "M6 21v-1.5A4.5 4.5 0 0110.5 15h3A4.5 4.5 0 0118 19.5V21" }], ["path", { d: "M3 10c1-1 1-3 0-4M21 10c-1-1-1-3 0-4" }]],
    ad: [["circle", { cx: 9, cy: 8, r: 3 }], ["path", { d: "M3 20v-1a5 5 0 015-5h2a5 5 0 015 5v1" }], ["path", { d: "M16 11a3 3 0 000-6M21 20v-1a5 5 0 00-3-4.6" }]],
    eye: [["path", { d: "M2 12s4-7 10-7 10 7 10 7-4 7-10 7-10-7-10-7z" }], ["circle", { cx: 12, cy: 12, r: 2.5 }]],
    build: [["rect", { x: 3, y: 3, width: 18, height: 18, rx: 2 }], ["path", { d: "M12 8v8M8 12h8" }]],
    grid: [["rect", { x: 3, y: 3, width: 7, height: 7, rx: 1 }], ["rect", { x: 14, y: 3, width: 7, height: 7, rx: 1 }], ["rect", { x: 3, y: 14, width: 7, height: 7, rx: 1 }], ["rect", { x: 14, y: 14, width: 7, height: 7, rx: 1 }]],
    stack: [["ellipse", { cx: 12, cy: 6, rx: 8, ry: 3 }], ["path", { d: "M4 6v6c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6" }]],
    connect: [["path", { d: "M9 15l-3 3a2.8 2.8 0 01-4-4l3-3M15 9l3-3a2.8 2.8 0 014 4l-3 3M9.5 9.5l5 5" }]],
    key: [["circle", { cx: 8, cy: 12, r: 4 }], ["path", { d: "M11.5 12H21M18 12v3M21 12v2.5" }]],
    palette: [["path", { d: "M12 3C12 3 6 10 6 14.5a6 6 0 0 0 12 0C18 10 12 3 12 3Z" }]],
    cpu: [["rect", { x: 6, y: 6, width: 12, height: 12, rx: 1.5 }], ["path", { d: "M9 2v2M15 2v2M9 20v2M15 20v2M2 9h2M2 15h2M20 9h2M20 15h2" }]],
    clock: [["circle", { cx: 12, cy: 12, r: 9 }], ["path", { d: "M12 7v5l3.5 2" }]],
    download: [["path", { d: "M12 3v12M7 11l5 5 5-5" }], ["path", { d: "M4 20h16" }]],
    spark: [["path", { d: "M12 3l2 5 5 2-5 2-2 5-2-5-5-2 5-2z" }]],
    warning: [["path", { d: "M12 3l9.5 17H2.5z" }], ["path", { d: "M12 10v4M12 17.5h.01" }]],
    refresh: [["path", { d: "M3.5 12a8.5 8.5 0 0114.5-6l2.5 2.3" }], ["path", { d: "M20.5 4v4.3h-4.3" }],
      ["path", { d: "M20.5 12a8.5 8.5 0 01-14.5 6l-2.5-2.3" }], ["path", { d: "M3.5 20v-4.3h4.3" }]],
    sun: [["circle", { cx: 12, cy: 12, r: 4 }], ["path", { d: "M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M19 5l-1.5 1.5M6.5 17.5L5 19" }]],
    moon: [["path", { d: "M20 14a8 8 0 01-10-10 8 8 0 1010 10z" }]],
    auto: [["circle", { cx: 12, cy: 12, r: 9 }], ["path", { d: "M12 3a9 9 0 010 18z", fill: "currentColor", stroke: "none" }]],
    cube: [["path", { d: "M12 2l8 4.5v9L12 20l-8-4.5v-9z" }], ["path", { d: "M12 2v18M4 6.5l8 4.5 8-4.5" }]],
    film: [["rect", { x: 3, y: 4, width: 18, height: 16, rx: 2 }], ["path", { d: "M7 4v16M17 4v16M3 9h4M17 9h4M3 15h4M17 15h4" }]],
    folder: [["path", { d: "M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2z" }]],
    ram: [["rect", { x: 2, y: 8, width: 20, height: 8, rx: 1 }], ["path", { d: "M6 16v2.5M10 16v2.5M14 16v2.5M18 16v2.5M6.5 11h2M11 11h2M15.5 11h2" }]],
    disk: [["rect", { x: 3, y: 5, width: 18, height: 14, rx: 2 }], ["circle", { cx: 12, cy: 12, r: 3.5 }], ["circle", { cx: 12, cy: 12, r: 1, fill: "currentColor", stroke: "none" }]],
    logo: [["rect", { x: 3, y: 4, width: 11, height: 16, rx: 2.5 }], ["path", { d: "M14 8.5h6M14 12h5M14 15.5h3" }],
      ["circle", { cx: 7, cy: 8, r: 1.1, fill: "currentColor", stroke: "none" }], ["circle", { cx: 7, cy: 12, r: 1.1, fill: "currentColor", stroke: "none" }]],
    check: [["path", { d: "M4.5 12.5l4.5 4.5L19.5 6.5" }]],
    shield: [["path", { d: "M12 3l7 3v5c0 4.5-3 7.6-7 9-4-1.4-7-4.5-7-9V6z" }], ["path", { d: "M9 12l2 2 4-4" }]],
    phone: [["rect", { x: 7, y: 2.5, width: 10, height: 19, rx: 2 }], ["path", { d: "M11 18.5h2" }]],
    people: [["circle", { cx: 8, cy: 8, r: 2.6 }], ["circle", { cx: 16, cy: 8, r: 2.6 }],
      ["path", { d: "M3.5 19v-1a4 4 0 014-4h1a4 4 0 013.4 1.9M12.6 15.9A4 4 0 0115.5 14h1a4 4 0 014 4v1" }]],
    flag: [["path", { d: "M5 21V4M5 4.5c5-2.5 8 2.5 14 0v9c-6 2.5-9-2.5-14 0" }]],
    bell: [["path", { d: "M6 16.5V11a6 6 0 0112 0v5.5l1.5 2h-15z" }], ["path", { d: "M10 21h4" }]],
    power: [["path", { d: "M12 3v8" }], ["path", { d: "M7 6.6a7.5 7.5 0 1010 0" }]],
    bookmark: [["path", { d: "M6 3.5h12v17l-6-4.5-6 4.5z" }]],
    info: [["circle", { cx: 12, cy: 12, r: 9 }], ["path", { d: "M12 11v5.5" }], ["circle", { cx: 12, cy: 7.8, r: 1, fill: "currentColor", stroke: "none" }]],
    chip: [["rect", { x: 6, y: 6, width: 12, height: 12, rx: 1.5 }], ["rect", { x: 9.5, y: 9.5, width: 5, height: 5, rx: 0.8 }], ["path", { d: "M9 2v2M15 2v2M9 20v2M15 20v2M2 9h2M2 15h2M20 9h2M20 15h2" }]],
    more: [["circle", { cx: 5, cy: 12, r: 1.5, fill: "currentColor", stroke: "none" }], ["circle", { cx: 12, cy: 12, r: 1.5, fill: "currentColor", stroke: "none" }], ["circle", { cx: 19, cy: 12, r: 1.5, fill: "currentColor", stroke: "none" }]],
  };

  function icon(name, cls) {
    const el = document.createElementNS(SVGNS, "svg");
    el.setAttribute("class", "ico" + (cls ? " " + cls : ""));
    el.setAttribute("viewBox", "0 0 24 24");
    el.setAttribute("aria-hidden", "true");
    for (const [tag, attrs] of (ICONS[name] || ICONS.dot)) {
      const node = document.createElementNS(SVGNS, tag);
      for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
      el.append(node);
    }
    return el;
  }

  // ---------------------------------------------------------------- logos
  // Official brand marks (simple-icons, in brand colour) + original glyphs for the
  // niche security tools, supplied by logos.js. logo() tries a brand mark, then a
  // glyph, then falls back to the line-icon set so nothing ever renders blank.
  const LOGOS = (window.BASTION_LOGOS || { BRAND: {}, GLYPH: {}, TINT: {} });
  function darkNow() {
    const t = document.documentElement.getAttribute("data-theme");
    if (t === "dark") return true;
    if (t === "light") return false;
    return matchMedia("(prefers-color-scheme: dark)").matches;
  }
  function brandFill(hex) {   // lift near-black brand colours (GitHub, Apple) onto the navy glass
    const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");
    if (!m) return hex || "currentColor";
    const n = parseInt(m[1], 16), r = n >> 16, g = (n >> 8) & 255, b = n & 255;
    if (darkNow() && 0.2126 * r + 0.7152 * g + 0.0722 * b < 60) return "#cfe3f5";
    return hex;
  }
  function svgEl(cls) {
    const el = document.createElementNS(SVGNS, "svg");
    el.setAttribute("class", cls); el.setAttribute("viewBox", "0 0 24 24"); el.setAttribute("aria-hidden", "true");
    return el;
  }
  function logo(name, cls) {
    const b = LOGOS.BRAND[name];
    if (b) {
      const el = svgEl("logo" + (cls ? " " + cls : ""));
      const p = document.createElementNS(SVGNS, "path");
      p.setAttribute("d", b.path); p.setAttribute("fill", brandFill(b.hex));
      el.append(p);
      return el;
    }
    const g = LOGOS.GLYPH[name];
    if (g) {
      const el = svgEl("logo glyph" + (cls ? " " + cls : ""));
      if (LOGOS.TINT[name]) el.style.color = LOGOS.TINT[name];
      for (const [tag, attrs] of g) {
        const node = document.createElementNS(SVGNS, tag);
        for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
        el.append(node);
      }
      return el;
    }
    return icon(name, cls);
  }
  function osKey(t) {   // template string -> OS logo key
    t = String(t || "").toLowerCase();
    if (t.includes("win")) return "windows";
    if (t.includes("kali")) return "kali";
    if (t.includes("ubuntu")) return "ubuntu";
    if (t.includes("debian")) return "debian";
    if (t.includes("rocky")) return "rocky";
    if (t.includes("fedora")) return "fedora";
    if (t.includes("rhel") || t.includes("redhat") || t.includes("centos")) return "redhat";
    return "linux";
  }
  function vmIcon(vm) {
    const dc = vm.is_dc || (vm.tags || []).some((t) => String(t).startsWith("DC for"));
    if (vm.router || vm.kind === "router") return icon("router", "k-router");
    if (dc) return logo("windows", "k-dc");
    const kind = vm.kind || vm.family || "linux";
    if (kind === "windows") return logo("windows", "k-windows");
    if (kind === "kali") return logo("kali", "k-kali");
    if (kind === "tool") return icon("tool", "k-tool");
    const distro = vm.template ? osKey(vm.template) : (vm.family ? osKey(vm.family) : "linux");
    return logo(distro, "k-linux");
  }
  const ADDON_LOGO = { elastic: "elastic", wazuh: "wazuh", velociraptor: "velociraptor",
    arkime: "arkime", caldera: "caldera", atomic: "atomic", sysmon: "sysmon",
    wallpaper: "wallpaper", dfir: "dfir", ghosts: "ghosts" };
  function addonLogo(key, cls) { return logo(ADDON_LOGO[key] || "tool", cls); }
  function toolLogo(label, cls) {   // TOOL_ACCESS label -> logo key
    const s = String(label || "").toLowerCase();
    const k = s.includes("elastic") ? "elastic" : s.includes("kibana") ? "kibana"
      : s.includes("wazuh") ? "wazuh" : s.includes("velociraptor") ? "velociraptor"
      : s.includes("arkime") ? "arkime" : s.includes("caldera") ? "caldera"
      : s.includes("ghost") ? "ghosts" : s.includes("grafana") ? "grafana"
      : s.includes("sigma") ? "sigma" : s.includes("hayabusa") ? "hayabusa"
      : s.includes("chainsaw") ? "chainsaw" : s.includes("atomic") ? "atomic"
      : s.includes("sysmon") ? "sysmon" : "tool";
    return logo(k, cls);
  }
  function labIcon(l) {
    const b = String(l.blueprint || "");
    if (b.includes("minecraft")) return logo("minecraft");
    if (b.includes("jellyfin")) return logo("jellyfin");
    if (b.includes("samba")) return logo("samba");
    if (b.includes("linux")) return logo("linux");
    if (b.includes("goad") || b.includes("ad")) return logo("windows");
    return icon("grid");
  }
  function brandMark(cls) {   // the BASTION shield mark, as an <img> so its gradients survive
    return h("img", { class: "brand-logo" + (cls ? " " + cls : ""), src: window.LabTheme ? LabTheme.markUrl() : "/static/bastion-mark.svg",
      alt: "", width: "34", height: "37" });
  }

  function netArt() {
    // A faint, fixed topology motif. Decorative, not data.
    const el = document.createElementNS(SVGNS, "svg");
    el.setAttribute("class", "netart"); el.setAttribute("viewBox", "0 0 400 300");
    el.setAttribute("preserveAspectRatio", "xMidYMid slice"); el.setAttribute("aria-hidden", "true");
    const pts = [[60, 60], [150, 40], [250, 90], [340, 50], [40, 160], [130, 150], [220, 190], [320, 160],
      [90, 250], [200, 260], [300, 240], [360, 200]];
    const links = [[0, 1], [1, 2], [2, 3], [0, 4], [1, 5], [2, 6], [3, 7], [4, 5], [5, 6], [6, 7],
      [4, 8], [5, 9], [6, 10], [7, 11], [8, 9], [9, 10], [10, 11]];
    for (const [a, b] of links) {
      const ln = document.createElementNS(SVGNS, "line");
      ln.setAttribute("x1", pts[a][0]); ln.setAttribute("y1", pts[a][1]);
      ln.setAttribute("x2", pts[b][0]); ln.setAttribute("y2", pts[b][1]);
      el.append(ln);
    }
    for (const [x, y] of pts) {
      const c = document.createElementNS(SVGNS, "circle");
      c.setAttribute("cx", x); c.setAttribute("cy", y); c.setAttribute("r", 2.5);
      el.append(c);
    }
    return el;
  }

  // ---------------------------------------------------------------- theme
  function applyTheme(mode) {
    if (mode === "light" || mode === "dark") document.documentElement.setAttribute("data-theme", mode);
    else document.documentElement.removeAttribute("data-theme");
  }
  function themePref() { try { return localStorage.getItem("lab-theme") || "auto"; } catch { return "auto"; } }
  function setTheme(mode) {
    try { localStorage.setItem("lab-theme", mode); } catch { /* private mode */ }
    applyTheme(mode);
    // The accent shades differ per theme, so re-derive them for the new theme.
    if (window.LabTheme) LabTheme.applyAccent(LabTheme.accentPref());
    const row = document.getElementById("theme-toggle");
    if (row) for (const b of row.children) b.setAttribute("aria-pressed", String(b.dataset.mode === mode));
  }
  function themeToggle() {
    const pref = themePref();
    const btn = (mode, ic, label) => h("button", { type: "button", "data-mode": mode, title: label,
      "aria-label": label, "aria-pressed": String(pref === mode), onclick: () => setTheme(mode) }, icon(ic));
    return h("div", { class: "theme-toggle", id: "theme-toggle", role: "group", "aria-label": "Colour theme" },
      btn("light", "sun", "Light"), btn("auto", "auto", "Match system"), btn("dark", "moon", "Dark"));
  }

  // Accent-colour picker: a palette button that opens a popover of preset swatches
  // plus a custom colour input. Persistence + the actual recolour live in theme.js
  // (window.LabTheme); this is just the UI.
  function accentPicker() {
    if (!window.LabTheme) return null;
    const palettes = LabTheme.PALETTES;
    const wrap = h("div", { class: "accent-wrap" });
    const btn = h("button", { class: "accent-btn", type: "button", "aria-haspopup": "true",
      "aria-expanded": "false", title: "Accent colour", "aria-label": "Accent colour" }, icon("palette"));
    const pop = h("div", { class: "accent-pop", role: "menu" });
    pop.hidden = true;
    const grid = h("div", { class: "swatch-grid" });

    const colorInput = h("input", { type: "color", class: "accent-color", "aria-label": "Custom accent colour" });
    const custom = h("label", { class: "accent-custom" }, h("span", { text: "Custom" }), colorInput);

    const markActive = () => {
      const cur = LabTheme.accentPref(), theme = LabTheme.currentTheme();
      for (const s of grid.children) {
        s.setAttribute("aria-pressed", String(s.dataset.key === cur));
        s.style.background = palettes[s.dataset.key][theme][0];
      }
      custom.classList.toggle("active", typeof cur === "string" && cur.indexOf("custom:") === 0);
    };

    for (const key of Object.keys(palettes)) {
      const sw = h("button", { class: "swatch", type: "button", "data-key": key,
        title: palettes[key].name, "aria-label": palettes[key].name });
      sw.addEventListener("click", () => { LabTheme.setAccent(key); markActive(); close(); });
      grid.appendChild(sw);
    }

    const pref = LabTheme.accentPref();
    colorInput.value = pref.indexOf("custom:") === 0 ? pref.slice(7)
      : palettes[pref][LabTheme.currentTheme()][0];
    colorInput.addEventListener("input", () => { LabTheme.setAccent("custom:" + colorInput.value); markActive(); });

    pop.append(grid, custom);
    wrap.append(btn, pop);

    let open = false;
    const onDocDown = (e) => { if (!wrap.contains(e.target)) close(); };
    const onKey = (e) => { if (e.key === "Escape") { close(); btn.focus(); } };
    function openPop() {
      open = true; pop.hidden = false; btn.setAttribute("aria-expanded", "true"); markActive();
      document.addEventListener("pointerdown", onDocDown); document.addEventListener("keydown", onKey);
    }
    function close() {
      if (!open) return;
      open = false; pop.hidden = true; btn.setAttribute("aria-expanded", "false");
      document.removeEventListener("pointerdown", onDocDown); document.removeEventListener("keydown", onKey);
    }
    btn.addEventListener("click", () => (open ? close() : openPop()));
    return wrap;
  }
  applyTheme(themePref());

  class ApiError extends Error {
    constructor(status, data) { super((data && data.error) || `Request failed (${status})`); this.status = status; this.data = data || {}; }
  }

  // Connection monitor: a persistent banner while the node is unreachable, so an
  // outage (NIC hang, reboot, service restart) reads as one clear "retrying" state
  // instead of a scatter of one-off "Can't reach" toasts - and clears itself on
  // recovery. Detection is entirely client-side: any transport failure from api()
  // means the node is unreachable; any response (even an error status) means it's
  // back. Debounced so a single blip doesn't flash the banner.
  let _connDown = false, _connFails = 0, _connEl = null, _connHide = null;
  function _connBanner() {
    if (!_connEl) {
      _connEl = h("div", { class: "conn-banner", role: "status", "aria-live": "polite", hidden: true });
      document.body.appendChild(_connEl);
    }
    return _connEl;
  }
  function setConnDown() {
    _connFails++;
    if (_connDown || _connFails < 2) return;   // ignore the first failure (debounce)
    _connDown = true;
    const el = _connBanner();
    clearTimeout(_connHide);
    el.hidden = false; el.className = "conn-banner down";
    el.replaceChildren(h("span", { class: "conn-spin" }), h("span", { text: "Can't reach the node — retrying…" }));
  }
  function setConnUp() {
    _connFails = 0;
    if (!_connDown) return;
    _connDown = false;
    const el = _connBanner();
    el.className = "conn-banner up";
    el.replaceChildren(icon("check"), h("span", { text: "Reconnected" }));
    clearTimeout(_connHide);
    _connHide = setTimeout(() => { el.hidden = true; }, 2600);
  }

  async function api(method, path, body) {
    const opts = { method, credentials: "same-origin", headers: { "X-Lab-Request": "1" } };
    if (body !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
    let res;
    try { res = await fetch(path, opts); }
    catch { setConnDown(); throw new ApiError(0, { error: "Can't reach the lab builder. Is the node on?" }); }
    setConnUp();   // a response (any status) means the node is reachable
    let data = null;
    try { data = await res.json(); } catch { data = null; }
    if (res.status === 401 && path !== "/api/login" && path !== "/api/session") { signedOut(); }
    if (!res.ok) throw new ApiError(res.status, data);
    return data;
  }

  // Download a file by fetching its bytes and saving them from memory, instead of
  // an <a download> navigation. With a self-signed HTTPS cert (our default), the
  // browser lets fetch/XHR through once you've accepted the cert, but blocks
  // <a download> navigations with "Failed - Network error" - so we pull the bytes
  // over fetch (which works) and hand the browser a local blob to save.
  async function download(path, filename) {
    let res;
    try { res = await fetch(path, { credentials: "same-origin", headers: { "X-Lab-Request": "1" } }); }
    catch { throw new Error("Can't reach the lab builder. Is the node on?"); }
    if (!res.ok) {
      let msg = `Download failed (${res.status}).`;
      try { const j = await res.json(); if (j && j.error) msg = j.error; } catch { /* response wasn't JSON */ }
      throw new Error(msg);
    }
    const url = URL.createObjectURL(await res.blob());
    const a = h("a", { href: url, download: filename });
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  }

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Animate a number from 0 to `to` (ease-out). Jumps straight to the value when
  // the viewer prefers reduced motion. Keeps tabular figures from jittering width.
  function countUp(el, to, suffix, decimals) {
    to = Number(to) || 0; suffix = suffix || ""; const dp = decimals || 0;
    const fmt = (n) => (dp ? n.toFixed(dp) : Math.round(n).toLocaleString()) + suffix;
    if (reducedMotion() || !to) { el.textContent = fmt(to); return; }
    const dur = 850, t0 = performance.now();
    const tick = (t) => {
      const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 3);
      el.textContent = fmt(to * e);
      if (k < 1) requestAnimationFrame(tick); else el.textContent = fmt(to);
    };
    requestAnimationFrame(tick);
  }

  // Poll a background job (long actions like snapshots/testing/delete run in the
  // background so the request returns at once). Resolves with the finished job, or
  // null if it was abandoned (navigated away) or ran past the cap.
  async function waitForJob(jobId, alive) {
    for (let i = 0; i < 900; i++) {   // ~30 min at 2s
      await sleep(2000);
      if (alive && !alive()) return null;
      let j;
      try { j = await api("GET", `/api/jobs/${encodeURIComponent(jobId)}`); } catch { continue; }
      if (j.status !== "running") return j;
    }
    return null;
  }

  // A short haptic tick on phones that support it (no-op elsewhere). Kept subtle:
  // a single tick for ordinary feedback, a short pattern for a success.
  function haptic(pattern) { try { if (navigator.vibrate) navigator.vibrate(pattern); } catch { /* unsupported */ } }

  // Chrome/Android fires this before offering "Install app"; stash it so our own
  // button can trigger the native prompt. iOS/Safari never fires it (we show steps).
  let deferredInstall = null;
  window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); deferredInstall = e; });
  const isStandalone = () => (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) || window.navigator.standalone === true;

  // Build a QR code for `text` as an inline SVG (white quiet-zone + dark modules, so
  // it scans in either theme). Returns null if qr.js didn't load or the text won't fit.
  function qrSvg(text, px) {
    const m = window.qrMatrix && window.qrMatrix(text);
    if (!m) return null;
    const border = 3, size = m.size + border * 2;
    let d = "";
    for (let y = 0; y < m.size; y++) for (let x = 0; x < m.size; x++) if (m.rows[y][x]) d += `M${x + border} ${y + border}h1v1h-1z`;
    const svg = document.createElementNS(SVGNS, "svg");
    svg.setAttribute("viewBox", `0 0 ${size} ${size}`);
    svg.setAttribute("width", px || 180); svg.setAttribute("height", px || 180);
    svg.setAttribute("class", "qr"); svg.setAttribute("role", "img"); svg.setAttribute("aria-label", `QR code for ${text}`);
    const bg = document.createElementNS(SVGNS, "rect");
    bg.setAttribute("width", size); bg.setAttribute("height", size); bg.setAttribute("rx", "1"); bg.setAttribute("fill", "#ffffff");
    const path = document.createElementNS(SVGNS, "path");
    path.setAttribute("d", d); path.setAttribute("fill", "#0b1220");
    svg.append(bg, path);
    return svg;
  }

  function toast(message, kind) {
    const t = h("div", { class: "toast" + (kind === "bad" ? " bad" : ""), text: message });
    toasts.append(t);
    while (toasts.children.length > 3) toasts.firstElementChild.remove();
    setTimeout(() => t.remove(), kind === "bad" ? 9000 : 5000);
    haptic(kind === "bad" ? [16, 40, 16] : 10);
  }

  async function copy(text) {
    try { await navigator.clipboard.writeText(text); toast("Copied."); }
    catch { toast("Couldn't copy. Select the text and copy it by hand.", "bad"); }
  }

  // Run an async action from a button, showing a spinner and the result.
  async function act(button, work, busyText) {
    const label = button.textContent;
    button.disabled = true;
    button.replaceChildren(h("span", { class: "spinner", "aria-hidden": "true" }), busyText || label);
    try { return await work(); }
    catch (e) { toast(e.message, "bad"); return undefined; }
    finally { button.disabled = false; button.replaceChildren(label); }
  }

  // A button that needs a second click within a few seconds.
  function confirmButton(label, confirmLabel, cls, onConfirm) {
    let armed = null;
    const b = h("button", { class: "btn " + (cls || ""), type: "button", text: label });
    b.addEventListener("click", () => {
      if (!armed) {
        b.textContent = confirmLabel;
        armed = setTimeout(() => { armed = null; b.textContent = label; }, 4000);
        return;
      }
      clearTimeout(armed); armed = null; b.textContent = label;
      onConfirm(b);
    });
    return b;
  }

  // A button that downloads a file via fetch+blob (see download()), showing a
  // spinner and surfacing any error as a toast rather than failing silently.
  function downloadButton(label, cls, path, filename) {
    const b = h("button", { class: "btn " + (cls || ""), type: "button", text: label });
    b.addEventListener("click", () => act(b, () => download(path, filename), "Downloading…"));
    return b;
  }

  // ---------------------------------------------------------------- state
  const state = {
    user: null, node: "", version: "", admin: false, firstRun: false,
    catalog: null,
    build: { blueprint: null, options: {}, addons: [], dfir_template: null, ram_profile: "standard", mission_difficulty: null,
             range_id: "", name: "", idTouched: false, nameTouched: false },
    plan: null, planError: null, planSeq: 0, prevVms: new Set(),
    updateReady: false, updateLatest: null,
    timers: [],
  };
  const CABLES = ["var(--cable-1)", "var(--cable-2)", "var(--cable-3)", "var(--cable-4)", "var(--cable-5)"];

  function every(ms, fn) { const id = setInterval(fn, ms); state.timers.push(id); return id; }
  function clearTimers() { state.timers.forEach(clearInterval); state.timers = []; state.templatePoll = null; }

  // ---------------------------------------------------------------- shell
  const healthDot = h("a", { class: "topbar-health", href: "#/updates", title: "Node health", "aria-label": "Node health", hidden: true });
  const cpuMeter = h("div", { class: "host-mem", title: "CPU usage on the node" });
  const memMeter = h("div", { class: "host-mem", title: "Memory in use on the node" });
  const diskMeter = h("div", { class: "host-mem", title: "VM storage in use on the node" });
  const vmStat = h("div", { class: "host-stat", title: "Running VMs on the node" });
  const upStat = h("div", { class: "host-stat", title: "Node uptime" });

  function fillMeter(el, glyph, label, usedPct) {
    const pct = Math.min(100, Math.max(0, usedPct));
    el.replaceChildren(
      icon(glyph),
      h("span", { class: "hm-label", text: label }),
      h("div", { class: "meter" + (pct >= 85 ? " hot" : pct >= 70 ? " warm" : ""), vars: { "--used": `${pct}%` } }, h("span")),
    );
  }

  function fillStat(el, glyph, value) {
    if (value === null || value === undefined || value === "") { el.replaceChildren(); return; }
    el.replaceChildren(icon(glyph), h("span", { class: "hm-label", text: String(value) }));
  }

  function fmtUptime(secs) {
    if (!secs || secs < 0) return "";
    const d = Math.floor(secs / 86400), hrs = Math.floor((secs % 86400) / 3600), mins = Math.floor((secs % 3600) / 60);
    if (d) return `up ${d}d ${hrs}h`;
    if (hrs) return `up ${hrs}h ${mins}m`;
    return `up ${mins}m`;
  }

  async function refreshStatus() {
    try {
      const o = await api("GET", "/api/overview");
      const c = o.cpu || {};
      if (c.cores) {
        const load = (c.load1 != null && c.load1 !== undefined) ? ` · load ${c.load1.toFixed(2)}` : "";
        fillMeter(cpuMeter, "cpu", `${Math.round(c.usage || 0)}% CPU · ${c.cores}c${load}`, c.usage || 0);
      } else { cpuMeter.replaceChildren(); }
      const m = o.memory || {};
      if (m.total) {
        const used = Math.max(0, m.total - (m.available || 0));
        fillMeter(memMeter, "ram", `${Math.round(m.available)} of ${Math.round(m.total)} GB RAM free`, (used / m.total) * 100);
      } else { memMeter.replaceChildren(); }
      const s = o.storage || {};
      if (s.total) {
        const usedS = Math.max(0, s.total - (s.available || 0));
        fillMeter(diskMeter, "disk", `${Math.round(s.available)} of ${Math.round(s.total)} GB disk free`, (usedS / s.total) * 100);
      } else { diskMeter.replaceChildren(); }
      fillStat(vmStat, "server", (o.running_vms != null) ? `${o.running_vms} VM${o.running_vms === 1 ? "" : "s"} running` : "");
      fillStat(upStat, "clock", fmtUptime(o.uptime));
      const up = o.update || {};
      state.updateReady = !!up.available; state.updateLatest = up.latest || null;
      const nav = document.getElementById("nav-updates");
      if (nav) {
        let b = nav.querySelector(".update-badge");
        if (state.updateReady && !b) {
          nav.append(h("span", { class: "update-badge", title: "Update available" + (up.latest ? ` (v${up.latest})` : "") }, "Update"));
        } else if (!state.updateReady && b) { b.remove(); }
      }
      const more = document.getElementById("botnav-more");   // mirror it on the phone "More" tab
      if (more) {
        let dot = more.querySelector(".botnav-dot");
        if (state.updateReady && !dot) { more.append(h("span", { class: "botnav-dot", "aria-label": "Update available" })); }
        else if (!state.updateReady && dot) { dot.remove(); }
      }
    } catch { /* the meters are a nicety */ }
    try {
      const hp = await api("GET", "/api/health");
      const bad = hp.status === "warn" || hp.status === "critical";
      healthDot.hidden = !bad;
      healthDot.className = "topbar-health " + (hp.status === "critical" ? "bad" : hp.status === "warn" ? "warn" : "ok");
      healthDot.title = bad ? `Node health: ${hp.status} — click for details` : "Node health: OK";
    } catch { /* health is best-effort */ }
  }

  // The Updates link, badged "Update" when a newer version is out (set from the
  // 30s overview poll, so you see it without opening the page).
  function updatesLink(link) {
    const a = link("#/updates", "Updates", "updates", "download");
    a.id = "nav-updates";
    if (state.updateReady) {
      a.append(h("span", { class: "update-badge", title: "Update available" + (state.updateLatest ? ` (v${state.updateLatest})` : "") }, "Update"));
    }
    return a;
  }

  let lastSection = null;   // which tab is mounted, so the view transition plays
                            // on a real tab switch but not on in-tab navigation
  function shell(active, content) {
    const link = (hash, label, key, glyph) => h("a", { href: hash, "aria-current": active === key ? "page" : false },
      icon(glyph), h("span", { text: label }));
    const header = h("header", { class: "topbar" },
      h("div", { class: "brand" }, brandMark(),
        h("span", { class: "brand-name", text: "BASTION" }),
        state.node ? h("span", { class: "brand-node", text: state.node }) : null),
      h("nav", { class: "nav", "aria-label": "Sections" },
        link("#/build", "Build a lab", "build", "build"), link("#/labs", "My labs", "labs", "grid"),
        link("#/missions", "Missions", "missions", "flag"),
        link("#/templates", "Templates", "templates", "stack"), link("#/connect", "Connect", "connect", "connect"),
        state.admin ? link("#/red", "Red", "red", "spark") : null,
        state.admin ? link("#/people", "People", "people", "people") : null,
        updatesLink(link),
        link("#/about", "About", "about", "info")),
      h("div", { class: "host-meters" }, cpuMeter, memMeter, diskMeter, vmStat, upStat, healthDot),
      accentPicker(),
      themeToggle(),
      h("div", { class: "who" }, h("span", { class: "who-name", text: state.user }),
        h("button", { class: "btn btn-quiet", type: "button", text: "Sign out", onclick: signOut })),
    );
    const main = h("main", { id: "main" }, content);
    if (active !== lastSection) { main.classList.add("view-enter"); lastSection = active; }
    app.replaceChildren(header, main, bottomNav(active));
  }

  // On phones the top nav strip is replaced by a fixed bottom tab bar: the primary
  // destinations within thumb reach, with the rest (and admin pages) behind "More".
  // Hidden on desktop via CSS, so it costs nothing there.
  const MORE_KEYS = ["templates", "red", "people", "updates", "about"];
  function bottomNav(active) {
    const tab = (hash, label, key, glyph) => h("a",
      { href: hash, class: "botnav-tab", "aria-current": active === key ? "page" : false },
      icon(glyph), h("span", { class: "botnav-label", text: label }));
    const more = h("button",
      { id: "botnav-more", class: "botnav-tab", type: "button", "aria-haspopup": "dialog",
        "aria-current": MORE_KEYS.includes(active) ? "page" : false },
      icon("more"), h("span", { class: "botnav-label", text: "More" }));
    if (state.updateReady) more.append(h("span", { class: "botnav-dot", "aria-label": "Update available" }));
    more.addEventListener("click", () => moreSheet(active));
    return h("nav", { class: "botnav", "aria-label": "Sections" },
      tab("#/labs", "Labs", "labs", "grid"),
      tab("#/missions", "Missions", "missions", "flag"),
      tab("#/build", "Build", "build", "build"),
      tab("#/connect", "Connect", "connect", "connect"),
      more);
  }

  // The "More" bottom sheet: secondary + admin destinations, plus sign out.
  function moreSheet(active) {
    const row = (hash, label, key, glyph, badge) => {
      const a = h("a", { href: hash, class: "sheet-row" + (active === key ? " is-current" : "") },
        icon(glyph), h("span", { class: "sheet-row-label", text: label }), badge || null);
      a.addEventListener("click", () => sheet.close());
      return a;
    };
    const rows = [
      row("#/templates", "Templates", "templates", "stack"),
      state.admin ? row("#/red", "Red", "red", "spark") : null,
      state.admin ? row("#/people", "People", "people", "people") : null,
      row("#/updates", "Updates", "updates", "download",
        state.updateReady ? h("span", { class: "update-badge" }, "Update") : null),
      row("#/about", "About", "about", "info"),
    ].filter(Boolean);
    const out = h("button", { class: "sheet-row sheet-signout", type: "button" },
      icon("power"), h("span", { class: "sheet-row-label", text: "Sign out" }));
    out.addEventListener("click", () => { sheet.close(); signOut(); });
    const sheet = modal(h("div", { class: "more-sheet" },
      h("div", { class: "sheet-grip", "aria-hidden": "true" }),
      h("h2", { class: "sheet-title", text: "More" }),
      h("div", { class: "sheet-rows" }, ...rows, out)));
  }

  // ---------------------------------------------------------------- sign in
  function signedOut() {
    if (state.user === null) return;
    state.user = null;
    clearTimers();
    viewSignin("Your session ended. Sign in again.");
  }

  async function signOut() {
    try { await api("POST", "/api/logout", {}); } catch { /* ignore */ }
    state.user = null;
    clearTimers();
    viewSignin();
  }

  function viewSignin(message) {
    const user = h("input", { type: "text", id: "u", name: "username", autocomplete: "username", required: true, autocapitalize: "none", spellcheck: "false" });
    const pass = h("input", { type: "password", id: "p", name: "password", autocomplete: "current-password", required: true });
    const remember = h("input", { type: "checkbox", id: "remember", checked: true });
    const err = h("p", { class: "error", role: "alert", text: message || "" });
    const submit = h("button", { class: "btn btn-build btn-wide", type: "submit", text: "Sign in" });
    const form = h("form", { class: "auth-card reveal", "aria-labelledby": "signin-title" },
      h("h2", { id: "signin-title", text: "Sign in" }),
      h("p", { class: "muted", text: "Use your Proxmox account — root, or your Ludus admin user." }),
      h("div", { class: "field" }, h("label", { for: "u", text: "Username" }), user),
      h("div", { class: "field" }, h("label", { for: "p", text: "Password" }), pass),
      h("label", { class: "auth-remember", for: "remember" }, remember,
        h("span", { text: "Keep me signed in on this device" })),
      err, submit,
      h("p", { class: "auth-foot", text: "Runs entirely on your own node." }));
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      err.textContent = "";
      await act(submit, async () => {
        try {
          const r = await api("POST", "/api/login", { username: user.value.trim(), password: pass.value, remember: remember.checked });
          state.user = r.user;
          pass.value = "";
          await start();
        } catch (e) { err.textContent = e.message; pass.select(); }
      }, "Signing in");
    });
    const point = (glyph, text) => h("div", { class: "auth-point" }, icon(glyph), h("span", { text }));
    app.replaceChildren(h("div", { class: "auth" },
      h("div", { class: "auth-top" }, themeToggle()),
      h("section", { class: "auth-hero" },
        netArt(),
        h("div", { class: "auth-badge" }, brandMark(), h("span", { class: "brand-name", text: "BASTION" })),
        h("h1", { text: "Spin up labs and home services on your own server." }),
        h("p", { class: "lead", text: "A console for your Proxmox box: build cyber-range labs, or stand up a Minecraft server, media library or file share — in a few clicks, all in one place." }),
        h("div", { class: "auth-points" },
          point("build", "Cyber-range labs — Active Directory, GOAD, Linux networks"),
          point("cube", "Home services — Minecraft, Jellyfin and Samba"),
          point("eye", "One console with full visibility of your node"))),
      h("div", { class: "auth-form-wrap" }, form)));
    user.focus();
  }

  // ---------------------------------------------------------------- routing
  function route() {
    if (!state.user) return;
    clearTimers();
    let hash = location.hash;
    if (!hash && state.firstRun) hash = "#/welcome";
    if (!hash) hash = "#/build";
    const [, section, id] = hash.split("/");
    if (section === "welcome") { viewSetup(); return; }
    if (section === "people") { viewAccounts(); return; }
    if (section === "labs") viewLabs(id ? decodeURIComponent(id) : null);
    else if (section === "missions") viewMissions(id ? decodeURIComponent(id) : null);
    else if (section === "templates") viewTemplates();
    else if (section === "red") viewRed();
    else if (section === "connect") viewConnect();
    else if (section === "updates") viewUpdates();
    else if (section === "about") viewAbout();
    else viewBuild();
    refreshStatus();
    every(30000, refreshStatus);
  }

  async function start() {
    try {
      const s = await api("GET", "/api/session");
      state.user = s.user; state.node = s.node; state.version = s.version;
      state.admin = !!s.admin; state.firstRun = !!s.first_run;
    } catch { state.user = null; viewSignin(); return; }
    route();
  }
  window.addEventListener("hashchange", route);

  // Pull down from the very top of a list to refresh it (phones). Re-runs the current
  // view, which reloads its data. Scoped to the data lists so it never wipes a half-filled
  // form, and bows out for open sheets, the network map, and normal mid-page scrolling.
  const PTR_SECTIONS = ["labs", "missions", "templates"];
  function enablePullToRefresh() {
    if (!("ontouchstart" in window)) return;
    const ind = h("div", { class: "ptr", "aria-hidden": "true" }, icon("refresh", "ptr-ico"));
    document.body.appendChild(ind);
    let startY = 0, active = false, dist = 0, running = false;
    const THRESH = 88, place = (y) => { ind.style.transform = `translateX(-50%) translateY(${y}px)`; };
    const resolve = () => { ind.classList.remove("ptr-armed", "ptr-run"); ind.style.opacity = ""; place(0); };
    const section = () => (location.hash || "").split("/")[1] || "build";
    document.addEventListener("touchstart", (e) => {
      active = false;
      if (running || window.scrollY > 4 || e.touches.length !== 1) return;
      if (!PTR_SECTIONS.includes(section())) return;
      if (document.querySelector(".modal-backdrop") || e.target.closest(".netmap, .log")) return;
      startY = e.touches[0].clientY; active = true; dist = 0;
    }, { passive: true });
    document.addEventListener("touchmove", (e) => {
      if (!active) return;
      dist = e.touches[0].clientY - startY;
      if (dist <= 0 || window.scrollY > 4) { active = false; resolve(); return; }
      e.preventDefault();                                   // take over the gesture
      const pull = Math.min(130, dist * 0.55);
      ind.style.opacity = Math.min(1, pull / THRESH); place(pull);
      ind.classList.toggle("ptr-armed", pull >= THRESH);
    }, { passive: false });
    const end = () => {
      if (!active) return;
      active = false;
      if (Math.min(130, dist * 0.55) >= THRESH) {
        running = true; haptic(14);
        ind.classList.remove("ptr-armed"); ind.classList.add("ptr-run"); place(54);
        route();                                            // re-render + reload the current view
        setTimeout(() => { running = false; resolve(); }, 700);
      } else { resolve(); }
    };
    document.addEventListener("touchend", end);
    document.addEventListener("touchcancel", () => { active = false; resolve(); });
  }

  // Keyboard shortcuts: press "g" then a letter to jump between sections, "?" for
  // help. Ignored while typing, when a modal is open, or before sign-in.
  const SHORTCUTS = { b: ["#/build", "Build a lab"], l: ["#/labs", "My labs"], m: ["#/missions", "Missions"], t: ["#/templates", "Templates"],
    c: ["#/connect", "Connect"], u: ["#/updates", "Updates"], a: ["#/about", "About"] };
  let _gPending = false, _gTimer = null;
  function showShortcutsHelp() {
    let m;
    const row = (keys, what) => h("div", { class: "sc-row" },
      h("span", { class: "sc-keys" }, ...keys.map((k) => h("kbd", { text: k }))),
      h("span", { class: "sc-what", text: what }));
    m = modal(h("div", { class: "build-confirm sc-help" }, h("h3", {}, icon("info"), " Keyboard shortcuts"),
      h("div", { class: "sc-list" },
        ...Object.entries(SHORTCUTS).map(([k, v]) => row(["g", k], v[1])),
        row(["?"], "This help"), row(["Esc"], "Close a dialog")),
      h("div", { class: "cxn-actions" }, h("button", { class: "btn btn-build", type: "button", text: "Got it", onclick: () => m.close() }))));
  }
  document.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const t = e.target;
    if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable)) return;
    if (state.user === null || document.querySelector(".modal-backdrop")) return;
    if (e.key === "?") { e.preventDefault(); showShortcutsHelp(); return; }
    if (_gPending) {
      _gPending = false; clearTimeout(_gTimer);
      const dest = SHORTCUTS[e.key.toLowerCase()];
      if (dest) { e.preventDefault(); location.hash = dest[0]; }
      return;
    }
    if (e.key === "g") { _gPending = true; clearTimeout(_gTimer); _gTimer = setTimeout(() => { _gPending = false; }, 1200); }
  });

  // ---------------------------------------------------------------- build
  async function viewBuild() {
    const B = state.build;
    state.confirmWhenReady = false;
    const form = h("div", { class: "steps" });
    const plan = h("aside", { class: "plan", "aria-labelledby": "plan-title" });
    shell("build", h("div", { class: "build" }, form, plan));
    form.append(h("section", { class: "step" }, h("div", { class: "skeleton sk-card" }), skeletonStack(4)));
    plan.append(loadingBar("Loading the catalogue…", true));

    try { [state.catalog] = await Promise.all([api("GET", "/api/catalog"), loadPresets()]); }
    catch (e) { form.replaceChildren(h("div", { class: "notice bad", text: e.message })); plan.replaceChildren(); return; }
    const labs = state.catalog.labs;
    if (!labs.length) {
      form.replaceChildren(h("div", { class: "notice warn", text: "No labs found. Run setup.sh on the node to install the catalogue." }));
      plan.replaceChildren();
      return;
    }
    if (!B.mission_difficulty) B.mission_difficulty = state.catalog.default_difficulty || "medium";
    if (!B.blueprint || !labs.some((l) => l.blueprint === B.blueprint)) selectLab(labs[0], false);
    renderForm(form, plan);
    renderPlan(plan);
    requestPlan(plan);
  }

  function currentLab() { return state.catalog.labs.find((l) => l.blueprint === state.build.blueprint); }

  function selectLab(lab, reset = true) {
    const B = state.build;
    B.blueprint = lab.blueprint;
    B.options = {};
    for (const f of lab.fields || []) B.options[f.key] = f.default;
    if (reset) { B.idTouched = false; B.nameTouched = false; }
    state.prevVms = new Set();
    state.plan = null;   // drop the previous lab's plan so add-on availability isn't stale
  }

  function renderForm(form, plan) {
    const B = state.build;
    const lab = currentLab();
    const update = () => requestPlan(plan);

    // Step 1: which lab or service
    const optionBtn = (l) => h("button", {
      type: "button", class: "lab-option", role: "radio", "aria-checked": String(l.blueprint === B.blueprint),
      disabled: !!l.error,
      onclick: () => { if (l.blueprint !== B.blueprint) { selectLab(l); renderForm(form, plan); update(); } },
    }, h("span", { class: "title" }, labIcon(l), h("span", { text: l.title })), h("span", { class: "blurb", text: l.blurb }),
    h("span", { class: "meta", text: l.error ? `Unavailable: ${l.error}` : l.builder ? "Size depends on what you pick" : `${plural(l.base_vms, "VM")} by default, about ${gb(l.base_ram)}` }));
    const labList = state.catalog.labs.filter((l) => l.kind !== "service");
    const svcList = state.catalog.labs.filter((l) => l.kind === "service");
    const picker = h("div", { class: "labs-pick", role: "radiogroup", "aria-label": "What to build" },
      ...(svcList.length ? [h("div", { class: "pick-group", text: "Labs" })] : []),
      ...labList.map(optionBtn),
      ...(svcList.length ? [h("div", { class: "pick-group", text: "Services" }), ...svcList.map(optionBtn)] : []));

    // Step 2: lab settings
    const settings = h("div", { class: "settings-body" });
    const drawSettings = () => {
      settings.replaceChildren();
      if (lab.note) settings.append(h("p", { class: "notice ok", text: lab.note }));
      const fields = (lab.fields || []).filter((f) => !(f.show_if && !B.options[f.show_if]));
      if (!fields.length) { settings.append(h("p", { class: "muted", text: "This lab has no settings to change. Add tooling below if you like." })); return; }
      const control = (f) => fieldControl(f, B.options, () => { if (f.type === "bool" || f.rerender) drawSettings(); update(); });
      // Render consecutive fields that share a `group` under one quiet subhead;
      // fields with no group fall into a single headless grid.
      let i = 0;
      while (i < fields.length) {
        const g = fields[i].group || "";
        const chunk = [];
        while (i < fields.length && (fields[i].group || "") === g) { chunk.push(fields[i]); i += 1; }
        const grid = h("div", { class: "fields" }, chunk.map(control));
        settings.append(g
          ? h("section", { class: "field-group" }, h("h3", { class: "field-group-head", text: g }), grid)
          : h("section", { class: "field-group" }, grid));
      }
    };
    drawSettings();

    // Step 3: add-ons
    const addons = h("div", { class: "addons" });
    const drawAddons = () => {
      addons.replaceChildren();
      // Prefer the plan's applicability (computed from your current choices) over
      // the blueprint's static one, so e.g. the Custom lab offers AD/Windows
      // add-ons once you've added a DC or an endpoint.
      const na = (state.plan && state.plan.addon_na) || (currentLab() || {}).addon_na || {};
      for (const a of state.catalog.addons) {
        const reason = na[a.key];
        if (reason && B.addons.includes(a.key)) B.addons = B.addons.filter((k) => k !== a.key);
        const id = `addon-${a.key}`;
        const box = h("input", { type: "checkbox", id, checked: B.addons.includes(a.key), disabled: !!reason,
          onchange: (ev) => {
            B.addons = ev.target.checked ? [...B.addons, a.key] : B.addons.filter((k) => k !== a.key);
            if (a.key === "dfir") drawAddons();
            update();
          } });
        const row = h("div", { class: reason ? "addon is-na" : "addon" },
          h("label", { class: "check", for: id }, box,
            h("span", {}, h("span", { class: "field-label" },
              addonLogo(a.key, "addon-ico"), h("span", { text: a.title }))),
            h("span", { class: "ram", text: a.ram ? `+${a.ram} GB` : "no extra VM" }),
            h("span", { class: "help", text: reason ? `Not available for this lab: ${reason}` : a.detail })));
        if (!reason && a.key === "dfir" && B.addons.includes("dfir")) {
          if (!B.dfir_template) B.dfir_template = state.catalog.dfir_field.default;
          const f = Object.assign({}, state.catalog.dfir_field, { default: B.dfir_template });
          const holder = { dfir_template: B.dfir_template };
          row.append(h("div", { class: "sub" }, fieldControl(f, holder, () => { B.dfir_template = holder.dfir_template; update(); })));
        }
        addons.append(row);
      }
    };
    state.redrawAddons = drawAddons;
    drawAddons();

    // Step 4: size and name
    const profiles = h("div", { class: "profiles", id: "profiles" });
    const idInput = h("input", { type: "text", id: "range-id", value: B.range_id, maxlength: "20", spellcheck: "false",
      autocomplete: "off", "aria-describedby": "range-id-help range-id-error" });
    const idError = h("p", { class: "error", id: "range-id-error", "aria-live": "polite" });
    idInput.addEventListener("input", () => { B.range_id = idInput.value.trim(); B.idTouched = true; checkId(); renderPlanFooter(plan); });
    const nameInput = h("input", { type: "text", id: "range-name", value: B.name, maxlength: "80" });
    nameInput.addEventListener("input", () => { B.name = nameInput.value; B.nameTouched = true; });

    // Mission difficulty: only shown once the plan confirms this lab has a domain.
    // Not a numbered step, so a domainless lab (e.g. SOC) just doesn't show it, with
    // no gap in the numbering.
    const diffBox = h("section", { class: "step mission-step" });
    diffBox.hidden = true;
    const drawDifficulty = () => {
      const opts = (state.catalog.difficulties || []);
      const blurb = h("p", { class: "muted mission-blurb" });
      const setBlurb = () => { const d = opts.find((o) => o.key === B.mission_difficulty); blurb.textContent = d ? d.blurb : ""; };
      const seg = h("div", { class: "segmented", role: "radiogroup", "aria-label": "Mission difficulty" },
        opts.map((o) => h("label", {}, h("input", { type: "radio", name: "difficulty", value: o.key, checked: o.key === B.mission_difficulty,
          onchange: () => { B.mission_difficulty = o.key; setBlurb(); requestPlan(plan); } }), o.label)));
      diffBox.replaceChildren(h("div", { class: "step-head" }, icon("flag"), h("h2", { text: "Mission difficulty" })),
        h("p", { class: "muted", text: "How hard the hunt is in this lab: which weaknesses get planted, how many hints you get, and what the missions are worth. Every lab is randomised, so the answers differ each time." }),
        seg, blurb);
      setBlurb();
    };
    drawDifficulty();
    state.updateDifficulty = () => { diffBox.hidden = !(state.plan && state.plan.has_missions); };

    const isSingle = !!(lab && lab.single);   // sandbox + services: one VM, no tooling section
    if (isSingle) B.addons = [];
    const steps = [step(1, "Choose what to build", picker), step(2, "Settings", settings)];
    let n = 3;
    if (!isSingle) {
      steps.push(step(n++, "Security tooling", h("p", { class: "muted", text: "Optional. Tool servers get their own VLAN; agents go on every Windows and Linux VM except Kali." }), addons));
    }
    if (!isSingle) steps.push(diffBox);
    steps.push(step(n, isSingle ? "Name it" : "Size and name", isSingle ? null : profiles,
      h("div", { class: "fields" },
        h("div", { class: "field" }, h("label", { for: "range-id", text: "Lab ID" }), idInput,
          h("p", { class: "help", id: "range-id-help", text: "Short; used in VM names. Letters, digits and hyphens." }), idError),
        h("div", { class: "field" }, h("label", { for: "range-name", text: "Display name" }), nameInput))));
    const presets = h("div", {});
    form.replaceChildren(presets, ...steps);
    drawPresets(presets, form, plan);
    renderProfiles();
    if (state.updateDifficulty) state.updateDifficulty();
  }

  // Saved setups, above the steps. One click fills the form in and opens the usual
  // summary; the section isn't there at all until something has been saved.
  function drawPresets(box, form, plan) {
    const saved = state.presets || [];
    box.hidden = !saved.length;
    if (!saved.length) { box.replaceChildren(); return; }
    const card = (p) => {
      const lab = state.catalog.labs.find((l) => l.blueprint === p.blueprint);
      const what = lab ? [lab.title, p.addons.length ? plural(p.addons.length, "add-on") : null, p.ram_profile === "lean" ? "lean" : null].filter(Boolean).join(", ")
        : "This lab isn't in the catalogue any more";
      return h("div", { class: "preset" },
        h("button", { type: "button", class: "preset-main", disabled: !lab, onclick: () => usePreset(p, form, plan) },
          h("span", { class: "preset-name" }, icon("bookmark"), h("span", { text: p.name })),
          h("span", { class: "muted small", text: what })),
        confirmButton("Delete", "Sure?", "btn-quiet btn-sm", async () => {
          try { await api("DELETE", `/api/presets/${p.id}`); state.presets = saved.filter((x) => x.id !== p.id); }
          catch (e) { toast(e.message, "bad"); await loadPresets(); }
          drawPresets(box, form, plan);
        }));
    };
    box.replaceChildren(h("section", { class: "step presets", "aria-labelledby": "presets-title" },
      h("h2", { id: "presets-title", text: "Your presets" }), h("div", { class: "preset-list" }, saved.map(card))));
  }

  async function loadPresets() {
    try { state.presets = (await api("GET", "/api/presets")).presets; } catch { state.presets = state.presets || []; }
  }

  function usePreset(p, form, plan) {
    const B = state.build;
    selectLab(state.catalog.labs.find((l) => l.blueprint === p.blueprint));
    Object.assign(B.options, p.options);
    B.addons = [...p.addons];
    B.dfir_template = p.dfir_template || null;
    B.ram_profile = p.ram_profile;
    if (p.mission_difficulty) B.mission_difficulty = p.mission_difficulty;
    B.name = p.name; B.nameTouched = true;
    // Passwords aren't kept in a preset, so those have to be typed before building.
    state.confirmWhenReady = !p.ask.length;
    if (p.ask.length) toast(`${p.name} is filled in. Presets don't keep passwords, so set this again: ${p.ask.join(", ")}.`);
    renderForm(form, plan);
    requestPlan(plan);
  }

  // Ask for a name, then save. `source` is a build form, or {lab} for a built lab.
  function savePreset(source, suggested) {
    let m;
    const name = h("input", { type: "text", id: "preset-name", maxlength: "60", value: suggested || "", autocomplete: "off" });
    const err = h("p", { class: "error", role: "alert" });
    const go = h("button", { class: "btn btn-build", type: "button", text: "Save preset" });
    let replace = false;
    name.addEventListener("input", () => { replace = false; go.textContent = "Save preset"; err.textContent = ""; });
    const save = () => act(go, async () => {
      err.textContent = "";
      try {
        const r = await api("POST", "/api/presets", { ...source, name: name.value, replace });
        m.close(); toast(r.message);
        await loadPresets();
        const box = document.querySelector(".steps > div"), form = document.querySelector(".steps"), plan = document.querySelector(".plan");
        if (box && form && plan && state.catalog) drawPresets(box, form, plan);
      } catch (e) {
        err.textContent = e.message;
        if (e.data.exists) replace = true;
      }
    }, "Saving").then(() => { if (replace) go.textContent = "Replace it"; });
    go.addEventListener("click", save);
    name.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); save(); } });
    m = modal(h("div", { class: "build-confirm" }, h("h3", {}, icon("bookmark"), " Save as a preset"),
      h("p", { class: "muted", text: "Keeps every setting and add-on so you can build it again from the top of Build a lab." }),
      h("div", { class: "field" }, h("label", { for: "preset-name", text: "Name" }), name, err),
      h("div", { class: "cxn-actions" }, h("button", { class: "btn btn-quiet", type: "button", text: "Cancel", onclick: () => m.close() }), go)));
    requestAnimationFrame(() => { name.focus(); name.select(); });
  }

  function step(n, title, ...body) {
    return h("section", { class: "step", "aria-labelledby": `step-${n}` },
      h("div", { class: "step-head" }, h("span", { class: "step-num", text: String(n) }), h("h2", { id: `step-${n}`, text: title })),
      ...body);
  }

  function osFamily(t) {
    t = String(t || "");
    if (t.startsWith("win")) return "windows";
    if (t.includes("kali")) return "kali";
    if (t.startsWith("rocky")) return "redhat";
    return "debian";
  }
  // Which app list applies to an OS: Kali and the other Debian-ish distros share one.
  function appFamily(t) {
    const fam = osFamily(t);
    return fam === "windows" ? "windows" : fam === "redhat" ? "redhat" : "debian";
  }

  function fieldControl(f, values, changed) {
    const id = `f-${f.key}`;
    const help = f.help ? h("p", { class: "help", id: `${id}-help`, text: f.help }) : null;
    const set = (v) => { values[f.key] = v; changed(); };
    if (f.type === "bool") {
      return h("div", { class: "field field-wide" }, h("label", { class: "check", for: id },
        h("input", { type: "checkbox", id, checked: !!values[f.key], onchange: (ev) => set(ev.target.checked) }),
        h("span", { class: "field-label", text: f.label }), help));
    }
    if (f.type === "int") {
      const out = h("output", { id, "aria-live": "polite", text: String(values[f.key]) });
      const minus = h("button", { type: "button", "aria-label": `Fewer ${f.label.toLowerCase()}`, text: "−" });
      const plus = h("button", { type: "button", "aria-label": `More ${f.label.toLowerCase()}`, text: "+" });
      const sync = () => { out.textContent = String(values[f.key]); minus.disabled = values[f.key] <= f.min; plus.disabled = values[f.key] >= f.max; };
      minus.addEventListener("click", () => { if (values[f.key] > f.min) { values[f.key]--; sync(); changed(); } });
      plus.addEventListener("click", () => { if (values[f.key] < f.max) { values[f.key]++; sync(); changed(); } });
      sync();
      return h("div", { class: "field" }, h("span", { class: "field-label", id: `${id}-label`, text: f.label }),
        h("div", { class: "stepper", role: "group", "aria-labelledby": `${id}-label` }, minus, out, plus), help);
    }
    if (f.type === "select" && f.choices.length <= 2) {
      const name = `r-${f.key}`;
      return h("div", { class: "field" }, h("span", { class: "field-label", id: `${id}-label`, text: f.label }),
        h("div", { class: "segmented", role: "radiogroup", "aria-labelledby": `${id}-label` },
          f.choices.map(([value, label]) => h("label", {},
            h("input", { type: "radio", name, value: String(value), checked: String(values[f.key]) === String(value),
              onchange: () => set(value) }), label))),
        h("p", { class: "help", text: (f.choices.find((c) => String(c[0]) === String(values[f.key])) || [])[2] || "" }));
    }
    if (f.type === "text") {
      const input = h("input", { type: "text", id, value: values[f.key], spellcheck: "false", "aria-describedby": help ? `${id}-help` : false });
      let t;
      input.addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => set(input.value.trim()), 350); });
      let control = input;
      if (f.generate) {
        const roll = h("button", { type: "button", class: "btn btn-quiet btn-sm", title: "Generate a name", "aria-label": "Generate a name" }, icon("refresh"));
        roll.addEventListener("click", async () => {
          roll.disabled = true;
          try { const r = await api("GET", `/api/gen/${f.generate}`); if (r && r.value) { input.value = r.value; set(r.value); } }
          catch (e) { /* leave the current value */ }
          finally { roll.disabled = false; }
        });
        control = h("div", { class: "input-row" }, input, roll);
      }
      return h("div", { class: "field" }, h("label", { for: id, text: f.label }), control, help);
    }
    if (f.type === "password") {
      const input = h("input", { type: "password", id, value: values[f.key], autocomplete: "new-password", "aria-describedby": help ? `${id}-help` : false });
      let t;
      input.addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => set(input.value), 350); });
      return h("div", { class: "field" }, h("label", { for: id, text: f.label }), input, help);
    }
    if (f.type === "apps") {
      const fam = appFamily(values[f.os_field]);
      const avail = (state.catalog.apps || []).filter((a) => (a.os || []).includes(fam));
      const availKeys = new Set(avail.map((a) => a.key));
      const sel = new Set((Array.isArray(values[f.key]) ? values[f.key] : []).filter((k) => availKeys.has(k)));
      values[f.key] = [...sel];   // drop any apps not valid for the chosen OS
      const count = h("span", { class: "muted small" });
      const setCount = () => { count.textContent = sel.size ? `${sel.size} selected` : "none selected"; };
      const groups = h("div", { class: "apps-groups" });
      for (const cat of (state.catalog.app_categories || [])) {
        const items = avail.filter((a) => a.cat === cat);
        if (!items.length) continue;
        groups.append(h("div", { class: "apps-cat" }, h("h4", { text: cat }),
          h("div", { class: "apps-grid" }, items.map((a) => {
            const aid = `app-${a.key}`;
            return h("label", { class: "app-check", for: aid },
              h("input", { type: "checkbox", id: aid, checked: sel.has(a.key),
                onchange: (ev) => { ev.target.checked ? sel.add(a.key) : sel.delete(a.key); values[f.key] = [...sel]; setCount(); changed(); } }),
              h("span", { text: a.name }));
          }))));
      }
      if (!avail.length) groups.append(h("p", { class: "muted", text: "No pre-install apps for this operating system." }));
      setCount();
      return h("div", { class: "field field-wide apps-field" },
        h("div", { class: "apps-head" }, h("span", { class: "field-label", text: f.label }), count), help, groups);
    }
    let options;
    if (f.type === "template") {
      options = state.catalog.catalogs[f.catalog].map((c) => [c.template, c.label + (c.state === "ready" ? "" :
        c.state === "building" ? " (building now)" : c.state === "not built" ? " (needs a one-off build)" : " (downloads and builds the first time)")]);
    } else {
      options = f.choices.map(([v, label]) => [v, label]);
    }
    const select = h("select", { id, "aria-describedby": help ? `${id}-help` : false,
      onchange: (ev) => { const pick = options.find((o) => String(o[0]) === ev.target.value); set(pick ? pick[0] : ev.target.value); } },
      options.map(([v, label]) => h("option", { value: String(v), selected: String(values[f.key]) === String(v), text: label })));
    return h("div", { class: "field" }, h("label", { for: id, text: f.label }), select, help);
  }

  function renderProfiles() {
    const box = document.getElementById("profiles");
    if (!box) return;
    const B = state.build, p = state.plan;
    const standard = p ? p.ram_standard : null, lean = p ? p.ram_lean : null;
    if (lean === null || lean === undefined) B.ram_profile = "standard";
    const option = (value, title, size, text) => h("label", { class: "profile" },
      h("input", { type: "radio", name: "profile", value, checked: B.ram_profile === value, disabled: size === null || size === undefined,
        onchange: () => { B.ram_profile = value; requestPlan(document.querySelector(".plan")); } }),
      h("span", { class: "field-label", text: title }), h("span", { class: "gb", text: size === null || size === undefined ? "n/a" : gb(size) }),
      h("span", { class: "help", text }));
    box.replaceChildren(
      option("standard", "Standard", standard, "As the lab was designed."),
      option("lean", "Lean", lean, lean === null || lean === undefined ? "Makes no difference for this lab." :
        "Windows VMs get 4 GB and tool servers 2 GB less. Slower, but leaves room for other labs."));
  }

  function checkId() {
    const B = state.build, input = document.getElementById("range-id"), err = document.getElementById("range-id-error");
    if (!input) return true;
    let problem = "";
    if (!/^[A-Za-z][A-Za-z0-9-]{0,19}$/.test(B.range_id)) problem = "Start with a letter; letters, digits and hyphens only; 20 characters max.";
    else if (state.plan && state.plan.existing_ids.includes(B.range_id)) problem = `A lab called ${B.range_id} already exists.`;
    err.textContent = problem;
    input.setAttribute("aria-invalid", problem ? "true" : "false");
    return !problem;
  }

  let planTimer = null;
  function requestPlan(planEl) {
    clearTimeout(planTimer);
    planTimer = setTimeout(() => fetchPlan(planEl), 200);
  }

  async function fetchPlan(planEl) {
    const B = state.build;
    const seq = ++state.planSeq;
    planEl.setAttribute("aria-busy", "true");
    try {
      const p = await api("POST", "/api/plan", { blueprint: B.blueprint, options: B.options, addons: B.addons,
        dfir_template: B.dfir_template, ram_profile: B.ram_profile, mission_difficulty: B.mission_difficulty });
      if (seq !== state.planSeq) return;
      state.plan = p; state.planError = null;
      if (state.redrawAddons) state.redrawAddons();   // availability tracks your choices
      if (state.updateDifficulty) state.updateDifficulty();   // only shown when the lab has a domain
      if (!B.idTouched) { B.range_id = p.suggested_id; const i = document.getElementById("range-id"); if (i) i.value = B.range_id; }
      if (!B.nameTouched) { B.name = p.default_name; const n = document.getElementById("range-name"); if (n) n.value = B.name; }
    } catch (e) {
      if (seq !== state.planSeq) return;
      state.planError = e.message;
      state.confirmWhenReady = false;
    } finally {
      if (seq === state.planSeq) planEl.removeAttribute("aria-busy");
    }
    renderProfiles();
    checkId();
    renderPlan(planEl);
  }

  function laneColour(lane, index) {
    if (lane.tools) return "var(--cable-tools)";
    if (lane.label === "Attacker") return "var(--cable-attack)";
    return CABLES[index % CABLES.length];
  }

  function renderPlan(planEl) {
    const p = state.plan;
    planEl.replaceChildren(h("div", { class: "plan-head" }, h("h2", { id: "plan-title", text: "Range map" }),
      p ? h("span", { class: "muted small", text: p.firewall === "segmented" ? "Firewall: only allowed flows" : "Firewall: open between VLANs" }) : null));
    if (state.planError) planEl.append(h("div", { class: "notice bad", role: "alert", text: state.planError }));
    if (!p) { planEl.append(loadingBar("Working out what this lab needs…", true)); return; }

    const seen = new Set();
    let plain = 0;
    const map = h("div", { class: "map", role: "img", "aria-label": mapDescription(p) },
      h("div", { class: "router" }, h("strong", { text: "Router" }), h("span", { text: ".254 on each VLAN" }),
        h("span", { text: gb(p.router_ram) })),
      p.lanes.map((lane) => {
        const colour = laneColour(lane, lane.tools || lane.label === "Attacker" ? 0 : plain++);
        return h("div", { class: "lane", vars: { "--c": colour } },
          h("div", { class: "lane-head" }, h("strong", { text: lane.label }), h("span", { text: `VLAN ${lane.vlan}` }),
            h("span", { text: `10.x.${lane.vlan}.0/24` })),
          h("div", { class: "tags" }, lane.vms.map((vm) => {
            seen.add(vm.name);
            return h("div", { class: "tag" + (state.prevVms.size && !state.prevVms.has(vm.name) ? " is-new" : "") },
              h("div", { class: "tag-head" }, vmIcon(vm), h("b", { text: vm.hostname })),
              h("span", { class: "os", text: `${vm.os}, ${gb(vm.ram)}, .${vm.octet}` }),
              vm.tags.length ? h("span", { class: "roles", text: vm.tags.join(", ") }) : null);
          })));
      }));
    state.prevVms = seen;

    const m = p.memory || {};
    const total = m.total || p.ram;
    const usedElsewhere = m.total ? Math.max(0, m.total - (m.available || 0)) : 0;
    const over = m.available && p.ram > m.available - 2;
    const bar = h("div", { class: "ram-bar" + (over ? " over" : "") },
      h("div", { class: "legend" }, h("span", {}, h("strong", { text: gb(p.ram) }), " for this lab"),
        m.total ? h("span", { text: `${Math.round(m.available)} GB free of ${Math.round(m.total)} GB` }) : null),
      h("div", { class: "bar", "aria-hidden": "true", vars: {
        "--used": `${Math.min(100, (usedElsewhere / total) * 100)}%`,
        "--this": `${Math.min(100 - Math.min(100, (usedElsewhere / total) * 100), (p.ram / total) * 100)}%` } },
        h("span", { class: "used" }), h("span", { class: "this" })));

    const needed = h("ul", { class: "checklist" }, p.templates.map((t) => h("li", {},
      h("span", { text: t.label }),
      h("span", { class: "state " + (t.state === "ready" ? "state-ready" : t.state === "building" ? "state-building" : "state-missing"),
        text: t.state === "ready" ? "Ready" : t.state === "building" ? "Building" : t.state === "not built" ? "Needs building" : "Downloads first" }))));

    const est = p.estimate;
    const estimate = est ? h("div", { class: "estimate" }, icon("clock", "estimate-ico"),
      h("div", {}, h("strong", { text: `~${est.total}` }), " estimated build time",
        h("div", { class: "help", text: est.templates
          ? `about ${est.templates} building the templates it needs, then ${est.deploy} to deploy`
          : `about ${est.deploy} to deploy (templates already built)` }))) : null;

    planEl.append(map, bar,
      h("div", { class: "field" }, h("h3", { text: "Templates" }), needed),
      estimate,
      p.domains.length ? h("p", { class: "small muted", text: `Domain: ${p.domains.join(", ")}. Timezone: ${p.timezone}.` }) : h("p", { class: "small muted", text: `Timezone: ${p.timezone}.` }),
      ...p.warnings.map((w) => h("div", { class: "notice warn", text: w })),
      h("div", { id: "plan-footer", class: "field" }));
    renderPlanFooter(planEl);
  }

  function mapDescription(p) {
    return p.lanes.map((l) => `${l.label} (VLAN ${l.vlan}): ${l.vms.map((v) => `${v.hostname}, ${v.os}`).join("; ")}`).join(". ");
  }

  // A modal overlay, appended to <body> so it floats above the app shell.
  function modal(content) {
    const prevFocus = document.activeElement;   // so focus returns here on close
    const dialog = h("div", { class: "modal-dialog", role: "dialog", "aria-modal": "true", tabindex: "-1" }, content);
    const backdrop = h("div", { class: "modal-backdrop" }, dialog);
    const close = () => {
      backdrop.remove();
      document.removeEventListener("keydown", onKey);
      if (prevFocus && prevFocus.focus) { try { prevFocus.focus(); } catch (e) { /* trigger gone */ } }
    };
    const focusables = () => Array.from(dialog.querySelectorAll(
      'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])'
    )).filter((el) => el.offsetParent !== null);
    const onKey = (e) => {
      if (e.key === "Escape") { e.preventDefault(); close(); return; }
      if (e.key !== "Tab") return;
      const f = focusables();                       // keep Tab inside the dialog
      if (!f.length) { e.preventDefault(); dialog.focus(); return; }
      const first = f[0], last = f[f.length - 1], here = document.activeElement;
      if (e.shiftKey && (here === first || here === dialog)) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && here === last) { e.preventDefault(); first.focus(); }
    };
    backdrop.addEventListener("pointerdown", (e) => { if (e.target === backdrop) close(); });
    document.addEventListener("keydown", onKey);
    document.body.appendChild(backdrop);
    requestAnimationFrame(() => dialog.focus());
    return { close };
  }

  // A press-and-hold confirm button: fills over `ms`, fires once when full, and
  // resets if released early. Works with pointer and keyboard (hold Space/Enter).
  function holdButton(label, onConfirm, ms = 1300) {
    const fill = h("span", { class: "hold-fill" });
    fill.style.setProperty("--hold-ms", ms + "ms");
    const btn = h("button", { class: "btn btn-build btn-wide hold-btn", type: "button", "aria-label": label + " — press and hold" },
      fill, h("span", { class: "hold-label" }, icon("shield"), h("span", { text: label })));
    let timer = null, done = false;
    const start = () => { if (done || timer) return; btn.classList.add("holding"); timer = setTimeout(() => { timer = null; done = true; btn.classList.add("done"); onConfirm(btn); }, ms); };
    const cancel = () => { if (timer) { clearTimeout(timer); timer = null; } if (!done) btn.classList.remove("holding"); };
    btn.addEventListener("pointerdown", (e) => { e.preventDefault(); start(); });
    for (const ev of ["pointerup", "pointerleave", "pointercancel"]) btn.addEventListener(ev, cancel);
    btn.addEventListener("keydown", (e) => { if ((e.key === " " || e.key === "Enter") && !e.repeat) { e.preventDefault(); start(); } });
    btn.addEventListener("keyup", (e) => { if (e.key === " " || e.key === "Enter") cancel(); });
    return btn;
  }

  // The build confirmation: a summary of what will be created, the time estimate,
  // and a hold-to-confirm button that kicks off the actual build.
  function openBuildConfirm(planEl) {
    const B = state.build, p = state.plan;
    if (!p) return;
    const lab = currentLab();
    const addonTitles = (B.addons || []).map((k) => { const a = (state.catalog.addons || []).find((x) => x.key === k); return a ? a.title : k; });
    const vmCount = (p.lanes || []).reduce((s, l) => s + (l.vms ? l.vms.length : 0), 0);

    const row = (k, v) => (v == null || v === "") ? null : h("div", { class: "cfm-row" }, h("span", { class: "cfm-k", text: k }), h("span", { class: "cfm-v", text: String(v) }));
    const grid = h("div", { class: "cfm-grid" },
      row("Lab", lab ? lab.title : B.blueprint),
      row("Lab ID", B.range_id),
      B.name ? row("Name", B.name) : null,
      row("Machines", `${vmCount} ${vmCount === 1 ? "VM" : "VMs"}`),
      row("Memory", gb(p.ram) + (B.ram_profile && B.ram_profile !== "standard" ? ` · ${B.ram_profile} profile` : "")),
      (p.domains && p.domains.length) ? row("Domain", p.domains.join(", ")) : null,
      row("Add-ons", addonTitles.length ? addonTitles.join(", ") : "None"),
      p.has_missions ? row("Missions", (state.catalog.difficulties.find((d) => d.key === p.difficulty) || {}).label || p.difficulty) : null);

    let plain = 0;
    const nets = h("div", { class: "cfm-nets" }, (p.lanes || []).map((l) => h("div", { class: "cfm-net", vars: { "--c": laneColour(l, l.tools || l.label === "Attacker" ? 0 : plain++) } },
      h("div", { class: "cfm-net-head" }, h("strong", { text: l.label }), h("span", { class: "muted small", text: `VLAN ${l.vlan}` })),
      h("div", { class: "cfm-net-vms", text: (l.vms || []).map((v) => v.hostname).join(", ") }))));

    const est = p.estimate;
    const estimate = est ? h("div", { class: "estimate" }, icon("clock", "estimate-ico"),
      h("div", {}, h("strong", { text: `~${est.total}` }), " estimated build time",
        h("div", { class: "help", text: est.templates ? `about ${est.templates} building templates, then ${est.deploy} to deploy` : `about ${est.deploy} to deploy (templates ready)` }))) : null;

    // Capacity meter: requested RAM against the node's total, so an over-commit is
    // obvious at the final gate (not just buried in the plan warnings).
    const cap = (() => {
      const total = (p.memory && p.memory.total) || 0;
      const avail = (p.memory && p.memory.available) || 0;
      const need = p.ram || 0;
      if (!total) return null;
      const ratio = Math.min(need / total, 1);
      const over = avail && need > avail;            // more than is free right now
      const tight = !over && need > total * 0.85;    // little headroom left
      const cls = over ? "bad" : tight ? "warn" : "ok";
      const note = over
        ? `Needs ~${gb(need)} but only ${Math.round(avail)} GB is free right now — the node would be oversubscribed and VMs may not all start.`
        : tight
          ? `Needs ~${gb(need)} of ${Math.round(total)} GB — not much headroom left on the node.`
          : `Needs ~${gb(need)} of ${Math.round(total)} GB — comfortable.`;
      return h("div", { class: "cfm-cap" },
        h("div", { class: "cfm-cap-head" }, h("span", { class: "cfm-k", text: "Node capacity" }),
          h("span", { class: "muted small", text: `${Math.round(avail)} GB free of ${Math.round(total)} GB` })),
        h("div", { class: "cap-bar" }, h("div", { class: "cap-fill cap-" + cls, vars: { "--w": (ratio * 100) + "%" } })),
        h("div", { class: "cfm-cap-note cap-" + cls, text: note }));
    })();

    let m;
    const hold = holdButton("Hold to build", async (btn) => {
      await act(btn, async () => {
        try {
          const r = await api("POST", "/api/build", { blueprint: B.blueprint, options: B.options, addons: B.addons,
            dfir_template: B.dfir_template, ram_profile: B.ram_profile, range_id: B.range_id, name: B.name, mission_difficulty: B.mission_difficulty });
          m.close(); toast(r.message); B.idTouched = false; B.nameTouched = false;
          location.hash = `#/labs/${encodeURIComponent(r.range_id)}`;
        } catch (e) { m.close(); toast(e.message, "bad"); requestPlan(planEl); }
      }, "Starting the build");
    });
    const cancel = h("button", { class: "btn btn-quiet", type: "button", text: "Cancel", onclick: () => m.close() });

    m = modal(h("div", { class: "build-confirm" },
      h("h2", {}, icon("build"), " Confirm build"),
      h("p", { class: "muted", text: "Review what will be created, then press and hold to start." }),
      grid,
      cap,
      h("h3", { class: "cfm-sub", text: "Machines & networks" }), nets,
      estimate,
      ...(p.warnings || []).map((w) => h("div", { class: "notice warn small", text: w })),
      h("div", { class: "confirm-actions" }, cancel, hold),
      h("p", { class: "cfm-hint help", text: "Hold the button for a moment to confirm." })));
  }

  function renderPlanFooter(planEl) {
    const footer = planEl.querySelector("#plan-footer");
    const p = state.plan;
    if (!footer || !p) return;
    const B = state.build;
    footer.replaceChildren();
    if (p.missing_roles.length) {
      footer.append(h("div", { class: "notice bad", text: `These add-on roles aren't installed on the node: ${p.missing_roles.join(", ")}. Press Update now on the Updates page to fetch them, then come back here.` }));
    }
    const missing = p.missing_templates;
    const waiting = missing.filter((t) => t.state !== "building");
    if (missing.length) {
      const msg = waiting.length
        ? `${plural(waiting.length, "template")} need${waiting.length === 1 ? "s" : ""} building before this lab can be built. ${missing.some((t) => t.template.startsWith("win")) ? "Windows takes about an hour each." : "Linux takes 10-20 minutes each."}`
        : "The templates this lab needs are building now. This page checks every 30 seconds.";
      const box = h("div", { class: "notice warn" }, h("span", { text: msg }));
      if (waiting.length) {
        const btn = h("button", { class: "btn", type: "button", text: `Download and build ${plural(waiting.length, "template")}` });
        btn.addEventListener("click", () => act(btn, async () => {
          const r = await api("POST", "/api/templates/build", { templates: waiting.map((t) => t.template) });
          toast(r.message);
          requestPlan(planEl);
        }, "Starting"));
        box.append(btn);
      }
      footer.append(box);
      if (!state.templatePoll) {
        state.templatePoll = every(30000, () => { if (document.querySelector(".plan")) requestPlan(planEl); });
      }
    }
    const blocked = missing.length || p.missing_roles.length || state.planError || !checkId();
    const build = h("button", { class: "btn btn-build btn-wide", type: "button", disabled: !!blocked, text: "Build lab" });
    build.addEventListener("click", () => openBuildConfirm(planEl));
    const keep = h("button", { class: "btn btn-quiet btn-wide-quiet", type: "button", onclick: () => {
      const lab = currentLab();
      savePreset({ blueprint: B.blueprint, options: B.options, addons: B.addons, dfir_template: B.dfir_template, ram_profile: B.ram_profile, mission_difficulty: B.mission_difficulty },
        B.nameTouched && B.name ? B.name : lab ? lab.title : "");
    } }, icon("bookmark"), "Save as a preset");
    footer.append(build,
      h("p", { class: "help", text: "You'll get a summary to review and confirm before anything is built." }), keep);
    if (state.confirmWhenReady) {   // a preset was picked: go straight to the summary
      state.confirmWhenReady = false;
      if (!blocked && !document.querySelector(".modal-backdrop")) openBuildConfirm(planEl);
      else if (blocked) toast("It's all filled in, but it can't be built yet. The panel by the Build button says why.");
    }
  }

  // ---------------------------------------------------------------- labs
  // A glanceable "what needs attention" strip above the labs list: failed builds,
  // labs left powered on, and an available update. Shows only actionable items, and
  // nothing at all when everything's quiet.
  function attentionStrip(labs) {
    const failed = labs.filter((l) => l.state === "ERROR");
    const on = labs.filter((l) => l.on && l.state === "SUCCESS");
    const chips = [];
    if (failed.length) chips.push({ kind: "bad", ico: "warning", text: `${plural(failed.length, "lab")} failed to build`, href: `#/labs/${encodeURIComponent(failed[0].id)}` });
    if (on.length) chips.push({ kind: "warn", ico: "power", text: `${plural(on.length, "lab")} powered on` });
    if (state.updateReady) chips.push({ kind: "info", ico: "download", text: "Update available", href: "#/updates" });
    if (!chips.length) return null;
    return h("div", { class: "attention" }, chips.map((c) => {
      const kids = [icon(c.ico), h("span", { text: c.text })];
      return c.href ? h("a", { class: `att-chip att-${c.kind}`, href: c.href }, ...kids)
        : h("span", { class: `att-chip att-${c.kind}` }, ...kids);
    }));
  }

  async function viewLabs(selected) {
    const list = h("div", { class: "lab-list", "aria-label": "Labs" });
    const attn = h("div", { class: "attention-wrap" });
    const detail = h("section", { class: "detail", "aria-live": "off" });
    const labsEl = h("div", { class: "labs" }, h("div", { class: "field" }, h("h1", { text: "My labs" }), attn, list), detail);
    shell("labs", labsEl);
    let listSig = null;
    const drawList = async () => {
      let data;
      try { data = await api("GET", "/api/labs"); } catch (e) { list.replaceChildren(h("p", { class: "notice bad", text: e.message })); return; }
      // With no labs there's no detail pane to show, so center the empty state
      // instead of leaving it stranded in the narrow left column.
      labsEl.classList.toggle("is-empty", !data.labs.length);
      if (!data.labs.length) {
        listSig = "empty";
        list.replaceChildren(h("div", { class: "panel" }, h("p", { text: "No labs yet." }),
          h("a", { class: "btn btn-build", href: "#/build", text: "Build your first lab" })));
        detail.replaceChildren();
        return;
      }
      // Default to the first lab in place - update the URL without re-navigating -
      // so switching to this tab renders once (and its entrance animation plays)
      // instead of bouncing through a second navigation.
      if (!selected) {
        selected = data.labs[0].id;
        history.replaceState(history.state, "", "#/labs/" + encodeURIComponent(selected));
      }
      // Only rebuild the list when it actually changed, so it doesn't churn every 8s.
      const sig = JSON.stringify([selected, state.updateReady, data.labs.map((l) => [l.id, l.state, l.state_label, l.name, l.vms, l.on, l.number, l.testing])]);
      if (sig !== listSig) {
        listSig = sig;
        attn.replaceChildren(); const strip = attentionStrip(data.labs); if (strip) attn.append(strip);
        list.replaceChildren(...data.labs.map((l) => h("div", { class: "lab-row" + (l.id === selected ? " is-current" : "") },
          h("a", { class: "lab-row-main", href: `#/labs/${encodeURIComponent(l.id)}`, "aria-current": l.id === selected ? "true" : false },
            h("span", { class: "id", text: l.id }), h("span", { class: `pill pill-${l.state.split(" ")[0]}`, text: l.state_label }),
            h("span", { class: "sub", text: `${l.name ? l.name + ". " : ""}${plural(l.vms, "VM")}, 10.${l.number}.0.0/16${l.testing ? ", testing mode on" : ""}` })),
          labPowerToggle(l))));
      }
    };
    // A one-tap power toggle on each built lab, so "is it on? turn it off" doesn't need
    // opening the lab. State lags a little (the VMs take time to change), so the poll
    // reconciles the on/off colour.
    function labPowerToggle(l) {
      if (l.state !== "SUCCESS") return null;
      const on = !!l.on;
      const btn = h("button", { class: "lab-power" + (on ? " is-on" : ""), type: "button",
        title: on ? "Power off" : "Power on", "aria-label": (on ? "Power off " : "Power on ") + l.id }, icon("power"));
      btn.addEventListener("click", async (e) => {
        e.preventDefault(); e.stopPropagation();
        if (btn.disabled) return;
        btn.disabled = true; btn.classList.add("busy");
        try {
          await api("POST", `/api/labs/${encodeURIComponent(l.id)}/action`, { action: on ? "power_off" : "power_on" });
          haptic(14);
          toast(on ? `Powering off ${l.id}…` : `Powering on ${l.id}…`);
          listSig = null;            // force the next poll to redraw with fresh state
          drawList();
        } catch (err) { toast(err.message, "bad"); }
        btn.disabled = false; btn.classList.remove("busy");
      });
      return btn;
    }
    await drawList();
    every(8000, drawList);
    if (selected) labDetail(selected, detail);
  }

  // The stages a Ludus deploy moves through, for the build HUD.
  const DEPLOY_STAGES = [
    { label: "Preparing", ico: "cpu" },
    { label: "Creating VMs", ico: "server" },
    { label: "Configuring", ico: "spark" },
    { label: "Finalizing", ico: "check" },
  ];

  // Work out which stage a build is on, and a plain-language "now" line, from the
  // VM list plus the tail of the Ludus/Ansible log (which VMs exist and are on,
  // and the most recent Ansible PLAY/TASK). Best-effort and defensive.
  function parseDeploy(text, lab) {
    const vms = lab.vms || [];
    const up = vms.filter((v) => v.on).length, total = vms.length;
    const lines = String(text || "").split("\n");
    let taskIdx = -1, recapIdx = -1, task = null;
    for (let i = lines.length - 1, stop = Math.max(0, lines.length - 600); i >= stop; i--) {
      if (recapIdx < 0 && /PLAY RECAP/.test(lines[i])) recapIdx = i;
      if (taskIdx < 0) { const m = lines[i].match(/TASK \[([^\]]+)\]/); if (m) { taskIdx = i; task = m[1].trim(); } }
      if (taskIdx >= 0 && recapIdx >= 0) break;
    }
    let stage;
    if (lab.state === "SUCCESS") stage = 3;
    else if (recapIdx > taskIdx && recapIdx >= 0) stage = 3;   // between/after plays
    else if (taskIdx >= 0) stage = 2;
    else if (total > 0) stage = 1;
    else stage = 0;
    let activity;
    if (stage === 2 && task) {
      const parts = task.split(" : ");
      activity = (parts.length > 1 ? parts.slice(1).join(" : ") : task).trim();
      if (/gathering facts/i.test(activity)) activity = "Connecting to the VMs";
    } else {
      activity = ["Validating the configuration and preparing templates",
        total ? `Cloning and starting virtual machines — ${up} of ${total} up` : "Cloning templates and creating virtual machines",
        "Configuring the machines with Ansible",
        "Finishing up and taking a final snapshot"][stage];
    }
    return { stage, activity, up, total };
  }

  // The sleek build HUD: a stage pipeline, a live "now" line and VM chips.
  function deployHud(id, lab, d) {
    const pipe = [];
    DEPLOY_STAGES.forEach((s, i) => {
      const cls = i < d.stage ? "is-done" : i === d.stage ? "is-active" : "is-todo";
      pipe.push(h("div", { class: "dp-stage " + cls }, icon(i < d.stage ? "check" : s.ico), h("span", { text: s.label })));
      if (i < DEPLOY_STAGES.length - 1) pipe.push(h("div", { class: "dp-conn" + (i < d.stage ? " is-done" : "") }));
    });
    const vms = lab.vms || [];
    const chips = vms.slice(0, 14).map((v) => h("span", { class: "dp-vm" + (v.on ? " is-on" : "") },
      h("span", { class: "dot" + (v.on ? " on" : "") }), vmIcon(v),
      h("span", { text: (v.name || "").replace(id + "-", "") })));
    return h("div", { class: "deploy-hud" },
      h("div", { class: "dp-head" }, h("span", { class: "spinner" }), h("span", { text: `Building ${id}` }),
        h("span", { class: "dp-pct", text: `stage ${Math.min(d.stage + 1, 4)} of 4` })),
      h("div", { class: "deploy-pipe" }, ...pipe),
      h("div", { class: "deploy-now" }, h("span", { class: "dp-pulse" }),
        h("span", {}, h("span", { class: "dp-now-label", text: "Now " }), h("b", { text: d.activity }))),
      vms.length ? h("div", { class: "deploy-vms" }, ...chips,
        h("span", { class: "dp-count", text: `${d.up} / ${d.total} up` })) : null);
  }

  // ----------------------------------------------------------- network map
  // A self-contained, dependency-free force-directed diagram of a lab: internet,
  // router and every VM, with edges coloured by VLAN. Nodes drag, the canvas pans
  // and zooms, and clicking a node opens an info panel with its identity + creds.
  function networkMap(lab, onReset) {
    const vlanOf = (ip) => { const p = String(ip || "").split("."); return p.length >= 3 ? p[2] : null; };
    const roleOf = (vm, hasTool) =>
      vm.router ? "Router" : vm.is_dc ? "Domain controller" : vm.family === "kali" ? "Attacker — Kali"
      : hasTool ? "Security tool" : vm.family === "windows" ? "Windows host" : vm.family ? "Linux host" : "Host";
    const palette = ["--cable-1", "--cable-3", "--cable-2", "--cable-4", "--cable-5"];

    const mk = (tag, attrs) => { const e = document.createElementNS(SVGNS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); return e; };
    const svg = mk("svg", { class: "netmap-svg" });
    const viewG = mk("g", {}), linkG = mk("g", {}), nodeG = mk("g", {});
    viewG.append(linkG, nodeG); svg.append(viewG);

    const nodes = [], byId = {};
    let links = [], vlans = [], vlanColor = {}, routerNode = null;
    const internet = { id: "__net", type: "internet", vlan: null, r: 26, x: 0, y: 0, vx: 0, vy: 0 };

    function makeNodeEl(n) {
      const g = mk("g", { class: "nm-node nm-" + n.type + " nm-new", tabindex: "0", role: "button" });
      const disc = mk("circle", { class: "nm-disc", r: n.r }); disc.style.stroke = n.color; n.discEl = disc;
      const glyph = n.type === "internet" ? icon("connect") : (n.vm ? vmIcon(n.vm) : icon("router"));
      // A nested <svg> is sized by its width/height ATTRIBUTES, not CSS, in Chrome.
      glyph.setAttribute("x", -13); glyph.setAttribute("y", -13);
      glyph.setAttribute("width", 26); glyph.setAttribute("height", 26);
      const label = mk("text", { class: "nm-label", y: n.r + 15 });
      label.textContent = n.type === "internet" ? "Internet" : n.vm.name.replace(lab.id + "-", "");
      g.append(disc, glyph, label);
      if (n.vm && !n.vm.router) { n.powEl = mk("circle", { class: "nm-pow" + (n.vm.on ? " on" : ""), cx: n.r * 0.7, cy: -n.r * 0.7, r: 4 }); g.append(n.powEl); }
      n.el = g; nodeG.append(g);
      setTimeout(() => g.classList.remove("nm-new"), 600);   // one-shot fade-in for a node that just appeared
    }

    function computeColors(vms, toolsByIp) {
      vlans = [...new Set(vms.filter((v) => !v.router).map((v) => vlanOf(v.ip)).filter((x) => x != null))].sort((a, b) => Number(a) - Number(b));
      vlanColor = {};
      vlans.forEach((vl, i) => { vlanColor[vl] = `var(${palette[i % palette.length]})`; });
      for (const v of vms) { const vl = vlanOf(v.ip); if (vl == null) continue;
        if (v.family === "kali") vlanColor[vl] = "var(--cable-attack)";
        else if (toolsByIp[v.ip] && !vms.some((o) => vlanOf(o.ip) === vl && o.is_dc)) vlanColor[vl] = "var(--cable-tools)"; }
    }

    // Reconcile the graph with the current lab: new VM nodes appear (fading in, with
    // the sim pulling them out from the router), existing ones update, vanished ones
    // drop, and links rebuild. This is what makes the map grow live during a build.
    // Returns true when nodes were added or removed.
    function syncGraph(l) {
      const vms = l.vms || [], toolsByIp = {};
      for (const t of (l.tools || [])) if (t.ip) (toolsByIp[t.ip] = toolsByIp[t.ip] || []).push(t);
      computeColors(vms, toolsByIp);
      let changed = false;
      if (!byId.__net) { byId.__net = internet; nodes.push(internet); makeNodeEl(internet); changed = true; }
      const hubBase = nodes.find((n) => n.vm && n.vm.router) || internet;
      const wanted = new Set(["__net"]);
      routerNode = null;
      for (const v of vms) {
        wanted.add(v.name);
        const hasTool = !!toolsByIp[v.ip], vl = v.router ? null : vlanOf(v.ip);
        const key = v.router ? "router" : v.is_dc ? "dc" : v.family === "kali" ? "kali" : hasTool ? "tool" : v.family === "windows" ? "windows" : "linux";
        const color = v.router ? "var(--ink-2)" : (vlanColor[vl] || "var(--cable-1)");
        let n = byId[v.name];
        if (n) {
          n.vm = v; n.tools = toolsByIp[v.ip] || []; n.role = roleOf(v, hasTool); n.vlan = vl; n.color = color; n.type = key;
          n.el.setAttribute("class", "nm-node nm-" + key); if (n.discEl) n.discEl.style.stroke = color;
          if (n.powEl) n.powEl.classList.toggle("on", !!v.on);
        } else {
          n = { id: v.name, type: key, role: roleOf(v, hasTool), vm: v, vlan: vl, color, tools: toolsByIp[v.ip] || [], r: v.router ? 28 : 24,
            x: hubBase.x + (Math.random() - 0.5) * 60, y: hubBase.y + (Math.random() - 0.5) * 60, vx: 0, vy: 0 };
          byId[v.name] = n; nodes.push(n); makeNodeEl(n); changed = true;
        }
        if (v.router) routerNode = n;
      }
      for (let i = nodes.length - 1; i >= 0; i--) { const n = nodes[i]; if (!wanted.has(n.id)) { n.el.remove(); delete byId[n.id]; nodes.splice(i, 1); changed = true; } }
      // rebuild links from scratch (cheap; node positions are preserved)
      for (const ln of links) ln.el.remove();
      links = [];
      const hub = routerNode || internet;
      if (routerNode) links.push({ s: internet, t: routerNode, len: 95, color: "var(--line)", dashed: true });
      for (const n of nodes) { if (n === internet || n === hub) continue; links.push({ s: hub, t: n, len: 140, color: n.color, dashed: false }); }
      for (const ln of links) { ln.el = mk("line", { class: "nm-link", stroke: ln.color, "stroke-width": 2, "stroke-opacity": 0.5 }); if (ln.dashed) ln.el.setAttribute("stroke-dasharray", "4 5"); linkG.append(ln.el); }
      drawLegend();
      return changed;
    }

    let W = 820, H = 460, pan = { x: 0, y: 0 }, zoom = 1, laidOut = false, cooling = 0, raf = 0;
    const reduced = reducedMotion();
    const applyT = () => viewG.setAttribute("transform", `translate(${pan.x} ${pan.y}) scale(${zoom})`);

    function initialLayout() {
      const cx = W / 2, cy = H / 2, hub = routerNode || internet;
      hub.x = cx; hub.y = cy + 14; internet.x = cx; internet.y = cy - Math.min(175, H * 0.37);
      const groups = {};
      for (const n of nodes) { if (n === internet || n === hub) continue; const k = n.vlan == null ? "_" : n.vlan; (groups[k] = groups[k] || []).push(n); }
      const keys = Object.keys(groups), spread = Math.PI * 1.5, base = Math.PI * 0.75;
      keys.forEach((k, gi) => {
        const ang = base + (keys.length === 1 ? spread / 2 : (gi / (keys.length - 1)) * spread), arr = groups[k];
        arr.forEach((n, i) => { const rad = 150 + (i % 2) * 46, a = ang + (i - (arr.length - 1) / 2) * 0.3;
          n.x = cx + Math.cos(a) * rad; n.y = cy + 14 + Math.sin(a) * rad; });
      });
    }
    function step() {
      const cx = W / 2, cy = H / 2, cent = {}, cnt = {};
      for (const n of nodes) if (n.vlan != null) { (cent[n.vlan] = cent[n.vlan] || { x: 0, y: 0 }).x += n.x; cent[n.vlan].y += n.y; cnt[n.vlan] = (cnt[n.vlan] || 0) + 1; }
      for (const k in cent) { cent[k].x /= cnt[k]; cent[k].y /= cnt[k]; }
      for (const n of nodes) {
        if (n.fx != null) { n.x = n.fx; n.y = n.fy; n.vx = n.vy = 0; continue; }
        let fx = (cx - n.x) * 0.012, fy = (cy - n.y) * 0.012;
        if (n.vlan != null) { fx += (cent[n.vlan].x - n.x) * 0.02; fy += (cent[n.vlan].y - n.y) * 0.02; }
        for (const m of nodes) { if (m === n) continue; let dx = n.x - m.x, dy = n.y - m.y, d2 = dx * dx + dy * dy || 0.01, d = Math.sqrt(d2);
          if (d < 0.5) { dx = Math.random() - 0.5; dy = Math.random() - 0.5; d = 1; }
          const rep = 3200 / d2; fx += dx / d * rep; fy += dy / d * rep;
          const min = n.r + m.r + 16; if (d < min) { const p = (min - d) * 0.4; fx += dx / d * p; fy += dy / d * p; } }
        n.vx = (n.vx + fx) * 0.8; n.vy = (n.vy + fy) * 0.8;
      }
      for (const l of links) { const a = l.s, b = l.t; let dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy) || 0.01, f = (d - l.len) / d * 0.05, mx = dx * f, my = dy * f;
        if (a.fx == null) { a.vx += mx; a.vy += my; } if (b.fx == null) { b.vx -= mx; b.vy -= my; } }
      for (const n of nodes) { if (n.fx != null) continue; n.x += n.vx; n.y += n.vy; }
    }
    function render() {
      for (const l of links) { l.el.setAttribute("x1", l.s.x); l.el.setAttribute("y1", l.s.y); l.el.setAttribute("x2", l.t.x); l.el.setAttribute("y2", l.t.y); }
      for (const n of nodes) n.el.setAttribute("transform", `translate(${n.x} ${n.y})`);
    }
    function frame() { if (cooling > 0) { step(); render(); cooling--; raf = requestAnimationFrame(frame); } else raf = 0; }
    function reheat() { if (reduced) { settle(60); return; } cooling = Math.max(cooling, 90); if (!raf) raf = requestAnimationFrame(frame); }
    function settle(t) { for (let i = 0; i < t; i++) step(); render(); }

    const toLocal = (e) => { const r = svg.getBoundingClientRect(); return { x: (e.clientX - r.left - pan.x) / zoom, y: (e.clientY - r.top - pan.y) / zoom }; };
    let drag = null, dragMoved = false, panning = null;
    svg.addEventListener("pointerdown", (e) => {
      const g = e.target.closest(".nm-node");
      if (g) { const n = nodes.find((x) => x.el === g); if (!n) return; drag = n; dragMoved = false; const p = toLocal(e); n._dx = n.x - p.x; n._dy = n.y - p.y; n.fx = n.x; n.fy = n.y; try { svg.setPointerCapture(e.pointerId); } catch (_) {} }
      else { clearSel(); panning = { x: e.clientX, y: e.clientY }; svg.classList.add("grabbing"); try { svg.setPointerCapture(e.pointerId); } catch (_) {} }
    });
    svg.addEventListener("pointermove", (e) => {
      if (drag) { const p = toLocal(e); drag.fx = drag.x = p.x + drag._dx; drag.fy = drag.y = p.y + drag._dy; dragMoved = true; reduced ? render() : reheat(); }
      else if (panning) { pan.x += e.clientX - panning.x; pan.y += e.clientY - panning.y; panning = { x: e.clientX, y: e.clientY }; applyT(); }
    });
    const endPtr = () => { if (drag) { if (!dragMoved) { drag.fx = drag.fy = null; select(drag); } drag = null; } if (panning) { panning = null; svg.classList.remove("grabbing"); } };
    svg.addEventListener("pointerup", endPtr); svg.addEventListener("pointercancel", endPtr);
    svg.addEventListener("wheel", (e) => { e.preventDefault(); const r = svg.getBoundingClientRect(), sx = e.clientX - r.left, sy = e.clientY - r.top, f = e.deltaY < 0 ? 1.12 : 0.89, nz = Math.min(2.6, Math.max(0.4, zoom * f)), k = nz / zoom; pan.x = sx - (sx - pan.x) * k; pan.y = sy - (sy - pan.y) * k; zoom = nz; applyT(); }, { passive: false });
    svg.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { const g = e.target.closest(".nm-node"); const n = g && nodes.find((x) => x.el === g); if (n) { e.preventDefault(); select(n); } } });

    const info = h("div", { class: "netmap-info", hidden: true });
    const rowEl = (k, val, copy) => (val == null || val === "") ? null : h("div", { class: "nmi-row" }, h("span", { class: "nmi-k", text: k }), h("span", { class: "nmi-v" + (copy ? " copyable" : ""), text: String(val) }));
    function buildInfo(n) {
      const close = h("button", { class: "nmi-close", type: "button", "aria-label": "Close", onclick: clearSel }, "✕");
      if (n.type === "internet") return h("div", {}, h("div", { class: "nmi-head" }, h("span", { class: "nmi-title", text: "Internet" }), close),
        h("p", { class: "help", text: "Outbound access via the router's NAT. Inbound connections from the internet are blocked." }));
      const v = n.vm;
      const kids = [h("div", { class: "nmi-head" }, h("span", { class: "nmi-dot" + (v.on ? " on" : "") }), h("span", { class: "nmi-title", text: v.name }), close),
        h("span", { class: "nmi-role", text: n.role }), rowEl("IP", v.ip, true),
        v.ip ? rowEl("Network", `VLAN ${vlanOf(v.ip)} · 10.${lab.number}.${vlanOf(v.ip)}.0/24`) : null,
        rowEl("OS", v.os), rowEl("Domain", v.domain)];
      if (v.router) kids.push(h("p", { class: "help", text: "NAT gateway and router between the lab's networks. Provides DHCP and internet access." }));
      else {
        if (v.default_account) { kids.push(rowEl("Login", v.default_account, true), rowEl("Password", "password", true),
          h("p", { class: "nmi-note help", text: "Ludus default — unless you've changed it." })); }
        for (const t of n.tools) kids.push(h("div", { class: "nmi-tool" }, h("span", { class: "nmi-k", text: t.label }),
          t.url ? h("a", { class: "nmi-v", href: t.url, target: "_blank", rel: "noopener", text: t.url }) : null,
          rowEl("User", t.username, true), rowEl("Pass", t.password, true)));
        if (v.can_reset && v.on && onReset) kids.push(h("button", { class: "btn btn-sm nmi-reset", type: "button", onclick: () => onReset(v) }, icon("key"), "Reset password"));
      }
      return h("div", {}, ...kids.filter(Boolean));
    }
    function select(n) { for (const x of nodes) x.el.classList.toggle("is-sel", x === n); info.hidden = false; info.replaceChildren(buildInfo(n)); }
    function clearSel() { for (const x of nodes) x.el.classList.remove("is-sel"); info.hidden = true; }

    const zoomBy = (f) => { const nz = Math.min(2.6, Math.max(0.4, zoom * f)), k = nz / zoom; pan.x = W / 2 - (W / 2 - pan.x) * k; pan.y = H / 2 - (H / 2 - pan.y) * k; zoom = nz; applyT(); };
    const legendEl = h("div", { class: "netmap-legend" });
    function drawLegend() { legendEl.replaceChildren(...vlans.map((vl) => h("span", { class: "nm-leg" }, h("span", { class: "nm-swatch", style: `background:${vlanColor[vl]}` }), h("span", { text: `VLAN ${vl}` })))); }
    const controls = h("div", { class: "netmap-controls" },
      h("button", { class: "btn btn-sm", type: "button", title: "Reset layout",
        onclick: () => { pan = { x: 0, y: 0 }; zoom = 1; applyT(); for (const n of nodes) n.fx = n.fy = null; initialLayout(); reduced ? settle(400) : reheat(); } }, icon("refresh")),
      h("button", { class: "btn btn-sm", type: "button", title: "Zoom out", onclick: () => zoomBy(0.87) }, "\u2212"),
      h("button", { class: "btn btn-sm", type: "button", title: "Zoom in", onclick: () => zoomBy(1.15) }, "+"),
      h("span", { class: "netmap-hint muted small", text: "Drag nodes · scroll to zoom · click for details" }),
      legendEl);

    const el = h("div", { class: "netmap" }, svg, info, controls);
    const ro = new ResizeObserver(() => {
      const w = svg.clientWidth, hh = svg.clientHeight; if (!w || !hh) return;
      W = w; H = hh; svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
      if (!laidOut) { laidOut = true; initialLayout(); settle(reduced ? 400 : 70); if (!reduced) reheat(); }
    });
    ro.observe(svg);
    syncGraph(lab);   // initial build
    return { el, update(l) { if (syncGraph(l) && laidOut) reheat(); } };
  }

  async function labDetail(id, box) {
    const enc = encodeURIComponent(id);
    const head = h("div", { class: "detail-head" });
    const toolbar = h("div", { class: "toolbar" });
    const deployBanner = h("div", {});
    const extra = h("div", {});
    const checkPanel = h("div", { class: "panel check-panel", hidden: true });
    const missionLine = h("div", { class: "panel mission-line", hidden: true });
    const offBanner = h("div", { hidden: true });
    const power = powerPanel(enc, () => draw());
    const vmsPanel = h("div", { class: "panel vm-panel" });
    const statsPanel = h("div", { class: "panel", hidden: true });
    const toolsPanel = h("div", { class: "panel" });
    const logBox = h("pre", { class: "log", tabindex: "0", "aria-label": "Build log" });
    const logDetails = h("details", { class: "panel" }, h("summary", {}, h("h3", { text: "Full build log" })), logBox);
    const errorsBox = h("pre", { class: "log", hidden: true });
    box.replaceChildren(head, offBanner, toolbar, deployBanner, extra, checkPanel, missionLine, vmsPanel, statsPanel, toolsPanel, power.el, logDetails, errorsBox);
    let lab = null;
    let toolbarFor = "";
    let statsStarted = false;
    let statsSig = null;    // skip re-rendering the live-stats panel when nothing changed
    let headSig = null, checkSig = null, showPassed = false, panelsSig = null;   // same, for the header and the VM/tools panels
    let prevState = null;       // last seen lab.state, to catch the moment a build finishes
    let notifyAsked = false;    // only prompt for browser-notification permission once
    let lastLog = "";           // most recent build-log text (feeds the staged HUD)
    let deploySig = null;       // skip rebuilding the build HUD when nothing changed
    let netmap = null;          // interactive network map, built lazily when shown
    let vmScaffold = false, tableBox = null, netmapBox = null;
    let vmView = localStorage.getItem("bastion-vmview") === "map" ? "map" : "table";
    const baseTitle = document.title;

    // Alert when a build we're watching finishes, so you don't have to babysit the
    // page. Three signals, because any one alone can be missed: an in-page toast, a
    // browser/OS notification (reaches you even if this tab is in the background),
    // and a tab-title marker that stays until you focus the tab again.
    const announceDone = (kind) => {
      const map = {
        ok:      { title: "Lab build complete", msg: `Lab "${id}" finished building — all VMs are up.`, bad: false, mark: "\u2713 " },
        fail:    { title: "Lab build failed", msg: `Lab "${id}" build failed — open "Show build errors" for details.`, bad: true, mark: "\u26a0 " },
        stopped: { title: "Lab build stopped", msg: `Lab "${id}" build was stopped.`, bad: false, mark: "" },
      };
      const m = map[kind];
      if (!m) return;
      toast(m.msg, m.bad ? "bad" : "");
      if (m.mark) {
        document.title = m.mark + id;
        window.addEventListener("focus", () => { document.title = baseTitle; }, { once: true });
      }
      if (kind !== "stopped" && "Notification" in window && Notification.permission === "granted") {
        try { new Notification(m.title, { body: m.msg, tag: "lab-" + id }); } catch (e) { /* notifications are best-effort */ }
      }
    };

    // Fetch the build log once per poll; cache it, refresh the raw-log box when
    // it's open, and hand the text back to the staged HUD.
    const loadLog = async () => {
      let text = lastLog;
      try { const r = await api("GET", `/api/labs/${enc}/log`); text = r.text || ""; lastLog = text; }
      catch (e) { if (logDetails.open && !lastLog) logBox.textContent = e.message; }
      if (logDetails.open) {
        const atBottom = logBox.scrollHeight - logBox.scrollTop - logBox.clientHeight < 40;
        logBox.textContent = text || "Nothing logged yet.";
        if (atBottom) logBox.scrollTop = logBox.scrollHeight;
      }
      return text;
    };
    logDetails.addEventListener("toggle", () => { if (logDetails.open) loadLog(); });

    // The sleek build HUD leads during a deploy; it rebuilds only when the stage,
    // the "now" line or the VM power-state actually changes, so its animations run
    // uninterrupted between polls.
    const renderDeploy = async () => {
      const text = await loadLog();
      if (!lab || lab.state !== "DEPLOYING") { deployBanner.replaceChildren(); deploySig = null; return; }
      const d = parseDeploy(text, lab);
      const sig = `${d.stage}|${d.activity}|${d.up}|${d.total}`;
      if (sig === deploySig) return;
      deploySig = sig;
      deployBanner.replaceChildren(deployHud(id, lab, d));
    };

    const run = (button, action, extraBody, busy) => act(button, async () => {
      const r = await api("POST", `/api/labs/${enc}/action`, Object.assign({ action }, extraBody || {}));
      toast(r.message);
      if (r.job) {   // long action running in the background - wait for the result
        const done = await waitForJob(r.job, () => document.body.contains(box));
        if (done && done.message) toast(done.message, done.status === "error" ? "bad" : undefined);
      }
      await draw();
    }, busy);

    const draw = async () => {
      try { lab = await api("GET", `/api/labs/${enc}`); }
      catch (e) { head.replaceChildren(h("div", { class: "notice bad", text: e.message })); return; }

      // Build-completion notice: fire once when the state leaves DEPLOYING.
      if (prevState === "DEPLOYING" && lab.state !== "DEPLOYING") {
        announceDone(lab.state === "SUCCESS" ? "ok" : lab.state === "ERROR" ? "fail" : "stopped");
      }
      // While a build runs, line up notification permission so the finish alert
      // can reach you even if you've switched to another tab or app.
      if (lab.state === "DEPLOYING" && !notifyAsked && "Notification" in window && Notification.permission === "default") {
        notifyAsked = true;
        Notification.requestPermission().catch(() => {});
      }
      prevState = lab.state;

      const hs = `${lab.id}|${lab.name}|${lab.state_label}|${lab.state}|${lab.number}|${lab.last}|${lab.testing}|${lab.retrying}`;
      if (hs !== headSig) {
        headSig = hs;
        const built = when(lab.last);
        // A failed deploy retries itself; say so, so an ERROR pill doesn't look like a dead end.
        const retry = lab.retrying ? h("p", { class: "muted small retry-note" }, icon("refresh"),
          lab.state === "ERROR" ? ` Build failed - retrying automatically (attempt ${lab.retrying + 1} of ${1 + 2})...`
            : ` Retrying the build automatically (attempt ${lab.retrying + 1} of ${1 + 2})...`) : null;
        head.replaceChildren(
          h("div", {}, h("h2", {}, lab.id, lab.name ? h("span", { class: "name", text: lab.name }) : null),
            h("p", { class: "muted small", text: `Network 10.${lab.number}.0.0/16.${built === "never" ? "" : ` Last built ${built}.`}${lab.testing ? " Testing mode is on." : ""}` }),
            retry),
          h("span", { class: `pill pill-${lab.state.split(" ")[0]}`, text: lab.state_label }));
      }

      const deploying = lab.state === "DEPLOYING";
      // Only rebuild the buttons when the lab's state changes, so a half-confirmed click survives the refresh.
      const signature = `${lab.state}|${lab.testing}|${lab.can_save}`;
      if (signature !== toolbarFor) { toolbarFor = signature; drawToolbar(deploying); }
      drawPanels(deploying);
      drawCheck(deploying);
      drawExtras(deploying);
    };

    // The lab check: one calm line when everything works, the problems spelled out
    // when it doesn't, and the full list a click away.
    const drawCheck = (deploying) => {
      const { running, report, error } = lab.check;
      checkPanel.hidden = deploying || !lab.vms.length;
      const sig = JSON.stringify([running, report && report.ts, report && ago(report.ts), error, showPassed]);
      if (checkPanel.hidden || sig === checkSig) return;
      checkSig = sig;
      const go = h("button", { class: report ? "btn btn-sm" : "btn btn-build btn-sm", type: "button", disabled: !!running, text: report ? "Check again" : "Check this lab" });
      go.addEventListener("click", () => act(go, async () => { await api("POST", `/api/labs/${enc}/check`, {}); await draw(); }, "Starting"));
      let tone = "", glyph = "shield", title = "Lab check", line = "Tests every machine, the domain and the security tools, and says how to fix whatever isn't working.";
      if (report) {
        tone = report.status === "ok" ? "ok" : report.status === "fail" ? "bad" : "warn";
        glyph = tone === "ok" ? "check" : "warning";
        title = report.failed ? `${plural(report.failed, "thing")} ${report.failed === 1 ? "needs" : "need"} attention` : report.unknown ? "Nothing broken that I could see" : "Everything works";
        line = `${report.passed} of ${plural(report.total, "check")} passed${report.unknown ? `, ${report.unknown} couldn't be tested` : ""}. Checked ${ago(report.ts)}.`;
      }
      const item = (r) => h("li", { class: "check-item " + r.status },
        icon(r.status === "ok" ? "check" : r.status === "fail" ? "warning" : "info"),
        h("div", {}, h("b", { text: r.label }), h("div", { class: "muted small", text: r.detail }),
          r.fix ? h("div", { class: "check-fix small", text: r.fix }) : null));
      const list = (rows) => h("ul", { class: "check-list" }, rows.map(item));
      const all = report ? report.results : [];
      const passed = all.filter((r) => r.status === "ok"), rest = all.filter((r) => r.status !== "ok");
      const more = passed.length ? h("details", { class: "check-more", open: showPassed }, h("summary", { text: `Show the ${passed.length} that passed` }),
        ["Machines", "Domain", "Security tools"].map((g) => {
          const rows = passed.filter((r) => r.group === g);
          return rows.length ? [h("h4", { text: g }), list(rows)] : null;
        })) : null;
      if (more) more.addEventListener("toggle", () => { showPassed = more.open; });
      checkPanel.replaceChildren(...[
        h("div", { class: "check-head " + tone }, icon(glyph), h("div", { class: "check-title" }, h("h3", { text: title }), h("p", { class: "muted small", text: line })), go),
        running ? loadingBar(running.total ? `Checking. ${running.done} of ${running.total} done.`
          : running.again ? "Something isn't up yet. Giving it a couple more minutes, then looking again."
            : running.auto ? "The build just finished. Letting everything settle for a minute, then checking." : "Starting the check.", true) : null,
        error && !running ? h("div", { class: "notice bad", text: error }) : null,
        rest.length ? list(rest) : null, more].filter(Boolean));
    };

    const drawExtras = (deploying) => {
      const m = lab.missions;
      missionLine.hidden = deploying || !m.total;
      if (m.total) missionLine.replaceChildren(icon("flag"),
        h("div", { class: "check-title" }, h("h3", { text: "Missions" }),
          h("p", { class: "muted small", text: m.done ? `${m.done} of ${m.total} solved, ${m.score.toLocaleString()} of ${m.max.toLocaleString()} points.` : `${m.total} to play in this lab, attack and defence.` })),
        h("a", { class: "btn btn-sm", href: `#/missions/${enc}`, text: m.done ? "Carry on" : "Play" }));
      power.update(lab.power);
      const next = lab.power.next;
      offBanner.hidden = !(next && next.soon);
      if (!offBanner.hidden && offBanner.dataset.when !== next.when) {
        offBanner.dataset.when = next.when;
        const keep = h("button", { class: "btn", type: "button", text: "Keep it on" });
        keep.addEventListener("click", () => act(keep, async () => {
          await api("POST", `/api/labs/${enc}/power`, { skip: true });
          offBanner.hidden = true; toast("It'll stay on."); await draw();
        }, "Saving"));
        offBanner.replaceChildren(h("div", { class: "notice warn off-soon" }, icon("power"),
          h("span", { text: `This lab powers off at ${next.when}. Reason: ${next.why}.` }), keep));
      }
    };

    const drawToolbar = (deploying) => {
      const powerOn = h("button", { class: "btn", type: "button", text: "Power on" });
      powerOn.addEventListener("click", () => run(powerOn, "power_on", null, "Powering on"));
      const powerOff = h("button", { class: "btn", type: "button", text: "Power off" });
      powerOff.addEventListener("click", () => run(powerOff, "power_off", null, "Powering off"));
      const snap = h("button", { class: "btn", type: "button", text: "Take snapshot" });
      snap.addEventListener("click", () => snapshotForm());
      const back = h("button", { class: "btn", type: "button", text: "Roll back" });
      back.addEventListener("click", () => rollbackList());
      const testing = h("button", { class: "btn", type: "button", text: lab.testing ? "Turn testing mode off" : "Turn testing mode on",
        title: lab.testing ? "Rolls the VMs back to the snapshot taken when testing started" : "Snapshots the VMs and cuts Windows off the internet" });
      testing.addEventListener("click", () => run(testing, lab.testing ? "testing_stop" : "testing_start", null, lab.testing ? "Rolling back" : "Snapshotting"));
      const rebuild = confirmButton("Rebuild", "Click again to rebuild", "", (b) => run(b, "redeploy", null, "Starting"));
      const stop = deploying ? confirmButton("Stop the build", "Click again to stop", "btn-danger", (b) => run(b, "abort", null, "Stopping")) : null;
      const errs = h("button", { class: "btn btn-quiet", type: "button", text: "Show build errors" });
      errs.addEventListener("click", () => act(errs, async () => {
        const r = await api("GET", `/api/labs/${enc}/errors`);
        errorsBox.hidden = false; errorsBox.textContent = r.text;
      }, "Loading"));
      const keep = lab.can_save ? h("button", { class: "btn btn-quiet", type: "button", text: "Save as preset",
        title: "Keep these settings so you can build this lab again in one click", onclick: () => savePreset({ lab: id }, lab.name || id) }) : null;
      const del = h("button", { class: "btn btn-danger", type: "button", text: "Delete lab" });
      del.addEventListener("click", () => deleteForm());
      toolbar.replaceChildren(...[powerOn, powerOff, snap, back, testing, rebuild, stop, errs, keep, del].filter(Boolean));
    };

    // Machines panel: one panel with a Table / Map toggle. The table re-renders each
    // poll; the map is built once (lazily, when the Map view is first shown) so it
    // keeps its layout and grows live as VMs appear during a build.
    function buildVmPanel() {
      if (vmScaffold) return;
      vmScaffold = true;
      tableBox = h("div", { class: "vm-table-box" });
      netmapBox = h("div", { class: "vm-map-box" });
      const viewLabel = (val, text, glyph) => h("label", {}, h("input", { type: "radio", name: "vmview", value: val,
        checked: vmView === val, onchange: () => { vmView = val; localStorage.setItem("bastion-vmview", val); applyVmView(); } }),
        icon(glyph), h("span", { text }));
      vmsPanel.replaceChildren(
        h("div", { class: "vm-panel-head" }, h("h3", {}, icon("server"), " Machines"),
          h("div", { class: "segmented vm-viewtoggle" }, viewLabel("table", "Table", "grid"), viewLabel("map", "Map", "connect"))),
        tableBox, netmapBox);
      applyVmView();
    }
    function applyVmView() {
      if (!vmScaffold) return;
      const showMap = vmView === "map";
      tableBox.hidden = showMap; netmapBox.hidden = !showMap;
      if (showMap && !netmap && lab && lab.vms.length) { netmap = networkMap(lab, resetForm); netmapBox.replaceChildren(netmap.el); }
    }

    const drawPanels = (deploying) => {
      // Always: start live stats once, and keep the build log current each poll.
      if (lab.monitoring && !statsStarted && lab.vms.length && !deploying) {
        statsStarted = true;
        loadStats();
        every(5000, () => { if (document.body.contains(box)) loadStats(); });
      }
      // The staged build HUD leads during a deploy and refreshes every poll; the
      // raw log stays collapsed but available. Off-deploy, keep an open log current.
      if (deploying) renderDeploy();
      else { deployBanner.replaceChildren(); deploySig = null; if (logDetails.open) loadLog(); }

      // Panels only rebuild when their data changed, so the VM and tools tables
      // don't churn (and lose scroll/hover) every 5s.
      const sig = JSON.stringify([deploying,
        lab.vms.map((v) => [v.name, v.ip, v.on, v.router, v.can_reset]),
        lab.tools.map((t) => [t.label, t.url, t.username, t.password])]);
      if (sig === panelsSig) return;
      panelsSig = sig;

      // Machines: table re-renders each poll; the map (if built) grows/refreshes live.
      buildVmPanel();
      if (netmap) netmap.update(lab);
      else if (vmView === "map") applyVmView();   // build it now that VMs exist

      const anyConn = lab.vms.some((v) => !v.router);
      const cols = anyConn ? ["VM", "IP", "Power", "Connect"] : ["VM", "IP", "Power"];
      tableBox.replaceChildren(lab.vms.length
        ? cardTable(h("thead", {}, h("tr", {}, cols.map((t) => h("th", { text: t })))),
          h("tbody", {}, lab.vms.map((v) => {
            const cells = [
              h("td", {}, h("span", { class: "vm-name" }, vmIcon(v),
                h("span", { text: v.name }), v.router ? h("span", { class: "muted small", text: "router" }) : null)),
              h("td", { "data-label": "IP" }, v.ip ? h("span", { class: "copyable", title: "Copy", onclick: () => copy(v.ip), text: v.ip }) : "-"),
              h("td", { "data-label": "Power" }, h("span", { class: "dot" + (v.on ? " on" : "") }), v.on ? "On" : "Off"),
            ];
            if (anyConn) {
              cells.push(h("td", { "data-label": "Connect" }, v.router ? null
                : h("button", { class: "btn btn-quiet btn-sm", type: "button", title: "Show login details",
                    onclick: () => connectModal(v) }, icon("connect"), "Connect")));
            }
            return h("tr", {}, ...cells);
          })))
        : h("p", { class: "muted", text: deploying ? "VMs appear here as Ludus creates them." : "No VMs. Rebuild to create them." }));

      toolsPanel.hidden = !lab.tools.length;
      toolsPanel.replaceChildren(h("h3", { text: "Security tools" }),
        cardTable(h("thead", {}, h("tr", {}, ["Tool", "Address", "Username", "Password"].map((t) => h("th", { text: t })))),
          h("tbody", {}, lab.tools.map((t) => h("tr", {}, h("td", {}, h("span", { class: "vm-name" }, toolLogo(t.label), h("span", { text: t.label }))),
            h("td", { "data-label": "Address" }, t.url.startsWith("http") ? h("a", { href: t.url, target: "_blank", rel: "noopener", text: t.url }) : `RDP to ${t.ip}`),
            h("td", { "data-label": "Username", text: t.username }),
            h("td", { "data-label": "Password" }, h("span", { class: "copyable", title: "Copy", onclick: () => copy(t.password), text: t.password })))))),
        h("p", { class: "help", text: "Connect with WireGuard first (see Connect). HTTPS tools use self-signed certificates, so your browser will warn once; CALDERA and GHOSTS are plain HTTP." }));
    };

    function snapshotForm() {
      const name = h("input", { type: "text", id: "snap-name", value: "clean", maxlength: "40" });
      const desc = h("input", { type: "text", id: "snap-desc", value: "", maxlength: "200" });
      const go = h("button", { class: "btn btn-build", type: "button", text: "Take snapshot" });
      go.addEventListener("click", () => run(go, "snapshot_create", { name: name.value.trim(), description: desc.value }, "Snapshotting every VM").then(() => { if (extra.contains(go)) extra.replaceChildren(); }));
      extra.replaceChildren(h("div", { class: "panel" }, h("h3", { text: "Take a snapshot of every VM" }),
        h("div", { class: "inline-form" },
          h("div", { class: "field" }, h("label", { for: "snap-name", text: "Name" }), name),
          h("div", { class: "field" }, h("label", { for: "snap-desc", text: "Description (optional)" }), desc),
          go, h("button", { class: "btn btn-quiet", type: "button", text: "Cancel", onclick: () => extra.replaceChildren() }))));
      name.focus();
    }

    async function rollbackList() {
      const panel = h("div", { class: "panel" }, h("h3", { text: "Roll back to a snapshot" }), loadingBar("Loading snapshots…"));
      extra.replaceChildren(panel);
      let r;
      try { r = await api("GET", `/api/labs/${enc}/snapshots`); }
      catch (e) { panel.replaceChildren(h("div", { class: "notice bad", text: e.message })); return; }
      panel.replaceChildren(h("h3", { text: "Roll back to a snapshot" }));
      if (!r.snapshots.length) { panel.append(h("p", { class: "muted", text: "This lab has no snapshots yet." })); }
      else {
        panel.append(scrollTable(h("tbody", {}, r.snapshots.map((s) => h("tr", {},
          h("td", {}, h("b", { text: s.name }), s.description ? h("div", { class: "help", text: s.description }) : null),
          h("td", { class: "muted", text: `${plural(s.vms, "VM")}${s.ram ? ", with memory" : ""}` }),
          h("td", { class: "muted", text: s.time ? new Date(s.time * 1000).toLocaleString() : "" }),
          h("td", {}, confirmButton("Roll back", "Click again: changes since then are lost", "", (b) => run(b, "snapshot_revert", { name: s.name }, "Rolling back")
            .then(() => { if (extra.contains(b)) extra.replaceChildren(); }))))))));
      }
      panel.append(h("button", { class: "btn btn-quiet", type: "button", text: "Close", onclick: () => extra.replaceChildren() }));
    }

    function deleteForm() {
      const input = h("input", { type: "text", id: "del-confirm", autocomplete: "off", spellcheck: "false" });
      const go = h("button", { class: "btn btn-danger", type: "button", text: "Delete lab", disabled: true });
      input.addEventListener("input", () => { go.disabled = input.value !== id; });
      go.addEventListener("click", () => act(go, async () => {
        const r = await api("POST", `/api/labs/${enc}/action`, { action: "delete", confirm: input.value });
        extra.replaceChildren();                       // dismiss the confirm panel
        if (r.job) openDeleteProgress(id, r.job);       // show the deletion progress modal
        else { toast(r.message); location.hash = "#/labs"; }
      }, "Deleting"));
      extra.replaceChildren(h("div", { class: "panel" }, h("h3", { text: `Delete ${id}` }),
        h("p", { text: "This deletes every VM in the lab and the lab itself. It can't be undone." }),
        h("div", { class: "inline-form" },
          h("div", { class: "field" }, h("label", { for: "del-confirm", text: `Type ${id} to confirm` }), input),
          go, h("button", { class: "btn btn-quiet", type: "button", text: "Cancel", onclick: () => extra.replaceChildren() }))));
      input.focus();
    }

    const bytes = (n) => {
      if (n === null || n === undefined) return "-";
      const u = ["B", "KB", "MB", "GB", "TB"]; let i = 0, v = n;
      while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
      return `${v >= 10 || i === 0 ? Math.round(v) : v.toFixed(1)} ${u[i]}`;
    };
    const dur = (s) => {
      if (!s) return "just now";
      const d = Math.floor(s / 86400), hrs = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
      if (d) return `${d}d ${hrs}h`;
      if (hrs) return `${hrs}h ${m}m`;
      return `${Math.max(1, m)}m`;
    };
    const minibar = (label, pct, value) => h("div", { class: "minibar" },
      h("span", { class: "mb-label", text: label }),
      h("div", { class: "mb-track", vars: { "--pct": `${Math.min(100, Math.max(0, pct || 0))}%` } },
        h("span", { class: pct != null && pct >= 85 ? "mb-fill hot" : "mb-fill" })),
      h("span", { class: "mb-value", text: value }));

    const loadStats = async () => {
      let s;
      try { s = await api("GET", `/api/labs/${enc}/stats`); } catch { return; }
      if (!s.enabled || !s.vms.length) { statsPanel.hidden = true; return; }
      statsPanel.hidden = false;
      // Only rebuild when something actually changed, so the panel doesn't flicker
      // or replay its bar animations every 5s.
      // Metrics are present only when the VM is on AND Proxmox returned figures.
      const hasMetrics = (v) => !!v.on && v.cpu != null;
      const sig = JSON.stringify([s.metrics_error || "", s.vms.map((v) => [v.name, !!v.on, hasMetrics(v),
        v.cpu != null ? Math.round(v.cpu * 100) : null,
        (v.mem && v.maxmem) ? Math.round((v.mem / v.maxmem) * 100) : null])]);
      if (sig === statsSig) return;
      statsSig = sig;
      const rows = s.vms.map((v) => {
        const on = !!v.on;                 // power comes from Ludus, like the VM table
        const metrics = hasMetrics(v);
        const cpuPct = metrics && v.cpu != null ? Math.round(v.cpu * 100) : null;
        const memPct = metrics && v.mem && v.maxmem ? Math.round((v.mem / v.maxmem) * 100) : null;
        return h("div", { class: "stat-row" + (on ? "" : " is-off") },
          h("div", { class: "stat-name" }, h("span", { class: "dot" + (on ? " on" : "") }), h("b", { text: v.name }),
            h("span", { class: "muted small", text: on ? (metrics ? `up ${dur(v.uptime)}` : "running") : "powered off" })),
          metrics
            ? h("div", { class: "stat-metrics" },
                minibar("CPU", cpuPct, cpuPct == null ? "-" : `${cpuPct}%`),
                minibar("RAM", memPct, memPct == null ? "-" : `${bytes(v.mem)} / ${bytes(v.maxmem)}`),
                h("div", { class: "stat-net muted small" }, `↓ ${bytes(v.netin)}   ↑ ${bytes(v.netout)}`))
            : h("div", { class: "stat-metrics muted small", text: on ? "Live metrics unavailable" : "Powered off" }));
      });
      const children = [h("div", { class: "detail-head" }, h("h3", {}, icon("activity"), " Live stats"),
        h("span", { class: "muted small", text: "every 5s" }))];
      if (s.metrics_error) {
        children.push(h("div", { class: "notice warn small" },
          `Power state is read from Ludus. Live resource metrics are unavailable right now (${s.metrics_error}) \u2014 if this keeps up, re-run setup.sh on the node to refresh the Proxmox monitoring token.`));
      }
      children.push(h("div", { class: "stats" }, ...rows));
      statsPanel.replaceChildren(...children);
    };

    // The default Ludus logins for a VM, so people can open their own Remote
    // Desktop / SSH client and sign in - no downloaded .rdp files to manage.
    function vmCreds(v) {
      if (v.family === "windows") {
        const list = [];
        if (v.domain) list.push(
          { label: "Domain admin", user: "domainadmin@" + v.domain, pass: "password" },
          { label: "Domain user", user: "domainuser@" + v.domain, pass: "password" });
        list.push({ label: "Local admin", user: "localuser", pass: "password" });
        return { proto: "Remote Desktop", list };
      }
      if (v.family === "kali")
        return { proto: "SSH", kali: true, list: [{ label: "Login", user: "kali", pass: "kali" }] };
      const user = v.default_account || "debian";
      return { proto: "SSH", list: [{ label: "Login", user, pass: user === "debian" ? "debian" : "password" }] };
    }

    // Show a VM's connection address + logins, each copyable, with Reset folded in.
    function connectModal(v) {
      const c = vmCreds(v);
      const copyVal = (cls, value) => h("span", { class: "copyable " + cls, title: "Copy", onclick: () => copy(value), text: value });
      const acctEls = c.list.map((a) => h("div", { class: "cxn-acct" },
        h("div", { class: "cxn-acct-label", text: a.label }),
        h("div", { class: "cxn-pair" }, h("span", { class: "cxn-k", text: "User" }), copyVal("cxn-v", a.user)),
        h("div", { class: "cxn-pair" }, h("span", { class: "cxn-k", text: "Pass" }), copyVal("cxn-v", a.pass))));
      const how = c.proto === "Remote Desktop"
        ? "Open Remote Desktop (mstsc on Windows, Microsoft Remote Desktop on macOS), connect to the address above, then sign in with one of these accounts."
        : c.kali ? "SSH to the address above, or open the Kali desktop at https://" + (v.ip || "<kali-ip>") + ":8444 in your browser."
          : "SSH to the address above and sign in.";
      const m = modal(h("div", { class: "build-confirm cxn-modal" },
        h("h3", {}, vmIcon(v), " Connect to ", h("span", { text: v.name })),
        h("div", { class: "cxn-addr" },
          h("span", { class: "cxn-k", text: c.proto }),
          v.ip ? copyVal("cxn-v cxn-addr-v", v.ip) : h("span", { class: "muted", text: "No IP yet - is the VM built?" })),
        h("div", { class: "cxn-accts" }, ...acctEls),
        h("p", { class: "help", text: how }),
        h("p", { class: "help muted small", text: "These are the lab defaults; if you've reset an account, use that password instead." }),
        h("div", { class: "cxn-actions" },
          v.id ? h("button", { class: "btn btn-quiet", type: "button",
            title: "Open the VM's screen in the Proxmox console (you'll sign in to Proxmox once)",
            onclick: () => { api("POST", `/api/labs/${enc}/power`, { touch: true }).catch(() => {}); window.open(`https://${location.hostname}:8006/?console=kvm&novnc=1&vmid=${v.id}&node=${encodeURIComponent(state.node || "")}&resize=scale`, "_blank", "noopener"); } },
            icon("server"), "Console") : null,
          v.can_reset ? h("button", { class: "btn btn-quiet", type: "button", disabled: !v.on,
            title: v.on ? "" : "Power the VM on first", onclick: () => { m.close(); resetForm(v); } }, icon("key"), "Reset password") : null,
          h("button", { class: "btn btn-build", type: "button", text: "Done", onclick: () => m.close() }))));
    }

    function resetForm(v) {
      const isDc = v.is_dc;
      let mode = isDc ? "domain" : "local";
      const acct = h("input", { type: "text", id: "reset-acct", spellcheck: "false", autocomplete: "off", maxlength: "64" });
      const pass = h("input", { type: "password", id: "reset-pass", autocomplete: "new-password", maxlength: "128" });
      const show = h("input", { type: "checkbox", id: "reset-show",
        onchange: (e) => { pass.type = e.target.checked ? "text" : "password"; } });
      const note = h("p", { class: "help" });
      const err = h("p", { class: "error", role: "alert" });
      const go = h("button", { class: "btn btn-build", type: "button", text: "Reset password" });

      const applyMode = () => {
        if (mode === "domain") {
          acct.placeholder = "domain username, e.g. jsmith";
          note.textContent = `Resets a domain account in ${v.domain}. Needs 8+ characters with an upper and lower letter and a digit. Runs on the domain controller.`;
        } else {
          if (!acct.value) acct.value = v.default_account || "";
          acct.placeholder = v.default_account || "username";
          note.textContent = v.family === "windows"
            ? "Resets a local Windows account on this machine, not a domain account."
            : "Resets a local account on this machine.";
        }
      };
      applyMode();

      const modePick = isDc ? h("div", { class: "field" },
        h("span", { class: "field-label", id: "reset-mode-label", text: "Account type" }),
        h("div", { class: "segmented", role: "radiogroup", "aria-labelledby": "reset-mode-label" },
          [["domain", "Domain account"], ["local", "Local to this VM"]].map(([val, label]) =>
            h("label", {}, h("input", { type: "radio", name: "reset-mode", value: val, checked: mode === val,
              onchange: () => { mode = val; acct.value = ""; applyMode(); } }), label)))) : null;

      go.addEventListener("click", () => act(go, async () => {
        err.textContent = "";
        const action = mode === "domain" ? "reset_domain_password" : "reset_os_password";
        try {
          const r = await api("POST", `/api/labs/${enc}/action`,
            { action, vmid: v.id, username: acct.value.trim(), password: pass.value });
          toast(r.message);
          extra.replaceChildren();
        } catch (e) { err.textContent = e.message; }
      }, "Resetting"));

      extra.replaceChildren(h("div", { class: "panel reveal" },
        h("h3", {}, icon("key"), `Reset a password on ${v.name}`),
        modePick,
        h("div", { class: "inline-form" },
          h("div", { class: "field" }, h("label", { for: "reset-acct", text: "Account" }), acct),
          h("div", { class: "field" }, h("label", { for: "reset-pass", text: "New password" }), pass)),
        h("label", { class: "check", for: "reset-show" }, show, h("span", { text: "Show password" })),
        note, err,
        h("div", { class: "inline-form" }, go,
          h("button", { class: "btn btn-quiet", type: "button", text: "Cancel", onclick: () => extra.replaceChildren() }))));
      acct.focus();
    }

    await draw();
    every(5000, () => { if (document.body.contains(box)) draw(); });
  }

  // Automatic power-off for one lab. Built once: the page polls every few seconds,
  // and a form that redraws itself while you're using it is unusable.
  function powerPanel(enc, changed) {
    const daily = h("input", { type: "checkbox", id: "off-daily" });
    const at = h("input", { type: "time", id: "off-at", value: "23:30", "aria-label": "Time to power off" });
    const idle = h("select", { id: "off-idle" }, [[0, "Never"], [1, "1 hour"], [2, "2 hours"], [4, "4 hours"], [8, "8 hours"]]
      .map(([v, t]) => h("option", { value: String(v), text: t })));
    const summary = h("span", { class: "muted small" }), clock = h("p", { class: "help" }), seen = h("p", { class: "help" });
    const skip = h("p", { class: "help", text: "Tonight's power-off is skipped. It's back to normal tomorrow." });
    const save = h("button", { class: "btn btn-build", type: "button", text: "Save" });
    let dirty = false;
    const touch = () => { dirty = true; at.disabled = !daily.checked; };
    for (const el of [daily, at, idle]) el.addEventListener("input", touch);
    save.addEventListener("click", () => act(save, async () => {
      if (daily.checked && !at.value) throw new Error("Pick a time first.");
      const r = await api("POST", `/api/labs/${enc}/power`, { off_at: daily.checked ? at.value : "", idle_hours: Number(idle.value) });
      dirty = false; toast(r.message); await changed();
    }, "Saving"));
    const el = h("details", { class: "panel power-panel" },
      h("summary", {}, h("h3", { text: "Automatic power-off" }), summary),
      h("p", { class: "muted", text: "Gives the memory back when you forget. You get 15 minutes' warning here and in your phone alerts, and nothing is deleted: press Power on to carry on where you left off." }),
      h("div", { class: "fields" },
        h("div", { class: "field" }, h("label", { class: "check", for: "off-daily" }, daily, h("span", { text: "Every day at" })), at, clock),
        h("div", { class: "field" }, h("label", { for: "off-idle", text: "When nobody has used it for" }), idle, seen)),
      skip, h("div", { class: "toolbar" }, save));
    return { el, update(p) {
      const parts = [p.off_at ? `daily at ${p.off_at}` : null, p.idle_hours ? `after ${plural(p.idle_hours, "idle hour")}` : null].filter(Boolean);
      summary.textContent = parts.length ? "On: " + parts.join(", ") : "Off";
      clock.textContent = `The server's clock says ${p.clock}${p.timezone ? ` (${p.timezone})` : ""}.`;
      idle.disabled = !p.can_idle;
      seen.textContent = !p.can_idle ? "Needs live monitoring. Re-run setup.sh on the node to turn it on."
        : p.idle_hours && p.in_use ? `Counts as in use right now: ${p.in_use}.`
          : "Counts Remote Desktop, SSH and busy machines. It can't tell when you're typing in a Console window, so press Keep it on if it warns you there.";
      skip.hidden = !p.skipping;
      if (!dirty) {
        daily.checked = !!p.off_at; if (p.off_at) at.value = p.off_at;
        at.disabled = !p.off_at; idle.value = String(p.idle_hours || 0);
      }
    } };
  }

  // A fresh set of missions on a lab that's already built: same machines, new
  // weaknesses and answers. It redeploys (re-runs Ansible only) and wipes this lab's
  // scores, so it's a confirm-first action.
  function reshuffleButton(labId) {
    return confirmButton("New missions", "Sure? Scores reset", "btn btn-sm", (b) => act(b, async () => {
      const r = await api("POST", `/api/labs/${encodeURIComponent(labId)}/reshuffle`, {});
      toast(r.message);
      location.hash = `#/labs/${encodeURIComponent(labId)}`;   // watch it redeploy
    }, "Shuffling"));
  }

  // Live fire: arm a surprise CALDERA attack at a random time. Admin only, and only
  // when the lab has CALDERA. Shows its state and, once caught, how long it took.
  function livefireControl(labId, lf) {
    if (!state.admin || !lf || !lf.available) return null;
    const label = lf.status === "running" ? "Live fire: running now" : lf.on ? "Live fire: armed" : "Arm live fire";
    const btn = h("button", { class: "btn btn-sm" + (lf.on ? " live-on" : ""), type: "button" }, icon("spark"), label);
    btn.addEventListener("click", () => act(btn, async () => {
      const r = await api("POST", `/api/labs/${encodeURIComponent(labId)}/livefire`, { on: !lf.on, window: lf.window || 4 });
      toast(r.message);
      location.hash = "#/missions/" + encodeURIComponent(labId);
      route();
    }, "Saving"));
    const mine = (lf.detections || {})[state.user];
    return h("span", { class: "livefire-wrap" }, btn,
      mine ? h("span", { class: "muted small", text: `You caught the last one in ${mine} min.` })
        : lf.on ? h("span", { class: "muted small", text: "No warning - watch your logs." }) : null);
  }

  // The debrief: the whole attack path the lab contains, how each step is spotted and
  // how it's closed. Safe to read any time - it names techniques, not answers.
  function debriefPanel(steps) {
    return h("details", { class: "panel debrief" },
      h("summary", {}, icon("info"), h("h3", { text: "Debrief - the attack path in this lab" })),
      h("p", { class: "muted", text: "What's been built into this domain, how each shows up in the logs, and how you'd close it. No spoilers - the specific accounts and answers aren't here." }),
      h("ol", { class: "debrief-list" }, steps.map((d) => h("li", {},
        h("div", { class: "debrief-head" }, h("b", { text: d.title }), h("span", { class: "muted small", text: d.attack })),
        h("p", { text: d.what }),
        h("div", { class: "debrief-row" }, h("span", { class: "debrief-k", text: "Spot it" }), h("span", { text: d.detect })),
        h("div", { class: "debrief-row" }, h("span", { class: "debrief-k", text: "Close it" }), h("span", { text: d.fix }))))));
  }

  // ---------------------------------------------------------------- missions
  // On phones each track becomes a swipeable, snap-scrolling carousel: one mission
  // at a time with position dots. On desktop the wrapper is inert and the grid shows
  // as usual (dots hidden by CSS). CSS scroll-snap does the swiping - no gesture JS.
  function missionCarousel(cards) {
    const grid = h("div", { class: "mission-grid" }, cards);
    if (cards.length < 2) return grid;
    const dots = h("div", { class: "mission-dots", "aria-hidden": "true" }, cards.map(() => h("span", { class: "mdot" })));
    const sync = () => {
      const w = grid.clientWidth || 1;
      const i = Math.max(0, Math.min(cards.length - 1, Math.round(grid.scrollLeft / w)));
      [...dots.children].forEach((d, k) => d.classList.toggle("on", k === i));
    };
    grid.addEventListener("scroll", () => requestAnimationFrame(sync), { passive: true });
    requestAnimationFrame(sync);
    return h("div", { class: "mission-carousel" }, dots, grid);
  }

  async function viewMissions(selected) {
    const body = h("div", { class: "missions" }, loadingBar("Finding your missions…", true));
    const pick = h("div", {});
    shell("missions", h("div", { class: "detail" },
      h("div", { class: "field" }, h("h1", { text: "Missions" }),
        h("p", { class: "muted", text: "Real attacks on the weaknesses built into your lab, and how to catch them. Hints cost points; wrong answers don't." })),
      pick, body));
    let labs;
    try { labs = (await api("GET", "/api/missions")).labs; }
    catch (e) { body.replaceChildren(h("div", { class: "notice bad", text: e.message })); return; }
    if (!labs.length) {
      body.replaceChildren(h("div", { class: "panel empty-state" }, icon("flag"), h("h2", { text: "No missions yet" }),
        h("p", { class: "muted", text: "They come with any lab that has a domain or CALDERA in it. Build one and they'll be waiting here." }),
        h("a", { class: "btn btn-build", href: "#/build", text: "Build a lab" })));
      return;
    }
    const lab = labs.find((l) => l.id === selected) || labs[0];
    if (labs.length > 1) {
      pick.append(h("nav", { class: "mission-labs", "aria-label": "Lab" }, labs.map((l) => h("a", { class: "btn btn-sm" + (l === lab ? " is-on" : ""),
        href: `#/missions/${encodeURIComponent(l.id)}`, "aria-current": l === lab ? "true" : false }, l.id,
        l.difficulty ? h("span", { class: "diff-dot diff-" + l.difficulty, title: diffLabel(l.difficulty) }) : null,
        h("span", { class: "muted small", id: l === lab ? "mission-count" : null, text: `${l.done}/${l.total}` })))));
    }
    const url = `/api/labs/${encodeURIComponent(lab.id)}/missions`;
    const typed = {};   // half-typed answers survive a redraw
    const notes = {};   // what the last try said, per mission
    let justSolved = null;

    const play = (button, m, what, busy) => act(button, async () => {
      const d = await api("POST", url, { mission: m.id, do: what, answer: typed[m.id] || "" });
      notes[m.id] = d.correct === false ? d.note : "";
      if (d.correct) { justSolved = m.id; const now = d.missions.find((x) => x.id === m.id); toast(`Solved. +${now.earned} points.`); haptic([12, 60, 30]); }
      draw(d);
    }, busy);

    const card = (m) => {
      const input = m.kind === "answer" && !m.solved ? h("input", { type: "text", id: `m-${m.id}`, placeholder: m.placeholder, "aria-label": `Answer for ${m.title}`,
        value: typed[m.id] || "", autocomplete: "off", autocapitalize: "none", spellcheck: "false", maxlength: "200" }) : null;
      const go = h("button", { class: "btn btn-build", type: "submit", text: "Check" });
      const form = m.solved ? null : h("form", { class: "mission-answer" + (input ? "" : " no-input"), onsubmit: (e) => {
        e.preventDefault();
        if (input && !input.value.trim()) { input.focus(); return; }
        play(go, m, "answer", "Checking");
      } }, input, go);
      if (input) input.addEventListener("input", () => { typed[m.id] = input.value; });
      const hint = !m.solved && m.hints_left ? h("button", { class: "btn btn-quiet btn-sm", type: "button", text: `Hint (costs ${m.hint_cost})` }) : null;
      if (hint) hint.addEventListener("click", () => play(hint, m, "hint", "Fetching"));
      const show = m.can_reveal ? confirmButton("Show the answer", "Sure? It scores nothing", "btn-quiet btn-sm", (b) => play(b, m, "reveal", "Fetching")) : null;
      return h("article", { class: "panel mission" + (m.solved ? " solved" : "") + (justSolved === m.id ? " just-solved" : "") },
        h("header", {}, m.solved ? icon(m.revealed ? "eye" : "check") : null, h("h3", { text: m.title }),
          h("span", { class: "mission-points", text: m.solved ? `${m.earned} of ${m.points}` : `${m.worth} points` })),
        h("p", { text: m.brief }),
        m.hints.length ? h("ul", { class: "mission-hints" }, m.hints.map((t) => h("li", { text: t }))) : null,
        m.solved ? h("p", { class: "mission-learn" }, m.answer ? h("code", { text: m.answer }) : null, m.learn ? h("span", { class: "muted small", text: m.learn }) : null) : null,
        form, notes[m.id] && !m.solved ? h("p", { class: "error", role: "alert", text: notes[m.id] }) : null,
        hint || show ? h("div", { class: "toolbar" }, hint, show) : null);
    };

    const draw = (d) => {
      const active = document.activeElement && document.activeElement.id;
      const count = document.getElementById("mission-count");
      if (count) count.textContent = `${d.done}/${d.total}`;
      const tracks = [...new Set(d.missions.map((m) => m.track))];
      body.replaceChildren(
        ...[!lab.ready ? h("div", { class: "notice warn", text: `${lab.id} isn't finished building, so some of this won't work yet.` }) : null,
          d.broken.length ? h("div", { class: "notice warn" }, h("span", { text: "The last lab check found this lab's domain isn't set up properly, so some missions can't be solved yet." }),
            h("a", { href: `#/labs/${encodeURIComponent(lab.id)}`, text: "See what to fix" })) : null,
          h("div", { class: "panel mission-score" },
            h("div", {},
              h("div", { class: "mission-total" }, h("b", { text: d.score.toLocaleString() }), h("span", { class: "muted", text: ` of ${d.max.toLocaleString()} points` }),
                d.difficulty ? h("span", { class: "diff-pill diff-" + d.difficulty, text: diffLabel(d.difficulty) }) : null),
              h("div", { class: "mb-track", vars: { "--pct": `${d.max ? (d.score / d.max) * 100 : 0}%` } }, h("span", { class: "mb-fill" })),
              h("p", { class: "muted small", text: d.done === d.total ? `Every mission in ${lab.id} solved.` : `${d.done} of ${d.total} solved in ${lab.id}` })),
            d.board.length > 1 ? h("ol", { class: "mission-board" }, d.board.map((r) => h("li", { class: r.user === state.user ? "me" : "" },
              h("span", { text: r.user }), h("b", { text: String(r.score) })))) : null,
            h("div", { class: "mission-actions" }, reshuffleButton(lab.id), livefireControl(lab.id, d.livefire))),
          ...tracks.map((t) => h("section", { class: "mission-track" }, h("h2", { text: t }),
            missionCarousel(d.missions.filter((m) => m.track === t).map(card)))),
          d.debrief && d.debrief.length ? debriefPanel(d.debrief) : null].filter(Boolean));
      justSolved = null;
      if (active && document.getElementById(active)) document.getElementById(active).focus();
    };
    try { draw(await api("GET", url)); }
    catch (e) { body.replaceChildren(h("div", { class: "notice bad", text: e.message })); }
  }

  // ---------------------------------------------------------------- templates
  async function viewTemplates() {
    const table = h("div", { class: "panel" });
    const add = h("div", { class: "panel" });
    const logBox = h("pre", { class: "log", tabindex: "0", "aria-label": "Template build log" });
    const logDetails = h("details", { class: "panel" }, h("summary", {}, h("h3", { text: "Build log" })), logBox);
    shell("templates", h("div", { class: "detail" },
      h("div", { class: "field" }, h("h1", { text: "Templates" }),
        h("p", { class: "muted", text: "Each operating system is installed once from its official ISO, then every lab clones it. Windows takes about an hour; Linux 10-20 minutes. Rebuild re-images one from scratch if it ever goes bad — running labs aren't affected." })),
      table, add, logDetails));

    const loadLog = async () => {
      try { const r = await api("GET", "/api/templates/log"); logBox.textContent = r.text || "Nothing logged yet."; logBox.scrollTop = logBox.scrollHeight; }
      catch (e) { logBox.textContent = e.message; }
    };
    logDetails.addEventListener("toggle", () => { if (logDetails.open) loadLog(); });

    let tmplSig = null;
    const draw = async () => {
      let d;
      try { d = await api("GET", "/api/templates"); } catch (e) { table.replaceChildren(h("div", { class: "notice bad", text: e.message })); return; }
      // Log stays current every poll; the table only rebuilds when a template's
      // state changes (tickBars glides the build bars between polls), so the table
      // and the "Add version" dropdown don't churn every 15s.
      if (d.templates.some((t) => t.state === "building") && !logDetails.open) logDetails.open = true;
      if (logDetails.open) loadLog();
      const tsig = JSON.stringify([d.templates.map((t) => [t.template, t.state]), d.available.map((t) => t.template)]);
      if (tsig === tmplSig) return;
      tmplSig = tsig;
      const notBuilt = d.templates.filter((t) => t.state === "not built");
      const all = h("button", { class: "btn btn-build", type: "button", disabled: !notBuilt.length,
        text: notBuilt.length ? `Build ${plural(notBuilt.length, "template")} that ${notBuilt.length === 1 ? "isn't" : "aren't"} built` : "Everything is built or building" });
      all.addEventListener("click", () => act(all, async () => { toast((await api("POST", "/api/templates/build", { all: true })).message); await draw(); }, "Starting"));
      table.replaceChildren(h("div", { class: "detail-head" }, h("h3", { text: "On this node" }), all),
        cardTable(h("thead", {}, h("tr", {}, ["Operating system", "Template", "Status"].map((t) => h("th", { text: t })).concat(h("th", { "aria-label": "Actions" })))),
          h("tbody", {}, d.templates.map((t) => h("tr", {}, h("td", {}, h("span", { class: "vm-name" }, logo(osKey(t.template), "k-" + (osKey(t.template) === "windows" ? "windows" : osKey(t.template) === "kali" ? "kali" : "linux")), h("span", { text: t.label }))), h("td", { class: "muted", "data-label": "Template", text: t.template }),
            h("td", { "data-label": "Status" }, t.state === "building" ? buildBar(t)
              : h("span", { class: "state " + (t.state === "ready" ? "state-ready" : "state-missing"),
                text: t.state === "ready" ? "Ready" : "Not built" })),
            h("td", { class: "row-actions" }, templateAction(t, draw)))))));

      if (d.available.length) {
        const select = h("select", { id: "add-template" }, d.available.map((t) => h("option", { value: t.template, text: t.label })));
        const go = h("button", { class: "btn", type: "button", text: "Download and build" });
        go.addEventListener("click", () => act(go, async () => {
          toast((await api("POST", "/api/templates/build", { templates: [select.value] })).message);
          await draw();
        }, "Starting"));
        add.hidden = false;
        add.replaceChildren(h("h3", { text: "Add another version" }),
          h("p", { class: "muted", text: "Get a version ready before you need it. The lab builder also offers this when you pick a version that isn't here yet." }),
          h("div", { class: "inline-form" }, h("div", { class: "field" }, h("label", { for: "add-template", text: "Operating system" }), select), go));
      } else { add.hidden = true; }
    };
    await draw();
    every(15000, () => { if (document.body.contains(table)) draw(); });
    every(1000, tickBars);   // glide the build bars between server polls
  }

  function fmtElapsed(s) {
    s = Math.max(0, Math.floor(s));
    if (s < 60) return s + "s";
    const m = Math.floor(s / 60);
    return m < 60 ? m + "m" : Math.floor(m / 60) + "h " + String(m % 60).padStart(2, "0") + "m";
  }

  // Per-row template action: Build a missing one, or Rebuild a ready one (admins only,
  // and only templates BASTION can get back). Nothing while it's already building.
  function templateAction(t, redraw) {
    if (t.state === "not built") {
      const b = h("button", { class: "btn btn-sm", type: "button", text: "Build" });
      b.addEventListener("click", () => act(b, async () => {
        toast((await api("POST", "/api/templates/build", { templates: [t.template] })).message);
        await redraw();
      }, "Starting"));
      return b;
    }
    if (t.state === "ready" && state.admin && t.rebuildable) {
      return confirmButton("Rebuild", "Rebuild — sure?", "btn-sm", (b) => act(b, async () => {
        toast((await api("POST", "/api/templates/rebuild", { template: t.template })).message);
        await redraw();
      }, "Starting"));
    }
    return null;
  }

  function buildBar(t) {
    const known = typeof t.pct === "number";
    const fill = h("div", { class: "tbar-fill" + (known ? "" : " tbar-indet") });
    if (known) fill.style.width = t.pct + "%";
    const label = h("span", { class: "tbar-label",
      text: known ? "Building " + t.pct + "% · " + fmtElapsed(t.elapsed) : "Building…" });
    const wrap = h("div", { class: "tbar-wrap" }, label, h("div", { class: "tbar-track" }, fill));
    if (known) { wrap.dataset.eta = t.eta; wrap.dataset.base = t.elapsed; wrap.dataset.started = Date.now(); }
    return wrap;
  }

  // Advance the build bars each second between the 15s server polls, then the
  // next poll reconciles them with the node's real state.
  function tickBars() {
    document.querySelectorAll(".tbar-wrap[data-eta]").forEach((w) => {
      const eta = +w.dataset.eta;
      if (!eta) return;
      const elapsed = (+w.dataset.base) + (Date.now() - (+w.dataset.started)) / 1000;
      const pct = Math.min(95, Math.round(elapsed * 100 / eta));
      const fill = w.querySelector(".tbar-fill");
      if (fill) fill.style.width = pct + "%";
      const label = w.querySelector(".tbar-label");
      if (label) label.textContent = "Building " + pct + "% · " + fmtElapsed(elapsed);
    });
  }

  // ---------------------------------------------------------------- red
  async function viewRed() {
    const list = h("div", {});
    shell("red", h("div", { class: "detail" },
      h("div", { class: "field" }, h("h1", {}, icon("spark"), " Red — adversary emulation"),
        h("p", { class: "muted", text: "Drive emulations by asking Claude in Claude Desktop (it uses the MCP tools), or from CALDERA's own UI — then work the blue side. Snapshot a range before a drill and revert after; reveal an operation's answer key once you've finished hunting to grade yourself." })),
      list));

    let redSig = null;
    const draw = async () => {
      let d;
      try { d = await api("GET", "/api/red"); }
      catch (e) { list.replaceChildren(h("div", { class: "notice bad", text: e.message })); return; }
      // Only rebuild when the red-side data changed, so a revealed answer key and
      // the page generally don't get wiped every 15s.
      const sig = JSON.stringify(d);
      if (sig === redSig) return;
      redSig = sig;
      const panels = [];
      if (!d.key_set) {
        panels.push(h("div", { class: "notice warn" }, h("div", { class: "notice-row" }, icon("warning"),
          h("span", { text: "Set LAB_CALDERA_KEY on the node (it's in the detection lab's CALDERA deploy log) to list and drive operations from here." }))));
      }
      if (!d.servers || !d.servers.length) {
        panels.push(h("div", { class: "panel" }, h("p", { class: "help" }, icon("warning"),
          " No running detection lab has a CALDERA server. Build a detection lab with the CALDERA engine (or “both”) to use the red side.")));
      } else {
        d.servers.forEach((s) => {
          const ops = s.operations || [];

          // The "answer key" for one operation: ground-truth ATT&CK timeline.
          const answerKey = (r) => {
            const kids = [h("p", { class: "muted", text:
              `${r.steps} step(s) · ${(r.hosts || []).length} host(s) · tactics: ${(r.tactics || []).join(", ") || "—"}` })];
            if ((r.techniques || []).length) {
              kids.push(h("div", { class: "tech-chips" }, r.techniques.map((t) =>
                h("span", { class: "tech-chip", title: t.tactic || "" },
                  h("code", { text: t.technique_id || "" }), " " + (t.technique || "")))));
            }
            kids.push(h("p", { class: "help", text:
              "Ground truth — grade your hunt against this. Pivot your SIEM / Velociraptor on each technique and host around the listed times." }));
            kids.push(scrollTable(
              h("thead", {}, h("tr", {}, ["Time", "Host", "Tactic", "Technique", "Ability", "Command"].map((t) => h("th", { text: t })))),
              h("tbody", {}, (r.timeline || []).map((e) => h("tr", {},
                h("td", { text: (e.time || "").replace("T", " ").slice(0, 19) }),
                h("td", { text: e.host || "" }),
                h("td", { text: e.tactic || "" }),
                h("td", {}, e.technique_id ? h("code", { text: e.technique_id }) : null, " " + (e.technique || "")),
                h("td", { text: e.ability || "" }),
                h("td", {}, h("code", { class: "cmd", text: e.command || "" })))))));
            return h("div", { class: "answer-key" }, ...kids);
          };

          const opCard = (o) => {
            const details = h("div", {});
            let shown = false;
            const btn = h("button", { class: "btn btn-quiet btn-sm", type: "button" }, icon("eye"), " Reveal answer key");
            btn.addEventListener("click", async () => {
              if (shown) { details.replaceChildren(); shown = false; btn.replaceChildren(icon("eye"), document.createTextNode(" Reveal answer key")); return; }
              btn.disabled = true;
              try {
                const r = await api("GET", `/api/red/report?range=${encodeURIComponent(s.range)}&op=${encodeURIComponent(o.id)}`);
                details.replaceChildren(answerKey(r)); shown = true;
                btn.replaceChildren(icon("eye"), document.createTextNode(" Hide answer key"));
              } catch (e) { details.replaceChildren(h("p", { class: "notice bad", text: e.message })); }
              finally { btn.disabled = false; }
            });
            return h("div", { class: "op-card" },
              h("div", { class: "op-head" }, h("span", { class: "op-name", text: o.name || "(unnamed)" }),
                h("span", { class: "state", text: o.state || "" }), o.id ? btn : null), details);
          };

          const opsView = ops.length
            ? h("div", { class: "op-list" }, ops.map(opCard))
            : h("p", { class: "help", text: s.operations ? "No operations yet. Ask Claude to start one, or launch one in CALDERA."
                : (s.reachable ? "Set LAB_CALDERA_KEY to list operations." : "Can't reach CALDERA from the node yet.") });

          const snap = h("button", { class: "btn btn-quiet btn-sm", type: "button" }, icon("stack"), " Snapshot");
          snap.addEventListener("click", async () => {
            snap.disabled = true;
            try { const r = await api("POST", `/api/labs/${encodeURIComponent(s.range)}/action`,
              { action: "snapshot_create", name: "pre-attack", description: "Before emulation" }); toast(r.message || "Snapshot taken."); }
            catch (e) { toast(e.message, "bad"); } finally { snap.disabled = false; }
          });
          const revert = h("button", { class: "btn btn-quiet btn-sm", type: "button" }, icon("refresh"), " Revert");
          revert.addEventListener("click", async () => {
            if (!window.confirm("Revert this lab to the 'pre-attack' snapshot? Anything since then is lost.")) return;
            revert.disabled = true;
            try { const r = await api("POST", `/api/labs/${encodeURIComponent(s.range)}/action`,
              { action: "snapshot_revert", name: "pre-attack" }); toast(r.message || "Reverted."); }
            catch (e) { toast(e.message, "bad"); } finally { revert.disabled = false; }
          });

          panels.push(h("div", { class: "panel" },
            h("div", { class: "detail-head" }, h("h3", { text: s.name }),
              h("span", { class: "state " + (s.reachable ? "state-ready" : "state-missing"),
                text: s.reachable ? "CALDERA reachable" : "unreachable" })),
            h("p", { class: "muted" }, "Range ", h("code", { text: s.range }), " · ", (s.state || ""), " · ",
              h("a", { href: s.url, target: "_blank", rel: "noopener", text: "open CALDERA" })),
            h("div", { class: "toolbar snap-bar" }, snap, revert,
              h("span", { class: "help", text: "Snapshot before a drill, revert after to reset the range." })),
            opsView));
        });
      }
      list.replaceChildren(...panels);
    };
    await draw();
    every(15000, () => { if (document.body.contains(list)) draw(); });
  }

  // ---------------------------------------------------------------- connect
  function viewConnect() {
    const creds = [["Windows local admin", "localuser", "password"], ["Domain admin", "<DOMAIN>\\domainadmin", "password"],
      ["Domain user", "<DOMAIN>\\domainuser", "password"], ["Debian", "debian", "debian"], ["Kali", "kali", "kali"],
      ["Kali desktop in a browser", "kali", "password"]];
    shell("connect", h("div", { class: "detail" },
      h("h1", { text: "Connect to your labs" }),
      phoneAccessPanel(),
      h("div", { class: "panel" },
        h("h3", { text: "1. Get on the lab network" }),
        h("p", { text: "Every lab sits on its own private network inside the node. WireGuard puts your computer on those networks." }),
        h("div", { class: "toolbar" }, downloadButton("Download WireGuard config", "btn-build", "/api/wireguard", "ludus-wireguard.conf"),
          h("a", { class: "btn", href: "https://www.wireguard.com/install/", target: "_blank", rel: "noopener", text: "Get the WireGuard app" })),
        h("p", { class: "muted", text: "Import the file into the WireGuard app and turn the tunnel on." })),
      h("div", { class: "panel" },
        h("h3", { text: "2. Open the VMs" }),
        h("p", { text: "On the lab's page, hit Connect on any VM for its address and logins (copy-ready). Windows: open Remote Desktop and connect to that IP. Linux: SSH. Kali's desktop: https://<kali IP>:8444 in your browser." })),
      h("div", { class: "panel" },
        h("h3", { text: "Default logins" }),
        cardTable(h("thead", {}, h("tr", {}, ["Machine", "Username", "Password"].map((t) => h("th", { text: t })))),
          h("tbody", {}, creds.map(([m, u, p]) => h("tr", {}, h("td", { text: m }), h("td", { "data-label": "Username", text: u }), h("td", { "data-label": "Password", text: p }))))),
        h("p", { class: "help", text: "Security tool logins (Kibana, Wazuh, Velociraptor) are on each lab's page. These passwords are deliberately weak: keep labs on their private networks." })),
      state.admin ? alertsPanel() : null,
      certPanel(),
      mcpPanel(),
    ));
  }

  // Phone alerts: off until someone chooses where they go.
  function alertsPanel() {
    const body = h("div", { class: "alerts" }, loadingBar("Loading…", true));
    const panel = h("div", { class: "panel" }, h("h3", {}, icon("bell"), "Phone alerts"), body);
    const EVENTS = [["builds", "A build finishes or fails"], ["power", "A lab is about to power off by itself"], ["health", "The server is in trouble"]];
    const draw = (a, kind = a.kind) => {
      const server = h("input", { type: "url", id: "al-server", value: a.server, spellcheck: "false" });
      const topic = h("input", { type: "text", id: "al-topic", value: a.topic || a.suggest, spellcheck: "false", autocapitalize: "none", autocomplete: "off", maxlength: "64" });
      const topicText = h("span", { class: "copyable", title: "Copy", text: topic.value, onclick: () => copy(topic.value.trim()) });
      topic.addEventListener("input", () => { topicText.textContent = topic.value.trim(); });
      const hook = h("input", { type: "password", id: "al-hook", placeholder: a.webhook_set ? "Saved. Paste a new one to change it." : "https://discord.com/api/webhooks/…", autocomplete: "off" });
      const boxes = EVENTS.map(([k, t]) => [k, h("input", { type: "checkbox", id: `al-${k}`, checked: a.events[k] }), t]);
      const mode = h("div", { class: "segmented", role: "radiogroup", "aria-label": "Where alerts go" }, [["", "Off"], ["ntfy", "ntfy app"], ["discord", "Discord"]]
        .map(([v, t]) => h("label", {}, h("input", { type: "radio", name: "al-kind", value: v, checked: v === kind, onchange: () => draw(a, v) }), t)));
      const save = h("button", { class: "btn btn-build", type: "button", text: "Save" });
      save.addEventListener("click", () => act(save, async () => {
        const r = await api("POST", "/api/alerts", { kind, server: server.value, topic: topic.value.trim(), webhook: hook.value.trim(),
          events: Object.fromEntries(boxes.map(([k, b]) => [k, b.checked])) });
        toast(r.message);
        draw(await api("GET", "/api/alerts"));
      }, "Saving"));
      const test = a.kind && a.kind === kind ? h("button", { class: "btn", type: "button", text: "Send a test" }) : null;
      if (test) test.addEventListener("click", () => act(test, async () => {
        try { toast((await api("POST", "/api/alerts/test", {})).message); } finally { draw(await api("GET", "/api/alerts")); }
      }, "Sending"));
      const last = a.kind && a.last ? h("p", { class: a.last.error ? "error" : "help", text: a.last.error
        ? `The last alert (${a.last.title}, ${ago(a.last.ts)}) didn't get through: ${a.last.error}.` : `Last alert sent ${ago(a.last.ts)}: ${a.last.title}.` }) : null;
      body.replaceChildren(...[
        h("p", { text: "Get a message when something happens, even with this page closed." }), mode,
        kind === "ntfy" ? [h("ol", { class: "cert-steps" },
          h("li", { text: "Install the free ntfy app from the App Store or Google Play. You don't need an account." }),
          h("li", {}, "In the app, tap + and subscribe to this topic: ", topicText),
          h("li", { text: "Press Save here, then Send a test." })),
        h("div", { class: "fields" }, h("div", { class: "field" }, h("label", { for: "al-topic", text: "Topic" }), topic),
          h("div", { class: "field" }, h("label", { for: "al-server", text: "Server" }), server)),
        h("p", { class: "help", text: "ntfy.sh is a public service run by someone else. Each message has the lab's name, what happened and a link to this site. Anyone who knows the topic can read them, so keep it to yourself, or use your own ntfy server." })] : null,
        kind === "discord" ? [h("p", { class: "muted", text: "In Discord, open a channel's settings, then Integrations, Webhooks, New Webhook, and copy its URL." }),
          h("div", { class: "field" }, h("label", { for: "al-hook", text: "Webhook URL" }), hook),
          h("p", { class: "help", text: "Each message has the lab's name, what happened and a link to this site. Everyone in that channel will see it." })] : null,
        kind ? h("div", { class: "alert-events" }, h("span", { class: "field-label", text: "Tell me when" }),
          boxes.map(([k, b, t]) => h("label", { class: "check", for: `al-${k}` }, b, h("span", { text: t })))) : null,
        last, kind || a.kind ? h("div", { class: "toolbar" }, save, test) : null].flat().filter(Boolean));
    };
    api("GET", "/api/alerts").then((a) => draw(a), (e) => body.replaceChildren(h("div", { class: "notice bad", text: e.message })));
    return panel;
  }

  function mcpPanel() {
    const host = location.hostname || "<node-ip>";
    let realToken = "", port = 8444, shown = false;
    const statusEl = h("span", { text: "checking…" });
    const block = h("pre", { class: "mcp-config", text: "" });
    const reveal = h("button", { class: "btn btn-quiet btn-sm", type: "button", text: "Reveal token" });
    const copyBtn = h("button", { class: "btn btn-build btn-sm", type: "button", text: "Copy config" });
    const dl = h("button", { class: "btn btn-sm", type: "button" }, icon("download"), " Download the certificate");
    dl.addEventListener("click", async () => {
      try { await download("/ca.crt", "lab-builder-ca.crt"); } catch (e) { toast(e.message, "bad"); }
    });

    const cfg = (token) => JSON.stringify({
      mcpServers: {
        "ludus-lab-builder": {
          command: "npx",
          args: ["-y", "mcp-remote", "https://" + host + ":" + port + "/mcp",
            "--header", "Authorization: Bearer " + token],
          env: { NODE_EXTRA_CA_CERTS: "/absolute/path/to/lab-builder-ca.crt" },
        },
      },
    }, null, 2);
    const render = () => { block.textContent = cfg(shown && realToken ? realToken : "•".repeat(16)); };
    reveal.addEventListener("click", () => {
      shown = !shown; reveal.textContent = shown ? "Hide token" : "Reveal token"; render();
    });
    copyBtn.addEventListener("click", () => copy(cfg(realToken)));

    const body = h("div", { class: "cert-body" },
      h("p", {}, "Status: ", statusEl),
      h("p", { text: "Drive the builder by chatting with Claude in Claude Desktop — it calls tools to plan and build labs for you. Add this to Claude Desktop’s config (Settings → Developer → Edit Config), then restart it:" }),
      block,
      h("div", { class: "toolbar" }, copyBtn, reveal, dl),
      h("ol", { class: "cert-steps" },
        h("li", {}, "Download the certificate above and set ", h("code", { text: "NODE_EXTRA_CA_CERTS" }),
          " to its full path on your computer, so Node trusts this node."),
        h("li", { text: "Paste the config and restart Claude Desktop." }),
        h("li", { text: "Ask Claude to build a lab — it shows you the plan (RAM, time, warnings) before building." })),
      h("p", { class: "muted", text: "Keep the token private — it can build and destroy labs. LAN only: don’t forward this port to the internet." }));

    const panel = h("div", { class: "panel" },
      h("h3", {}, icon("spark"), " Build labs from Claude Desktop"), body);

    (async () => {
      try {
        const info = await api("GET", "/api/mcp");
        if (!info || !info.available) {
          body.replaceChildren(h("p", { class: "help" }, icon("warning"),
            " The MCP server isn’t set up on this node yet. Re-run setup.sh, then reload this page."));
          return;
        }
        port = info.port || 8444;
        realToken = info.token || "";
        statusEl.textContent = info.running ? "running" : "not reachable — check journalctl -u ludus-lab-mcp";
        statusEl.className = info.running ? "mcp-ok" : "muted";
        if (!realToken) {
          reveal.remove();
          copyBtn.remove();
          block.textContent = cfg("<ask an admin for the token>");
        } else {
          render();
        }
      } catch (err) {
        statusEl.textContent = "unavailable";
      }
    })();

    return panel;
  }

  // "Open BASTION on your phone": scan the QR from a desktop to land on the GUI, then
  // add it to the home screen. On a phone the QR is moot but the install hint matters.
  function phoneAccessPanel() {
    const origin = location.origin + "/";
    const qr = qrSvg(origin, 190);
    const shortUrl = origin.replace(/^https?:\/\//, "").replace(/\/$/, "");
    const url = h("span", { class: "copyable qr-url", title: "Copy", onclick: () => copy(origin), text: shortUrl });
    let action;
    if (isStandalone()) {
      action = h("p", { class: "help", text: "You're in the installed app — nice." });
    } else {
      const iOS = /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
      const btn = h("button", { class: "btn btn-build", type: "button" }, icon("download"), " Add to Home Screen");
      btn.addEventListener("click", async () => {
        if (deferredInstall) {
          deferredInstall.prompt();
          try { await deferredInstall.userChoice; } catch { /* dismissed */ }
          deferredInstall = null;
        } else {
          toast(iOS ? "In Safari: tap Share, then “Add to Home Screen”." : "Open your browser menu and choose “Install app” / “Add to Home Screen”.");
        }
      });
      action = h("div", {}, h("div", { class: "toolbar" }, btn),
        h("p", { class: "help", text: iOS
          ? "On iPhone/iPad, open this address in Safari, tap the Share button, then “Add to Home Screen”. It then opens full-screen like an app."
          : "Tap the button, or use your browser’s “Install app” / “Add to Home Screen”. It then opens full-screen like an app." }));
    }
    return h("div", { class: "panel qr-panel" },
      h("h3", {}, icon("phone"), " Open BASTION on your phone"),
      h("div", { class: "qr-wrap" },
        qr ? h("div", { class: "qr-card" }, qr) : null,
        h("div", { class: "qr-side" },
          h("p", { text: qr
            ? "Point your phone’s camera at this code to open BASTION, then add it to your home screen."
            : "Open this address on your phone, then add it to your home screen." }),
          h("div", { class: "qr-addr" }, h("span", { class: "cxn-k", text: "Address" }), url),
          action)));
  }

  function certPanel() {
    const fp = h("code", { class: "cert-fp", text: "checking…" });
    const expires = h("span", { text: "—" });
    const dl = h("button", { class: "btn btn-build", type: "button" }, icon("download"), " Download the certificate");
    dl.addEventListener("click", async () => {
      try { await download("/ca.crt", "lab-builder-ca.crt"); } catch (e) { toast(e.message, "bad"); }
    });

    const steps = (...items) => h("ol", { class: "cert-steps" }, items.map((t) => h("li", { text: t })));
    const os = (name, ico, content) => h("details", { class: "cert-os" },
      h("summary", {}, icon(ico), h("span", { text: name })), content);

    const body = h("div", { class: "cert-body" },
      h("p", { text: "Your browser warns about this site because its certificate is signed by this node's own private authority, not a public one. Install that authority on a device once and the warning is gone for good on that device." }),
      h("div", { class: "toolbar" }, dl),
      h("p", { class: "help" }, "Fingerprint (SHA-256): ", fp, h("br"),
        "Confirm it matches after downloading. The authority is valid until ", expires, "."),
      h("p", { class: "cert-heading", text: "Then install it:" }),
      os("iPhone / iPad", "phone", steps(
        "Open this page in Safari (not another browser) and tap Download the certificate above, then tap Allow and Close.",
        "Open Settings → General → VPN & Device Management, tap the “Lab builder local CA” profile, and tap Install (enter your passcode).",
        "Open Settings → General → About → Certificate Trust Settings and turn on full trust for “Lab builder local CA”.")),
      os("Android", "phone", steps(
        "Tap Download the certificate above.",
        "Open Settings and search for “CA certificate” (often under Security → More security settings → Install from storage), choose the downloaded file and confirm.",
        "The browser will now trust the site. Some apps ignore user-installed authorities, but Chrome and Firefox honour them.")),
      os("Windows", "windows", h("div", {},
        steps(
          "Download the certificate, then double-click lab-builder-ca.crt.",
          "Click Install Certificate → Local Machine → Next, choose “Place all certificates in the following store”, Browse to “Trusted Root Certification Authorities”, then Finish."),
        h("p", { class: "muted", text: "Or, from an Administrator terminal:" }),
        cmdLine("certutil -addstore -f Root lab-builder-ca.crt"))),
      os("macOS", "disk", steps(
        "Download the certificate and double-click it; Keychain Access opens and adds it to your login keychain.",
        "Find “Lab builder local CA”, double-click it, expand Trust, and set “When using this certificate” to Always Trust. Close the window and enter your password.")),
      h("p", { class: "muted", text: "This file is only the public certificate — the authority's private key never leaves the node and is never downloadable." }));

    const panel = h("div", { class: "panel" },
      h("h3", {}, icon("shield"), " Trust this site on your devices"), body);

    (async () => {
      try {
        const info = await api("GET", "/api/cert");
        if (!info || !info.available) {
          body.replaceChildren(h("p", { class: "help" }, icon("warning"),
            " No certificate authority is set up on this node yet. Re-run setup.sh on the node to create one, then reload this page."));
          return;
        }
        fp.textContent = info.fingerprint || "unavailable";
        expires.textContent = info.expires || "—";
      } catch (err) {
        fp.textContent = "unavailable";
      }
    })();

    return panel;
  }

  // ---------------------------------------------------------------- updates
  function cmdLine(text) {
    return h("div", { class: "cmd" }, h("code", { text }),
      h("button", { class: "btn btn-quiet btn-sm", type: "button", text: "Copy", onclick: () => copy(text) }));
  }

  function featureRequestPanel() {
    const ta = h("textarea", { class: "feature-input", rows: "5",
      placeholder: "e.g. add Windows 7 as a bring-your-own-ISO option, or a Linux Mint template, or a new app in the installer..." });
    const out = h("p", { class: "help" });
    const copyBtn = h("button", { class: "btn btn-build", type: "button", text: "Copy request" });
    copyBtn.addEventListener("click", () => {
      const body = ta.value.trim();
      if (!body) { out.textContent = "Type what you'd like first."; return; }
      copy(`BASTION feature request (v${state.version || "?"}, node ${state.node || "?"}):\n\n${body}`);
      out.textContent = "Copied — paste it to Claude. The change comes back as the next update you pull.";
    });
    return h("div", { class: "panel" },
      h("h3", {}, icon("spark"), " Request a feature"),
      h("p", { class: "muted", text: "Got an idea? Describe it, copy it, and send it to Claude. Improvements come back as updates you pull with one command — no file-copying." }),
      ta, h("div", { class: "toolbar" }, copyBtn), out);
  }

  function refreshPanel() {
    const go = h("button", { class: "btn", type: "button" }, icon("refresh"), " Refresh catalogue");
    go.addEventListener("click", () => act(go, async () => {
      openRefreshProgress(await api("POST", "/api/refresh"));
    }, "Refreshing"));
    return h("div", { class: "panel" }, h("h3", {}, icon("stack"), " Catalogue & packages"),
      h("p", { class: "muted", text: "Apps and Linux packages already install their latest version at build time. This pulls the latest template and blueprint definitions from the sources so new builds use current images too." }),
      h("div", { class: "toolbar" }, go));
  }

  // Recent activity: a plain audit trail of the actions that change or destroy
  // things (builds, power, snapshots, resets), newest first.
  function activityPanel() {
    const body = h("div", {}, loadingBar("Loading…"));
    const panel = h("div", { class: "panel" }, h("h3", {}, icon("clock"), " Recent activity"), body);
    const label = (a) => ({ build: "Built", power_on: "Powered on", power_off: "Powered off",
      testing_start: "Started testing", testing_stop: "Stopped testing", redeploy: "Rebuilt", abort: "Aborted build",
      snapshot_create: "Took a snapshot", snapshot_revert: "Reverted a snapshot", delete: "Deleted lab",
      auto_power_off: "Powered off automatically", health: "Server health changed", reshuffle: "Shuffled in new missions", livefire: "Live fire started",
      reset_os_password: "Reset a password", reset_domain_password: "Reset a domain password",
      "reset:labs": "Deleted all labs", "reset:full": "Reset everything" })[a.action] || a.action;
    (async () => {
      let items;
      try { items = (await api("GET", "/api/activity")).items; }
      catch (e) { body.replaceChildren(h("div", { class: "notice bad", text: e.message })); return; }
      if (!items || !items.length) {
        body.replaceChildren(h("p", { class: "muted", text: "Nothing yet. Builds, power changes, snapshots and resets show up here." }));
        return;
      }
      body.replaceChildren(h("ul", { class: "activity-list" }, items.map((a) =>
        h("li", { class: "activity-item" + (a.ok ? "" : " bad") },
          h("span", { class: "activity-ico" }, icon(a.ok ? "check" : "warning")),
          h("div", { class: "activity-main" },
            h("div", {}, h("b", { text: label(a) }), a.target ? h("span", { class: "muted", text: " · " + a.target }) : null),
            a.detail ? h("div", { class: "activity-detail muted small", text: a.detail }) : null),
          h("span", { class: "activity-when muted small", text: ago(a.ts) })))));
    })();
    return panel;
  }

  // System health: the node watchdog's latest read (NIC errors, memory, disk,
  // load), polled while the page is open.
  function healthPanel() {
    const body = h("div", {}, loadingBar("Checking…"));
    const panel = h("div", { class: "panel" }, h("h3", {}, icon("eye"), " System health"), body);
    const cls = (s) => s === "critical" ? "bad" : s === "warn" ? "warn" : s === "ok" ? "ok" : "unknown";
    const word = (s) => ({ ok: "All good", warn: "Needs attention", critical: "Problem detected" })[s] || "Unknown";
    const load = async () => {
      let rep;
      try { rep = await api("GET", "/api/health"); }
      catch (e) { body.replaceChildren(h("div", { class: "notice bad", text: e.message })); return; }
      body.replaceChildren(
        h("div", { class: "health-overall " + cls(rep.status) },
          h("span", { class: "health-dot " + cls(rep.status) }), h("strong", { text: word(rep.status) })),
        h("ul", { class: "health-list" }, (rep.checks || []).map((c) =>
          h("li", { class: "health-item" },
            h("span", { class: "health-dot " + cls(c.status) }),
            h("div", { class: "health-main" }, h("b", { text: c.label }), h("span", { class: "muted", text: " · " + c.value }),
              c.detail ? h("div", { class: "muted small", text: c.detail }) : null)))));
    };
    load();
    every(15000, () => { if (document.querySelector(".health-list") || document.querySelector(".panel")) load(); });
    return panel;
  }

  // Live progress for a catalogue refresh: POST starts it, then we poll
  // GET /api/refresh and show which source it's syncing until it finishes.
  function openRefreshProgress(initial) {
    const fill = h("div", { class: "rp-fill" });
    const bar = h("div", { class: "rp-bar" }, fill);
    const statusLine = h("div", { class: "rp-status" });
    const sourcesEl = h("div", { class: "rp-sources" });
    const elapsedEl = h("div", { class: "rp-elapsed muted small" });
    const btn = h("button", { class: "btn btn-build", type: "button" });
    const content = h("div", { class: "build-confirm rp-modal" },
      h("h3", {}, icon("refresh"), " Refreshing catalogue"),
      bar, statusLine, sourcesEl, elapsedEl,
      h("div", { class: "cxn-actions" }, btn));
    const m = modal(content);
    let timer = null;
    const stop = () => { if (timer) { clearInterval(timer); timer = null; } };
    btn.addEventListener("click", () => { stop(); m.close(); });

    const srcGlyph = (st) => st === "done" ? icon("check") : st === "error" ? icon("warning")
      : st === "syncing" ? h("span", { class: "rp-spin" }) : h("span", { class: "dot" });
    const fmt = (s) => s >= 60 ? `${Math.floor(s / 60)}m ${s % 60}s` : `${s}s`;

    const render = (s) => {
      const running = s.running;
      fill.classList.toggle("rp-indet", running && !s.total);
      fill.style.width = running && s.total ? Math.round((s.done / s.total) * 100) + "%" : "100%";
      fill.classList.toggle("rp-ok", !running && !s.error);
      fill.classList.toggle("rp-bad", !running && !!s.error);
      statusLine.textContent = s.message || (running ? "Working\u2026" : "Done.");
      statusLine.className = "rp-status" + (!running && s.error ? " bad" : (!running && s.finished_at ? " ok" : ""));
      elapsedEl.textContent = s.started_at ? `Elapsed ${fmt(s.elapsed || 0)}` : "";
      sourcesEl.replaceChildren(...(s.sources || []).map((src) =>
        h("div", { class: "rp-src rp-" + src.status }, h("span", { class: "rp-ico" }, srcGlyph(src.status)),
          h("span", { class: "rp-sid", text: src.id }))));
      btn.textContent = running ? "Run in background" : "Done";
    };

    render(initial);
    if (initial.running) {
      timer = setInterval(async () => {
        if (!document.body.contains(content)) { stop(); return; }  // closed via backdrop/Esc
        let s;
        try { s = await api("GET", "/api/refresh"); } catch { return; }  // transient; keep polling
        render(s);
        if (!s.running) { stop(); toast(s.error || "Catalogue updated.", s.error ? "bad" : undefined); }
      }, 1200);
    }
  }

  // A progress modal for lab deletion. The rm-range job is opaque (no sub-steps),
  // so this is an indeterminate bar with a ticking elapsed time - enough to show
  // it's genuinely working - then a clear success or failure state. Dismissing it
  // (Esc, backdrop, or "Run in background") leaves the deletion running and toasts
  // when it finishes.
  function openDeleteProgress(labId, jobId) {
    const enc2 = encodeURIComponent(labId);
    const fill = h("div", { class: "rp-fill rp-indet" });
    const statusLine = h("div", { class: "rp-status", text: `Removing every VM in ${labId} and the lab itself\u2026 this can take a minute.` });
    const elapsedEl = h("div", { class: "rp-elapsed muted small" });
    const btn = h("button", { class: "btn btn-quiet", type: "button", text: "Run in background" });
    const content = h("div", { class: "build-confirm rp-modal" },
      h("h3", {}, icon("warning"), ` Deleting ${labId}`),
      h("div", { class: "rp-bar" }, fill), statusLine, elapsedEl,
      h("div", { class: "cxn-actions" }, btn));
    const m = modal(content);
    btn.onclick = () => m.close();   // dismiss; deletion keeps running and we still toast on finish

    const t0 = Date.now();
    let settled = false;
    const fmt = (s) => s >= 60 ? `${Math.floor(s / 60)}m ${s % 60}s` : `${s}s`;
    const tick = setInterval(() => {
      if (!settled) elapsedEl.textContent = `Elapsed ${fmt(Math.round((Date.now() - t0) / 1000))}`;
    }, 1000);

    (async () => {
      const j = await waitForJob(jobId, () => true);   // poll to completion whether or not the modal is open
      settled = true; clearInterval(tick);
      const failed = !j || j.status === "error";
      const msg = (j && j.message) || (failed ? "Deletion failed." : "Lab deleted.");
      if (!document.body.contains(content)) {           // ran in the background - just confirm
        toast(msg, failed ? "bad" : undefined);
        if (!failed && location.hash.startsWith("#/labs/" + enc2)) location.hash = "#/labs";
        return;
      }
      fill.classList.remove("rp-indet");
      fill.classList.add(failed ? "rp-bad" : "rp-ok");
      fill.style.width = "100%";
      statusLine.textContent = msg;
      statusLine.className = "rp-status " + (failed ? "bad" : "ok");
      if (failed) {
        btn.textContent = "Close";                      // leave them on the lab to retry
      } else {
        btn.textContent = "Done";
        const finish = () => { m.close(); location.hash = "#/labs"; };
        btn.onclick = finish;
        setTimeout(() => { if (document.body.contains(content)) finish(); }, 1400);
      }
    })();
  }

  function dangerPanel() {
    const action = (label, phrase, level, help) => {
      const input = h("input", { type: "text", class: "danger-confirm", autocomplete: "off", spellcheck: "false",
        "aria-label": `Type ${phrase} to confirm`, placeholder: `type "${phrase}" to confirm` });
      const go = h("button", { class: "btn btn-danger", type: "button", text: label, disabled: true });
      input.addEventListener("input", () => { go.disabled = input.value.trim().toLowerCase() !== phrase; });
      go.addEventListener("click", () => act(go, async () => {
        const r = await api("POST", "/api/reset", { level, confirm: input.value.trim() });
        toast(r.message);
        input.value = ""; go.disabled = true;
        if (r.job) {
          const done = await waitForJob(r.job, () => document.body.contains(go));
          if (done && done.message) toast(done.message, done.status === "error" ? "bad" : undefined);
        }
      }, "Working - this can take a few minutes"));
      return h("div", { class: "danger-action" },
        h("div", { class: "danger-text" }, h("b", { text: label }), h("p", { class: "help", text: help })),
        h("div", { class: "inline-form" }, input, go));
    };
    return h("div", { class: "panel danger-zone" }, h("h3", {}, icon("warning", "danger-ico"), " Danger zone"),
      h("p", { class: "muted", text: "These wipe things the lab builder made on this node. They never touch Proxmox itself, the Ludus install, or any VMs you created outside the lab builder. There's no undo." }),
      action("Delete all labs", "delete all labs", "labs",
        "Destroys every lab and its VMs. Your built templates are kept, so you can rebuild labs quickly."),
      action("Reset the node", "reset everything", "full",
        "Destroys every lab and every built template - a clean slate. Templates will need building again from scratch (hours)."));
  }

  // Kick off a web update, then watch the version until the node comes back.
  async function startUpdate(btn, status, fromVersion) {
    btn.disabled = true;
    btn.replaceChildren(h("span", { class: "spinner", "aria-hidden": "true" }), "Updating...");
    status.classList.remove("bad");
    try {
      const r = await api("POST", "/api/update", {});
      status.textContent = r.message || "Update started.";
    } catch (e) {
      status.classList.add("bad");
      status.textContent = e.message;
      btn.disabled = false;
      btn.replaceChildren(icon("download"), " Update now");
      return;
    }
    // Poll /api/updates. The web service stays up serving the old version for
    // most of the run, then restarts briefly at the end. A failed poll after
    // we've been waiting means that restart; a changed version means success.
    let tries = 0, sawRestart = false;
    const maxTries = 120; // ~6 minutes at 3s
    const timer = setInterval(async () => {
      tries += 1;
      if (tries === 30 && !sawRestart) {
        status.textContent = "Still working — fetching updates and re-applying the config. This can take a few minutes.";
      }
      try {
        const now = await api("GET", "/api/updates");
        if (now && now.version && now.version !== fromVersion) {
          clearInterval(timer);
          status.textContent = `Updated to v${now.version}. Reloading...`;
          setTimeout(() => location.reload(), 1200);
          return;
        }
        if (sawRestart) {
          clearInterval(timer);
          status.textContent = `Update finished — you're on the latest version (v${(now && now.version) || fromVersion}).`;
          btn.disabled = false;
          btn.replaceChildren(icon("download"), " Update now");
          return;
        }
      } catch {
        sawRestart = true; // service is restarting as the update lands
      }
      if (tries >= maxTries) {
        clearInterval(timer);
        status.textContent = "This is taking longer than expected. Check `sudo systemctl status ludus-lab-update` on the node, then reload this page.";
        btn.disabled = false;
        btn.replaceChildren(icon("download"), " Update now");
      }
    }, 3000);
  }

  async function viewUpdates() {
    const panel = h("div", { class: "panel" }, loadingBar("Loading…"));
    shell("updates", h("div", { class: "detail" }, h("h1", {}, icon("download"), " Updates"),
      panel, healthPanel(), refreshPanel(), activityPanel(), featureRequestPanel(), state.admin ? dangerPanel() : null));
    let u;
    try { u = await api("GET", "/api/updates"); }
    catch (e) { panel.replaceChildren(h("div", { class: "notice bad", text: e.message })); return; }

    const rows = [
      h("div", { class: "detail-head" }, h("h3", { text: "This install" }),
        h("span", { class: "pill pill-SUCCESS", text: "v" + u.version })),
      h("p", { class: "muted", text: "The lab builder, catalogue and launcher running on this node." }),
    ];
    if (u.newer) {
      rows.push(h("div", { class: "notice warn" }, h("strong", { text: `Version ${u.latest} is available.` }),
        ` You're on ${u.version}.`));
    } else if (u.git && u.latest) {
      rows.push(h("div", { class: "notice ok", text: `You're on the latest version (${u.latest}).` }));
    }
    if (u.git && !state.admin) {
      rows.push(h("p", { class: "help", text: "Your admin keeps this install up to date." }));
    } else if (u.git) {
      rows.push(h("h3", { text: "Update" }));
      if (u.web_update) {
        const status = h("p", { class: "help update-status" });
        const btn = h("button", { class: "btn btn-build", type: "button" }, icon("download"), " Update now");
        btn.addEventListener("click", () => startUpdate(btn, status, u.version));
        rows.push(
          h("p", { text: "Pull the latest and re-apply it. It's safe to run any time and never touches running labs — it just updates the builder, catalogue and launcher:" }),
          h("div", { class: "toolbar" }, btn),
          status,
          h("details", { class: "cmd-fallback" },
            h("summary", { class: "help", text: "Prefer the command line?" }),
            h("p", { class: "help", text: "You can also run this on the node:" }),
            cmdLine(u.command)));
      } else {
        rows.push(
          h("p", { text: "On the node, run this — it pulls the latest and re-applies everything. It's safe to run any time and never touches running labs:" }),
          cmdLine(u.command),
          h("p", { class: "help", text: "Want a one-click \u201CUpdate now\u201D button here instead? It isn't switched on yet. Run the command above once — it re-runs setup, which enables it — and this page will show the button from then on." }));
      }
      if (u.repo) rows.push(h("p", { class: "help", text: `Updates come from ${u.repo}.` }));
    } else {
      rows.push(h("h3", { text: "Turn on one-command updates" }),
        h("p", { text: "This copy wasn't set up from Git yet, so it can't pull updates. Set it up once (the README's “Updating” section has the full walkthrough):" }),
        h("ol", { class: "steps-list" },
          h("li", {}, "Install Git: ", cmdLine("apt-get install -y git")),
          h("li", {}, "Clone the repo and run ", h("code", { text: "./setup.sh" }), " from the clone once."),
          h("li", {}, "After that, ", h("code", { text: "sudo lab-update" }), " does everything.")));
    }
    panel.replaceChildren(...rows);
  }

  // ---------------------------------------------------------------- about
  async function viewAbout() {
    const hero = h("div", { class: "panel about-hero reveal" }, loadingBar("Loading…"));
    const staleBox = h("div", {});
    const specs = h("div", { class: "spec-grid" });
    const counts = h("div", { class: "spec-grid counts-grid" });
    shell("about", h("div", { class: "detail about" },
      h("h1", {}, icon("info"), " About"),
      hero, staleBox,
      h("section", {}, h("h3", { class: "about-sub", text: "At a glance" }), counts),
      h("section", {}, h("h3", { class: "about-sub", text: "Node specifications" }), specs),
      h("p", { class: "help", text: "Node figures are read live from Proxmox, so they follow a hardware upgrade on their own — add RAM or storage and the totals here (and the bars in the top bar) update by themselves." })));

    let a;
    try { a = await api("GET", "/api/about"); }
    catch (e) { hero.replaceChildren(h("div", { class: "notice bad", text: e.message })); return; }
    const app = a.app || {}, node = a.node || {}, c = a.counts || {}, t = c.templates || {};

    if (app.stale) {
      staleBox.replaceChildren(h("div", { class: "notice warn" },
        h("div", { class: "notice-row" }, icon("refresh"),
          h("span", {}, "A newer version is on disk" + (app.disk_build ? " (build " + app.disk_build + ")" : "") +
            ", but this running server is still build " + (app.build || "?") + ". Restart the service to apply it: ",
            h("code", { text: "systemctl restart ludus-lab-web" }), "."))));
    } else {
      staleBox.replaceChildren();
    }

    hero.replaceChildren(
      h("div", { class: "about-mark" }, h("img", { src: window.LabTheme ? LabTheme.markUrl() : "/static/bastion-mark.svg", alt: "", width: "76", height: "84" })),
      h("div", { class: "about-id" },
        h("div", { class: "about-word", text: app.name || "BASTION" }),
        h("div", { class: "about-tag", text: "Cyber-range mission control for your Proxmox node" }),
        h("div", { class: "about-meta" },
          h("span", { class: "pill pill-SUCCESS", text: "v" + (app.version || "?") }),
          app.build ? h("span", { class: "about-build", text: "build " + app.build }) : null,
          h("span", { class: "about-build", text: app.channel === "git" ? "git channel" : "manual install" }))));

    const stat = (glyph, label, value, suffix) => {
      const v = h("div", { class: "count-value" }, "0");
      countUp(v, value || 0, suffix || "");
      return h("div", { class: "count-card" }, h("div", { class: "count-ico" }, icon(glyph)), v, h("div", { class: "count-label", text: label }));
    };
    counts.replaceChildren(
      stat("grid", "Labs", c.labs || 0),
      node.running_vms != null ? stat("server", "VMs running", node.running_vms) : null,
      stat("stack", "Templates ready", t.ready || 0),
      node.ram_total != null ? stat("ram", "Total memory", node.ram_total, " GB") : null);

    const spec = (glyph, label, value, sub) => (value == null || value === "") ? null :
      h("div", { class: "spec" }, h("div", { class: "spec-ico" }, icon(glyph)),
        h("div", { class: "spec-body" }, h("div", { class: "spec-label", text: label }),
          h("div", { class: "spec-value", text: String(value) }),
          sub ? h("div", { class: "spec-sub", text: sub }) : null));
    const cpu = node.cpu_model ? node.cpu_model.replace(/\((R|TM)\)/g, "").replace(/\b(CPU|Processor)\b/g, "").replace(/\s+/g, " ").trim() : null;
    const cpuSub = [node.cpu_cores ? node.cpu_cores + " threads" : null,
      node.cpu_sockets > 1 ? node.cpu_sockets + " sockets" : null,
      node.cpu_mhz ? Math.round(Number(node.cpu_mhz)) + " MHz" : null].filter(Boolean).join(" · ");
    const items = [
      spec("server", "Node", node.name),
      spec("stack", "Proxmox VE", node.pve_version ? "v" + node.pve_version : null),
      spec("chip", "Kernel", node.kernel),
      spec("cpu", "Processor", cpu, cpuSub || null),
      spec("ram", "Memory", node.ram_total != null ? node.ram_total + " GB" : null, node.ram_available != null ? node.ram_available + " GB free" : null),
      spec("disk", "VM storage", node.storage_total != null ? node.storage_total + " GB" : null,
        node.storage_pool ? `pool “${node.storage_pool}”` + (node.storage_available != null ? ` · ${node.storage_available} GB free` : "") : null),
      spec("clock", "Uptime", node.uptime ? fmtUptime(node.uptime).replace(/^up /, "") : null),
    ].filter(Boolean);
    specs.replaceChildren(...(items.length ? items
      : [h("p", { class: "muted", text: `Node monitoring is off, so detailed specs aren't available. This node is ${node.name || "unknown"}.` })]));
  }

  // ---------------------------------------------------------------- first run
  async function viewSetup() {
    clearTimers();
    let ov = {}, cat = {};
    try { ov = await api("GET", "/api/overview"); } catch { /* degrade gracefully */ }
    try { cat = await api("GET", "/api/catalog"); } catch { /* degrade gracefully */ }
    const labs = cat.labs || [];
    const svcCount = labs.filter((l) => l.kind === "service").length;
    const labCount = labs.filter((l) => l.kind !== "service").length;
    const ready = (ov.templates || {}).ready || 0;
    const cpu = ov.cpu || {}, mem = ov.memory || {};

    const finish = async (hash) => {
      try { await api("POST", "/api/setup/done", {}); } catch { /* best effort */ }
      state.firstRun = false;
      if (location.hash === (hash || "#/build")) route(); else location.hash = hash || "#/build";
    };
    const check = (ok, text) => h("div", { class: "ready-row" },
      icon(ok ? "check" : "warning", ok ? "ready-ok" : "ready-warn"), h("span", { text }));
    const startCard = (glyph, title, body, hash) => {
      const card = h("button", { class: "start-card", type: "button" },
        icon(glyph, "start-ico"),
        h("span", { class: "start-text" }, h("span", { class: "start-title", text: title }),
          h("span", { class: "start-body", text: body })));
      card.addEventListener("click", () => finish(hash));
      return card;
    };
    const nodeLine = cpu.cores
      ? `Connected to ${state.node || "your node"} — ${cpu.cores} cores, ${Math.round(mem.total || 0)} GB RAM`
      : `Connected to ${state.node || "your node"}`;

    app.replaceChildren(h("div", { class: "setup" },
      netArt(),
      h("div", { class: "auth-top" }, themeToggle()),
      h("section", { class: "setup-inner reveal" },
        h("div", { class: "auth-badge" }, brandMark(), h("span", { class: "brand-name", text: "BASTION" })),
        h("h1", { class: "setup-title", text: "You're all set up." }),
        h("p", { class: "lead", text: "Your node is connected and the catalogue is installed. Build a cyber-range lab to learn and break things safely, or stand up a home service for yourself and your family." }),
        h("div", { class: "ready" },
          check(true, nodeLine),
          check(true, `Catalogue ready — ${labCount} labs and ${svcCount} services`),
          check(ready > 0, ready > 0 ? `${ready} VM templates built and ready to use` : "Templates build the first time you need them")),
        h("div", { class: "start-cards" },
          startCard("build", "Build a lab", "Active Directory, GOAD or a segmented Linux network to practise on.", "#/build"),
          startCard("cube", "Stand up a service", "A Minecraft server, Jellyfin media library or a file share.", "#/build")),
        state.admin
          ? h("p", { class: "setup-foot" }, "Setting this up for other people? ",
              h("a", { href: "#/people", onclick: (e) => { e.preventDefault(); finish("#/people"); } }, "Create logins for family or friends"), ".")
          : null,
        h("button", { class: "btn btn-quiet setup-skip", type: "button", text: "Skip to the console",
          onclick: () => finish("#/build") }))));
  }

  // ---------------------------------------------------------------- people
  async function viewAccounts() {
    if (!state.admin) { location.hash = "#/build"; return; }
    const panel = h("div", { class: "panel" }, loadingBar("Loading…"));
    shell("people", h("div", { class: "detail" },
      h("h1", {}, icon("people"), " People"),
      h("p", { class: "muted", text: "Create a sign-in for family or friends so they can build and manage their own labs and services — without sharing your Proxmox password." }),
      panel));

    const load = async () => {
      let data;
      try { data = await api("GET", "/api/accounts"); }
      catch (e) { panel.replaceChildren(h("div", { class: "notice bad", text: e.message })); return; }

      const uname = h("input", { type: "text", id: "acc-user", autocomplete: "off", spellcheck: "false" });
      const pass = h("input", { type: "password", id: "acc-pass", autocomplete: "new-password" });
      const err = h("p", { class: "error" });
      const addBtn = h("button", { class: "btn btn-build", type: "submit", text: "Create login" });
      const form = h("form", { class: "account-new" },
        h("div", { class: "field" }, h("label", { for: "acc-user", text: "Username" }), uname,
          h("p", { class: "help", text: "Lowercase letters, digits, - and _." })),
        h("div", { class: "field" }, h("label", { for: "acc-pass", text: "Password" }), pass,
          h("p", { class: "help", text: "At least 8 characters." })),
        h("div", { class: "account-actions" }, addBtn), err);
      form.addEventListener("submit", (ev) => {
        ev.preventDefault(); err.textContent = "";
        act(addBtn, async () => {
          try {
            await api("POST", "/api/accounts", { username: uname.value.trim(), password: pass.value });
            uname.value = ""; pass.value = ""; toast("Login created."); load();
          } catch (e) { err.textContent = e.message; }
        }, "Creating");
      });

      const rows = [h("h3", { text: "Add a login" }), form, h("h3", { text: "Sign-ins you've created" })];
      if (!data.accounts.length) {
        rows.push(h("p", { class: "muted", text: "None yet. Your own Proxmox admin account always works." }));
      } else {
        rows.push(h("ul", { class: "account-list" }, data.accounts.map((a) => {
          const del = h("button", { class: "btn btn-danger btn-sm", type: "button", text: "Remove" });
          del.addEventListener("click", () => act(del, async () => {
            try { await api("DELETE", `/api/accounts/${encodeURIComponent(a.username)}`); toast(`Removed ${a.username}.`); load(); }
            catch (e) { toast(e.message, "bad"); }
          }, "Removing"));
          return h("li", { class: "account-row" },
            h("span", { class: "acc-id" }, icon("people", "acc-ico"), h("span", { class: "acc-name", text: a.username })), del);
        })));
      }
      panel.replaceChildren(...rows);
    };
    load();
  }

  enablePullToRefresh();
  // Register the service worker for a fast, offline-tolerant shell. Needs a trusted
  // cert / secure context, so this quietly no-ops until the cert is installed.
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => { navigator.serviceWorker.register("/sw.js").catch(() => { /* needs a trusted cert */ }); });
  }
  start();
})();
