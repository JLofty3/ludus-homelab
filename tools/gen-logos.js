"use strict";
/* Regenerate web/static/logos.js — the BASTION logo/icon registry.
 *
 *   node tools/gen-logos.js
 *
 * Brand marks come from tools/brand-logos.json (extracted from the npm package
 * `simple-icons`, v16 — official single-path logos with each project's brand
 * colour). The GLYPH set below is original line art for the niche security
 * tools that simple-icons doesn't carry, drawn to the same 24x24 grid so the
 * two sit together in the ice/glass HUD.
 *
 * To add or refresh a brand mark: `npm i simple-icons`, then in Node read the
 * named export (e.g. require("simple-icons").siUbuntu -> {title,hex,path}) and
 * add {title,hex:"#"+hex,path} under its key in brand-logos.json.
 */
const fs = require("fs");
const path = require("path");
const BRAND = JSON.parse(fs.readFileSync(path.join(__dirname, "brand-logos.json"), "utf8"));

// Original line glyphs. Same [tag, attrs] shape the app's icon() already draws.
// Stroke in currentColor unless a TINT is given. Recognisable, not copied art.
const GLYPH = {
  windows: [["path", { d: "M3.2 5.6l7.3-1v6.6H3.2zM11.5 4.4L20.8 3v8.2h-9.3zM3.2 12.6h7.3v6.6l-7.3-1zM11.5 12.6h9.3V21l-9.3-1.4z", fill: "currentColor", stroke: "none" }]],
  ludus: [["path", { d: "M12 2.5l9.5 9.5L12 21.5 2.5 12z" }], ["circle", { cx: 12, cy: 12, r: 2.4 }], ["path", { d: "M12 2.5v3.3M12 18.2v3.3M2.5 12h3.3M18.2 12h3.3" }]],
  router: [["rect", { x: 3, y: 13.5, width: 18, height: 6, rx: 2 }], ["path", { d: "M6.5 16.5h.01M10 16.5h.01" }], ["path", { d: "M12 13V7.5M12 7.5l-2.6-2.6M12 7.5l2.6-2.6" }]],
  wazuh: [["path", { d: "M12 3l7 2.4v5.3c0 4.3-3 7.4-7 8.6-4-1.2-7-4.3-7-8.6V5.4z" }], ["path", { d: "M8 12.2h2l1.4-3.2 1.6 6 1.1-2.8H16" }]],
  velociraptor: [["path", { d: "M5 4.5c3 2 5.2 5 6.3 9.2M12 3c.2 4-.1 8-.6 11.4M19 4.5c-3 2-5.2 5-6.3 9.2" }], ["path", { d: "M8.8 15.2a3.2 3.2 0 006.4 0" }]],
  arkime: [["path", { d: "M3.6 5h16.8l-6.4 7.2v5.8l-4 2v-7.8z" }], ["path", { d: "M8.6 5V2.8M13.4 5V2.8" }]],
  caldera: [["circle", { cx: 12, cy: 12, r: 8 }], ["path", { d: "M12 1.6v3.4M12 19v3.4M1.6 12H5M19 12h3.4" }], ["circle", { cx: 12, cy: 12, r: 2.1, fill: "currentColor", stroke: "none" }]],
  atomic: [["circle", { cx: 12, cy: 12, r: 1.9, fill: "currentColor", stroke: "none" }], ["ellipse", { cx: 12, cy: 12, rx: 10, ry: 3.9 }], ["ellipse", { cx: 12, cy: 12, rx: 10, ry: 3.9, transform: "rotate(60 12 12)" }], ["ellipse", { cx: 12, cy: 12, rx: 10, ry: 3.9, transform: "rotate(120 12 12)" }]],
  sysmon: [["rect", { x: 3, y: 4, width: 18, height: 13, rx: 2 }], ["path", { d: "M6.5 11l2.6-2.2 2 2.6 2.1-2.8 3.3 3.2" }], ["path", { d: "M9 20.5h6M12 17v3.5" }]],
  wallpaper: [["rect", { x: 3, y: 4, width: 18, height: 16, rx: 2 }], ["circle", { cx: 8.3, cy: 9, r: 1.8 }], ["path", { d: "M20.5 15.5L15.5 10.5 9 17" }]],
  dfir: [["circle", { cx: 10.5, cy: 10.5, r: 6.4 }], ["path", { d: "M19.8 19.8l-4.6-4.6" }], ["path", { d: "M7.3 10.5h2l1-2.2 1.6 4.4 1-2.2h1.6" }]],
  ghosts: [["path", { d: "M5 20.2v-8.4a7 7 0 0114 0v8.4l-2.5-2-2.3 2-2.2-2-2.2 2-2.3-2z" }], ["circle", { cx: 9.5, cy: 10.4, r: 1.05, fill: "currentColor", stroke: "none" }], ["circle", { cx: 14.5, cy: 10.4, r: 1.05, fill: "currentColor", stroke: "none" }]],
  badblood: [["path", { d: "M12 2.8c3 4 5 6.6 5 9.1a5 5 0 01-10 0c0-2.5 2-5.1 5-9.1z" }], ["circle", { cx: 12, cy: 12.2, r: 1, fill: "currentColor", stroke: "none" }], ["path", { d: "M12 12.2l-2.4 2.1M12 12.2l2.7 1.2" }]],
  sigma: [["path", { d: "M17.5 4.5H6.5l6 7.5-6 7.5h11" }]],
  hayabusa: [["path", { d: "M21 5c-6.5-.3-11 2.6-13.6 8.8M7.4 13.8L4 19M7.4 13.8l5.2-.6" }], ["path", { d: "M21 5l-3.3 1.1" }]],
  chainsaw: [["rect", { x: 2.8, y: 9, width: 7.4, height: 6, rx: 3 }], ["rect", { x: 9.8, y: 9, width: 7.4, height: 6, rx: 3 }], ["path", { d: "M17.2 12h3.6" }]],
  minecraft: [["rect", { x: 4, y: 4, width: 16, height: 16, rx: 1 }], ["path", { d: "M8.2 8.2h3v3h-3zM12.8 8.2h3v3h-3zM10.5 11.6h3v2.1h-3zM8.6 13.7h2.2v2.8H8.6zM13.2 13.7h2.2v2.8h-2.2z", fill: "currentColor", stroke: "none" }]],
  samba: [["path", { d: "M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2z" }], ["path", { d: "M9 14.2h6" }], ["circle", { cx: 9, cy: 14.2, r: 1.25, fill: "currentColor", stroke: "none" }], ["circle", { cx: 15, cy: 14.2, r: 1.25, fill: "currentColor", stroke: "none" }]],
  attack: [["rect", { x: 3, y: 4, width: 18, height: 16, rx: 1.5 }], ["path", { d: "M9 4v16M15 4v16M3 9.3h18M3 14.7h18" }], ["rect", { x: 9, y: 9.3, width: 6, height: 5.4, fill: "currentColor", stroke: "none" }]],
};

