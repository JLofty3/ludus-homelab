#!/usr/bin/env node
/*
 * Frontend smoke test: loads the SPA with a fully stubbed /api and walks the key
 * views, failing if any throws a page error. Catches the class of bug that only
 * shows in a browser (undefined reads, bad DOM, the nested-SVG sizing quirk).
 *
 * Needs the static files served at BASE_URL (tests/run.sh starts one) and
 * Playwright with Chrome. Exits non-zero on any page error or missing view.
 */
const PW = process.env.PLAYWRIGHT_PATH || "/opt/npm-tools/node_modules/playwright";
const BASE = process.env.BASE_URL || "http://localhost:8799";
const { chromium } = require(PW);

const SESSION = { user: "JL", node: "jloftus", version: "1.30.1", admin: true, first_run: false };
const OV = { node: "jloftus", memory: { total: 64, available: 14 }, templates: { ready: 7 },
  storage: { total: 930, available: 620 }, cpu: { cores: 16 }, monitoring: true, labs: 1, update: { available: true, latest: "9.9.9" } };
const LABS = { labs: [{ id: "lab", name: "", state: "SUCCESS", state_label: "Deployed", number: 1, vms: 6, on: true, vms_on: 6, last: "2026-12-17T22:00:00Z" }], memory: { total: 64, available: 14 } };
const TEMPLATES = { templates: [{ template: "win2022-server-x64-template", label: "Windows Server 2022", state: "ready", rebuildable: true }, { template: "debian-12-x64-server-template", label: "Debian 12", state: "not built", rebuildable: true }], available: [] };
const mkvm = (n, ip, fam, dc, dom) => ({ name: n, ip, on: true, router: n.includes("router"), family: fam, is_dc: !!dc,
  os: fam === "windows" ? (dc ? "Windows Server 2022" : "Windows 11") : "Debian 12", domain: dom || null,
  default_account: fam === "windows" ? "localuser" : "debian", can_reset: !n.includes("router"), id: 100 + n.length });
const DETAIL = { id: "lab", name: "", number: 1, state: "SUCCESS", state_label: "Deployed", testing: false, monitoring: true,
  tools: [{ label: "CALDERA", ip: "10.1.50.15", url: "http://10.1.50.15:8888", username: "admin", password: "ADMIN123" }],
  vms: [mkvm("lab-router-debian13-x64", "10.1.50.254", "debian"), mkvm("lab-dc01", "10.1.10.10", "windows", true, "darkmatter.hq"),
    mkvm("lab-ws01", "10.1.10.11", "windows", false, "darkmatter.hq"), mkvm("lab-ghosts", "10.1.50.13", "debian")] };
Object.assign(DETAIL, { can_save: true, missions: { done: 1, total: 2, score: 50, max: 150 },
  power: { off_at: "23:30", idle_hours: 0, can_idle: true, timezone: "Europe/London", clock: "23:20", next: { when: "23:30", why: "daily power-off", soon: true }, in_use: "", skipping: false },
  check: { running: null, error: "", report: { ts: Date.now() / 1000 - 90, took: 9, passed: 1, failed: 1, unknown: 1, total: 3, status: "fail", results: [
    { group: "Domain", label: "People and departments", status: "fail", detail: "0 of 25 people in 0 of 5 departments", fix: "Press Rebuild." },
    { group: "Machines", label: "Inside ws01", status: "unknown", detail: "Couldn't check 2 agents.", fix: "" },
    { group: "Machines", label: "dc01", status: "ok", detail: "Up and answering", fix: "" }] } } });
const mission = (id, title, extra) => Object.assign({ id, track: "Attack the domain", title, points: 100, brief: "Find it.", kind: "answer", placeholder: "Username", hints: [], hints_left: 1,
  worth: 100, hint_cost: 20, can_reveal: false, solved: false, revealed: false, earned: 0, answer: null, learn: null }, extra);
const MISSIONS = { lab: "lab", broken: [], score: 50, max: 150, done: 1, total: 2, difficulty: "medium", debrief: [{ title: "Kerberoasting", what: "x", detect: "4769", fix: "gMSA", attack: "T1558.003" }], livefire: { available: true, on: false, window: 4, status: "off", detections: {} }, board: [{ user: "JL", score: 50, done: 1 }, { user: "sam", score: 20, done: 1 }],
  missions: [mission("crowd", "Count the crowd", { solved: true, earned: 50, answer: "5", learn: "T1087.002" }), mission("odd-one", "The odd one out")] };
