/* BASTION service worker.
 *
 * Gives the installed app a fast, resilient shell: static files are served
 * network-first (always fresh when the node is reachable - important because the
 * app updates often), falling back to a cached copy when you're offline or your
 * phone's signal drops. API calls are never touched - they always go to the
 * network and never get cached, so you never act on stale lab state.
 *
 * Note: a service worker needs a secure context, so registration only succeeds
 * once the node's certificate is trusted (or the app is installed). Until then the
 * app works exactly as before, just without the offline shell.
 */
const CACHE = "bastion-shell-v1";
const SHELL = [
  "/", "/static/index.html", "/static/app.js", "/static/qr.js", "/static/logos.js",
  "/static/theme.js", "/static/bg.js", "/static/style.css", "/static/manifest.webmanifest",
];

self.addEventListener("install", (e) => {
  self.skipWaiting();
  e.waitUntil(caches.open(CACHE).then((c) => Promise.allSettled(SHELL.map((u) => c.add(u)))));
});

self.addEventListener("activate", (e) => {
  e.waitUntil((async () => {
    const names = await caches.keys();
    await Promise.all(names.filter((n) => n !== CACHE).map((n) => caches.delete(n)));
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;                         // never cache writes
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;          // only our own origin
  // Live, never cached: the API, the cert download, and the worker itself.
  if (url.pathname.startsWith("/api/") || url.pathname === "/ca.crt" || url.pathname === "/sw.js") return;

  e.respondWith((async () => {
    try {
      const res = await fetch(req);
      if (res && res.ok && res.type === "basic") {
        const copy = res.clone();
        caches.open(CACHE).then((c) => c.put(req, copy)).catch(() => {});
      }
      return res;
    } catch (err) {
      const cached = await caches.match(req);
      if (cached) return cached;
      if (req.mode === "navigate") {                        // offline SPA navigation -> cached shell
        const shell = (await caches.match("/")) || (await caches.match("/static/index.html"));
        if (shell) return shell;
      }
      throw err;
    }
  })());
});