// Brand-ish tints for the few glyphs that read best in their own colour.
const TINT = {
  windows: "#4cc2ff", minecraft: "#6ab04c", ghosts: "#bcd9f5",
  caldera: "#ff6b57", atomic: "#ff7a7a", badblood: "#ff5c6c",
  wazuh: "#3aa0ff", velociraptor: "#36c6c0", sigma: "#f0a63c",
};

const banner = `"use strict";
/* BASTION logo + icon registry.
   BRAND marks are official logos from simple-icons v16 (24x24), rendered in
   each project's own brand colour. GLYPH marks are original line drawings on
   the same 24x24 grid, made to sit cohesively in the ice/glass HUD.
   Generated file - do not hand-edit; regenerate from tools/gen-logos.js. */
`;

const body = `window.BASTION_LOGOS = {
  BRAND: ${JSON.stringify(BRAND)},
  GLYPH: ${JSON.stringify(GLYPH)},
  TINT: ${JSON.stringify(TINT)}
};
`;

const out = path.join(__dirname, "..", "web", "static", "logos.js");
fs.writeFileSync(out, banner + body);
console.log("wrote", out, fs.statSync(out).size, "bytes;",
  Object.keys(BRAND).length, "brand +", Object.keys(GLYPH).length, "glyphs");