const SOLVED = { ...MISSIONS, score: 150, done: 2, correct: true, note: "", missions: [MISSIONS.missions[0], mission("odd-one", "The odd one out", { solved: true, earned: 100, answer: "svc-sql" })] };
const PRESETS = { presets: [{ id: "ab12", name: "Friday lab", blueprint: "soc-lab", options: {}, addons: [], dfir_template: "", ram_profile: "standard", ask: [], by: "JL", ts: 0 }] };
const ALERTS = { kind: "", server: "https://ntfy.sh", topic: "", webhook_set: false, events: { builds: true, power: true, health: true }, last: null, suggest: "bastion-abc123" };
const ABOUT = { app: { name: "BASTION", version: "1.30.1", build: "abc1234", channel: "git" },
  node: { name: "jloftus", pve_version: "9.3.1", kernel: "Linux 7.0", cpu_model: "Intel Core Ultra 9 285", cpu_cores: 24,
    cpu_sockets: 1, cpu_mhz: 5400, ram_total: 62.2, ram_available: 12.4, storage_pool: "local", storage_total: 929.5,
    storage_available: 590.7, uptime: "8d 21h", running_vms: 9 }, counts: { labs: 1, templates: { ready: 7 } } };
ABOUT.app.stale = true; ABOUT.app.disk_build = "def5678";  // exercise the version-drift banner
const UPDATES = { git: true, version: "1.30.1", latest: "1.30.1", newer: false, repo: "JLofty3/ludus-homelab", command: "git pull", web_update: false };
const REFRESH = { running: false, phase: "idle", started_at: 0, finished_at: 0, error: null, sources: [], total: 0, done: 0, elapsed: 0, message: "" };
const ACTIVITY = { items: [
  { ts: Date.now() / 1000 - 30, user: "JL", action: "build", target: "lab", ok: true, detail: "Build started for lab." },
  { ts: Date.now() / 1000 - 600, user: "JL", action: "power_off", target: "lab", ok: false, detail: "ludus power off failed" }] };
const HEALTH = { status: "warn", ts: Date.now() / 1000, checks: [
  { key: "nic", label: "Network", status: "warn", value: "3 new errors", detail: "nic0 reported 3 new error/drop events — check the NIC (e1000e hang?)." },
  { key: "mem", label: "Memory", status: "ok", value: "22% free", detail: "Plenty of memory free." },
  { key: "disk", label: "Disk", status: "ok", value: "67% free", detail: "Root filesystem has room." },
  { key: "load", label: "CPU load", status: "ok", value: "0.30× cores", detail: "Load is healthy." }] };
const CATALOG = { labs: [{ blueprint: "soc-lab", title: "SOC Lab", blurb: "Blue-team detection range", kind: "lab", known: true, fields: [], note: null, single: false }], addons: [], apps: [], dfir_field: null,
  difficulties: [{ key: "easy", label: "Easy", blurb: "Gentle." }, { key: "medium", label: "Medium", blurb: "Wider." }, { key: "hard", label: "Hard", blurb: "Advanced." }, { key: "expert", label: "Expert", blurb: "Brutal." }], default_difficulty: "medium" };
const pvm = (h2, ip, os, ram, oct, tags) => ({ name: h2, hostname: h2, ip, os, ram, octet: oct, tags: tags || [] });
// Deliberately over-committed (needs 58, only 14 free) so the capacity meter goes red.
const PLAN = { firewall: "segmented", router_ram: 2,
  lanes: [{ label: "Domain", vlan: 10, tools: false, vms: [pvm("dc01", "10.1.10.10", "Windows Server 2022", 6, 10, ["dc"]), pvm("ws01", "10.1.10.11", "Windows 11", 6, 11, [])] },
    { label: "Tools", vlan: 50, tools: true, vms: [pvm("ghosts", "10.1.50.13", "Debian 12", 6, 13, ["ghosts"])] }],
  ram: 58, memory: { total: 62.2, available: 14 }, ram_standard: 58, ram_lean: 40, ram_profile: "standard",
  templates: [{ label: "Windows Server 2022", state: "ready" }, { label: "Debian 12", state: "ready" }],
  estimate: { total: "45 min", templates: "", deploy: "45 min" }, domains: ["darkmatter.hq"], timezone: "Europe/London", has_missions: true, difficulty: "medium",
  warnings: [], missing_templates: [], missing_roles: [], suggested_id: "soc-lab", existing_ids: [], default_name: "SOC Lab", addons: [], addon_na: [] };

const fails = [];
async function step(name, page, fn) {
  const before = page.__errs.length;
  try { await fn(); } catch (e) { fails.push(`${name}: threw ${e.message}`); return; }
  const neu = page.__errs.slice(before);
  if (neu.length) fails.push(`${name}: page error(s): ${neu.join(" | ")}`);
  else console.log(`  ok  ${name}`);
}

(async () => {
  const b = await chromium.launch({ channel: "chrome", args: ["--no-sandbox"] });
  const ctx = await b.newContext({ viewport: { width: 1200, height: 1000 }, colorScheme: "dark" });
  const p = await ctx.newPage();
  p.__errs = [];
  p.on("pageerror", (e) => p.__errs.push(e.message));
  let apiDown = false;   // flip to simulate the node going unreachable
  await p.route("**/api/**", (r) => {
    if (apiDown) return r.abort();   // transport failure -> api() throws -> connection monitor trips
    const u = r.request().url(); let body = {};
    if (u.includes("/api/session")) body = SESSION;
    else if (u.includes("/api/overview")) body = OV;
    else if (u.includes("/api/about")) body = ABOUT;
    else if (u.includes("/api/updates")) body = UPDATES;
    else if (u.includes("/api/catalog")) body = CATALOG;
    else if (u.match(/\/api\/plan/)) body = PLAN;
    else if (u.includes("/api/activity")) body = ACTIVITY;
    else if (u.includes("/api/health")) body = HEALTH;
    else if (u.match(/\/api\/refresh/)) body = REFRESH;
    else if (u.includes("/api/missions")) body = { labs: [{ id: "lab", name: "", ready: true, done: 1, total: 2, score: 50, max: 150 }] };
    else if (u.match(/\/missions$/)) body = r.request().method() === "POST" ? SOLVED : MISSIONS;
    else if (u.match(/\/(power|check)$/)) body = { message: "Saved." };
    else if (u.includes("/api/presets")) body = r.request().method() === "POST" ? { message: "Saved." } : PRESETS;
    else if (u.includes("/api/alerts")) body = r.request().method() === "POST" ? { message: "Saved." } : ALERTS;
    else if (u.match(/\/stats/)) body = { enabled: true, vms: DETAIL.vms.map((v, i) => ({ id: 100 + i, name: v.name, on: true, status: "running", metrics: false })), metrics_error: null };
    else if (u.match(/\/log/)) body = { text: "" };
    else if (u.match(/\/api\/jobs\//)) body = { status: "done", message: "Range lab removed." };
    else if (u.match(/\/api\/templates\/log/)) body = { text: "" };
    else if (u.includes("/api/templates")) body = TEMPLATES;
    else if (u.match(/\/api\/labs\/[^/]+\/action/)) body = { message: "Deleting the lab.", job: "jdel" };
    else if (u.match(/\/api\/labs\/[^/]+$/)) body = DETAIL;
    else if (u.includes("/api/labs")) body = LABS;
    return r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
  });

  await step("labs list + detail (table)", p, async () => {
    await p.goto(`${BASE}/static/index.html#/labs/lab`, { waitUntil: "networkidle" });
    await p.waitForSelector(".vm-panel", { timeout: 5000 });
  });
  await step("per-lab power toggle on the list", p, async () => {
    await p.waitForSelector(".lab-row .lab-power.is-on");   // built + powered-on lab shows an on toggle
    await p.click(".lab-row .lab-power");                   // one-tap toggle; must not navigate into the lab
    await p.waitForTimeout(200);
    if (!/#\/labs\/lab$/.test(p.url())) throw new Error(`power toggle changed the route to ${p.url()}`);
  });
  await step("toggle to network map", p, async () => {
    await p.click('.vm-viewtoggle label:has-text("Map")');
    await p.waitForTimeout(1500);
    await p.waitForSelector(".netmap", { timeout: 5000 });
  });
  await step("open connect modal", p, async () => {
    await p.click('.vm-viewtoggle label:has-text("Table")');
    await p.click('tr:has-text("lab-dc01") button:has-text("Connect")');
    await p.waitForSelector(".cxn-modal", { timeout: 5000 });
    if (!(await p.$('.cxn-modal button:has-text("Console")'))) throw new Error("Console button missing from connect modal");
    await p.keyboard.press("Escape");
  });
  await step("delete lab progress modal", p, async () => {
    await p.goto(`${BASE}/static/index.html#/labs/lab`, { waitUntil: "networkidle" });
    await p.waitForSelector(".vm-panel", { timeout: 5000 });
    await p.locator('button:has-text("Delete lab")').first().click();   // toolbar button -> confirm panel
    await p.waitForSelector("#del-confirm", { timeout: 5000 });
    await p.fill("#del-confirm", "lab");
    await p.click('.inline-form button:has-text("Delete lab")');        // confirm
    await p.waitForSelector(".rp-modal", { timeout: 5000 });             // the deletion loading screen
    await p.waitForSelector(".rp-fill.rp-ok", { timeout: 8000 });        // job completes -> success state
    await p.waitForSelector(".modal-backdrop", { state: "detached", timeout: 5000 });   // auto-closes
  });
  await step("lab check, power-off warning and preset button", p, async () => {
    await p.goto(`${BASE}/static/index.html#/labs/lab`, { waitUntil: "networkidle" });
    await p.waitForSelector(".check-head.bad", { timeout: 5000 });
    if ((await p.locator(".check-item.fail").count()) !== 1) throw new Error("the failed check isn't shown");
    await p.click(".check-more summary");
    await p.waitForSelector(".check-item.ok >> visible=true", { timeout: 3000 });
    await p.waitForSelector('.off-soon button:has-text("Keep it on")', { timeout: 3000 });
    await p.click('button:has-text("Save as preset")');
    await p.fill("#preset-name", "Mine"); await p.click('.modal-dialog button:has-text("Save preset")');
    await p.waitForSelector(".modal-backdrop", { state: "detached", timeout: 3000 });
  });
  await step("missions: answer one, plus reshuffle/debrief/live-fire controls", p, async () => {
    await p.goto(`${BASE}/static/index.html#/missions`, { waitUntil: "networkidle" });
    await p.waitForSelector('.mission-actions button:has-text("New missions")', { timeout: 5000 });
    if (!(await p.$('.livefire-wrap button'))) throw new Error("live-fire control missing for admin");
    await p.click(".debrief summary");
    await p.waitForSelector(".debrief-list li", { timeout: 3000 });
    await p.fill("#m-odd-one", "svc-sql"); await p.click(".mission-answer button");
    await p.waitForSelector(".mission.just-solved", { timeout: 5000 });
    if ((await p.locator(".mission-board li").count()) !== 2) throw new Error("scoreboard missing");
  });
  await step("preset opens the build summary", p, async () => {
    await p.goto(`${BASE}/static/index.html#/build`, { waitUntil: "networkidle" });
    await p.click(".preset-main");
    await p.waitForSelector(".build-confirm .cfm-grid", { timeout: 5000 });
    await p.keyboard.press("Escape");
  });
  await step("phone alerts panel", p, async () => {
    await p.goto(`${BASE}/static/index.html#/connect`, { waitUntil: "networkidle" });
    await p.click('.alerts label:has-text("ntfy app")');
    if ((await p.inputValue("#al-topic")) !== "bastion-abc123") throw new Error("no topic suggested");
    await p.click('.alerts label:has-text("Discord")'); await p.waitForSelector("#al-hook", { timeout: 3000 });
  });
  await step("update-available badge in the nav", p, async () => {
    await p.goto(`${BASE}/static/index.html#/labs/lab`, { waitUntil: "networkidle" });
    await p.waitForSelector("#nav-updates .update-badge", { timeout: 5000 });
  });
  await step("about view + version-drift banner", p, async () => {
    await p.goto(`${BASE}/static/index.html#/about`, { waitUntil: "networkidle" });
    await p.waitForSelector(".about-sub", { timeout: 5000 });
    await p.waitForSelector(".notice.warn", { timeout: 5000 });  // stale banner
  });
  await step("updates view + refresh progress modal", p, async () => {
    await p.goto(`${BASE}/static/index.html#/updates`, { waitUntil: "networkidle" });
    await p.waitForSelector('button:has-text("Refresh catalogue")', { timeout: 5000 });
    await p.waitForSelector(".health-list", { timeout: 5000 });     // health panel rendered
    await p.waitForSelector(".activity-list", { timeout: 5000 });   // activity panel rendered
    await p.click('button:has-text("Refresh catalogue")');
    await p.waitForSelector(".rp-modal", { timeout: 5000 });
    await p.keyboard.press("Escape");
    await p.waitForSelector(".modal-backdrop", { state: "detached", timeout: 5000 });
  });
  await step("build flow + confirm dialog + capacity meter", p, async () => {
    await p.goto(`${BASE}/static/index.html#/build`, { waitUntil: "networkidle" });
    await p.waitForSelector(".plan", { timeout: 6000 });
    // by selector, not by handle: the footer is redrawn when a fresh plan arrives
    await p.click('button:has-text("Build lab"):not([disabled])', { timeout: 6000 });
    await p.waitForSelector(".cfm-cap", { timeout: 6000 });
    // the stub over-commits the node, so the meter must flag it red
    const over = await p.$(".cap-fill.cap-bad");
    if (!over) throw new Error("capacity meter did not flag over-commit");
    await p.keyboard.press("Escape");   // close the confirm dialog for the next step
    await p.waitForSelector(".modal-backdrop", { state: "detached", timeout: 5000 });
  });
  await step("modal focus-trap + restore focus", p, async () => {
    await p.goto(`${BASE}/static/index.html#/labs/lab`, { waitUntil: "networkidle" });
    await p.waitForSelector(".vm-panel", { timeout: 5000 });
    await p.click('tr:has-text("lab-dc01") button:has-text("Connect")');
    await p.waitForSelector(".cxn-modal", { timeout: 5000 });
    await p.waitForTimeout(150);   // let the rAF focus land
    const inModal = await p.evaluate(() => !!(document.activeElement && document.activeElement.closest(".modal-dialog")));
    await p.keyboard.press("Escape");   // always clean up, even if a check fails
    await p.waitForSelector(".modal-backdrop", { state: "detached", timeout: 5000 });
    const restored = await p.evaluate(() => !!(document.activeElement && /Connect/.test(document.activeElement.textContent || "")));
    if (!inModal) throw new Error("focus not inside the modal on open");
    if (!restored) throw new Error("focus not restored to the trigger after close");
  });
  await step("keyboard shortcuts (g-nav + help)", p, async () => {
    await p.goto(`${BASE}/static/index.html#/labs`, { waitUntil: "networkidle" });
    await p.waitForSelector(".topbar", { timeout: 5000 });
    await p.locator("body").click();   // ensure focus is on the page, not an input
    await p.keyboard.press("g");
    await p.keyboard.press("a");
    await p.waitForFunction(() => location.hash === "#/about", null, { timeout: 3000 });
    await p.keyboard.press("Shift+Slash");   // "?"
    await p.waitForSelector(".sc-help", { timeout: 3000 });
    await p.keyboard.press("Escape");
    await p.waitForSelector(".modal-backdrop", { state: "detached", timeout: 5000 });
  });
  await step("connection banner on outage + recovery", p, async () => {
    await p.goto(`${BASE}/static/index.html#/labs`, { waitUntil: "networkidle" });
    apiDown = true;
    // drive api() calls via view switches so the monitor trips (debounced at 2 fails)
    for (const v of ["#/about", "#/updates", "#/labs", "#/about"]) {
      await p.evaluate((hash) => { location.hash = hash; }, v);
      await p.waitForTimeout(300);
    }
    await p.waitForSelector(".conn-banner.down", { timeout: 6000 });
    apiDown = false;
    await p.evaluate(() => { location.hash = "#/updates"; });
    await p.waitForSelector(".conn-banner.up", { timeout: 6000 });
  });

  await step("accent picker recolours everything + resets", p, async () => {
    await p.goto(`${BASE}/static/index.html#/labs/lab`, { waitUntil: "networkidle" });
    await p.waitForSelector(".accent-btn", { timeout: 5000 });
    // Any CSS variable still holding a visibly blue colour is something the accent missed.
    const read = () => p.evaluate(() => {
      const cs = getComputedStyle(document.documentElement), blue = [];
      const names = new Set();
      for (const sheet of document.styleSheets) for (const r of sheet.cssRules)
        for (const d of [r, ...(r.cssRules || [])]) if (d.style) for (const n of d.style) if (n.startsWith("--")) names.add(n);
      for (const n of names) for (const m of cs.getPropertyValue(n).matchAll(/#([0-9a-f]{6})\b|rgba?\((\d+)[\s,]+(\d+)[\s,]+(\d+)/gi)) {
        const [r, g, b] = m[1] ? [0, 2, 4].map((i) => parseInt(m[1].slice(i, i + 2), 16)) : [+m[2], +m[3], +m[4]];
        if (b > r + 8 && b >= g) blue.push(n);
      }
      return { blue: [...new Set(blue)], vars: names.size, accent: cs.getPropertyValue("--accent").trim(), bg: cs.getPropertyValue("--bg").trim(),
        logo: document.querySelector(".brand-logo").getAttribute("src").slice(0, 5) };
    });
    const pick = async (key) => { await p.click(".accent-btn"); await p.click(`.swatch[data-key="${key}"]`); };
    const before = await read();
    if (!before.blue.includes("--bg")) throw new Error("blue detector is broken: it should flag the default look");
    await pick("crimson");
    await p.waitForFunction(() => document.querySelector(".brand-logo").getAttribute("src").startsWith("data:"), null, { timeout: 3000 });
    const red = await read();
    const left = red.blue.filter((n) => n !== "--cable-attack");   // pink next to a red accent, on purpose
    if (left.length) throw new Error("still blue under crimson: " + left.join(", "));
    await p.reload({ waitUntil: "networkidle" });
    if ((await read()).accent !== red.accent) throw new Error("accent did not survive a reload");
    await pick("ice");
    const after = await read();
    if (JSON.stringify(after) !== JSON.stringify(before)) throw new Error("picking Ice did not restore the original look");
  });
  await step("connect: QR code renders", p, async () => {
    await p.goto(`${BASE}/static/index.html#/connect`, { waitUntil: "networkidle" });
    await p.waitForSelector(".qr-panel");
    const modules = await p.locator(".qr-panel svg.qr path").count();
    if (modules < 1) throw new Error("QR code did not render (qr.js not loaded?)");
    const size = await p.evaluate(() => { const m = window.qrMatrix && window.qrMatrix("https://example.test/"); return m ? m.size : 0; });
    if (size < 21) throw new Error(`qrMatrix returned an invalid size: ${size}`);
  });

  await step("phone bottom tab bar + More sheet", p, async () => {
    await p.setViewportSize({ width: 390, height: 844 });
    await p.goto(`${BASE}/static/index.html#/labs`, { waitUntil: "networkidle" });
    await p.waitForSelector(".botnav");
    const tabs = await p.locator(".botnav-tab").count();
    if (tabs !== 5) throw new Error(`expected 5 bottom tabs, got ${tabs}`);
    if (await p.locator("header .nav").isVisible()) throw new Error("top nav strip should be hidden at phone width");
    const active = await p.locator(".botnav-tab[aria-current=page] .botnav-label").innerText();
    if (active !== "Labs") throw new Error(`active bottom tab is "${active}", expected "Labs"`);
    await p.click("#botnav-more");
    await p.waitForSelector(".more-sheet");
    if (await p.locator(".sheet-row").count() < 3) throw new Error("More sheet has too few rows");
    await p.keyboard.press("Escape");
    await p.waitForSelector(".more-sheet", { state: "detached" });
    await p.setViewportSize({ width: 1280, height: 900 });
  });

  await step("phone width: nothing wider than the screen", p, async () => {
    for (const width of [320, 360, 402]) {
      await p.setViewportSize({ width, height: 860 });
      for (const v of ["labs/lab", "missions", "build", "connect", "templates", "updates", "about"]) {
        await p.goto(`${BASE}/static/index.html#/${v}`, { waitUntil: "networkidle" });
        await p.waitForTimeout(300);
        const w = await p.evaluate(() => document.documentElement.scrollWidth);
        if (w > width) throw new Error(`#/${v} is ${w}px wide on a ${width}px phone`);
      }
      await p.click(".accent-btn");
      const box = await p.locator(".accent-pop").boundingBox();
      if (box.x < 0 || box.x + box.width > width) throw new Error(`colour picker runs off a ${width}px screen`);
      await p.keyboard.press("Escape");
    }
    // landscape phone: still no horizontal overflow, bottom bar present
    await p.setViewportSize({ width: 740, height: 360 });
    await p.goto(`${BASE}/static/index.html#/labs/lab`, { waitUntil: "networkidle" });
    await p.waitForTimeout(300);
    const lw = await p.evaluate(() => document.documentElement.scrollWidth);
    if (lw > 740) throw new Error(`landscape phone overflows: ${lw}px`);
    await p.setViewportSize({ width: 1280, height: 900 });
  });

  await b.close();
  if (fails.length) { console.log("\nFAIL:\n  " + fails.join("\n  ")); process.exit(1); }
  console.log("\nPASS");
})().catch((e) => { console.error("harness error:", e.message); process.exit(1); });
