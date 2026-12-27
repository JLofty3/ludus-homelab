#!/usr/bin/env python3
"""Integration smoke test: boots the real server (plain HTTP) with a stubbed Ludus
and exercises the HTTP layer end to end. Guards the regressions we actually hit:
the unread-body/keep-alive handling, auth + same-origin checks, and the catalogue
refresh state machine. No Ludus, Proxmox or network required.

Exits non-zero on the first failure so tests/run.sh can gate on it.
"""
import http.client
import json
import os
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PORT = int(os.environ.get("SMOKE_PORT", "8907"))
os.environ["LAB_WEB_PLAIN_HTTP"] = "1"
os.environ["LAB_WEB_PORT"] = str(PORT)
os.environ["LAB_WEB_BIND"] = "127.0.0.1"
sys.path.insert(0, os.path.join(ROOT, "lib"))
sys.path.insert(0, os.path.join(ROOT, "web"))

import labcore as core          # noqa: E402

# --- stub Ludus so nothing touches the network ----------------------------------
_SOURCES = [{"sourceID": "ludus-source-bsl"}, {"sourceID": "GOAD"}]
# Installed templates as {name: built?}. Stateful so a rebuild's rm -> build path is
# really exercised: rm drops the name, build re-adds it as not-yet-built.
_TEMPLATES = {"win2025-server-x64-tpm-template": True}


def _fake_json(*args, **kwargs):
    head = list(args[:2])
    if head == ["source", "list"]:
        return list(_SOURCES)
    if head == ["templates", "list"]:
        return [{"name": n, "built": b} for n, b in _TEMPLATES.items()]
    return []


def _arg_after(args, flag):
    a = list(args)
    i = a.index(flag) if flag in a else -1
    return a[i + 1] if 0 <= i < len(a) - 1 else ""


def _fake_run(args, timeout=900):
    head = list(args[:2])
    if head == ["templates", "rm"]:
        for n in _arg_after(args, "-n").split(","):
            _TEMPLATES.pop(n.strip(), None)
    elif head == ["templates", "build"]:
        for n in _arg_after(args, "-n").split(","):
            if n.strip():
                _TEMPLATES[n.strip()] = False   # queued, not built yet
    class P:
        returncode = 0
        stdout = "{}"
        stderr = ""
    return P()


core.ludus_json = _fake_json
core.run = _fake_run
core.check_connection = lambda: None

import server  # noqa: E402

# keep the audit log in a writable temp file (the real path isn't writable in CI)
_HOME = tempfile.mkdtemp()
for _name in ("LABS", "PRESETS", "ALERTS"):
    setattr(server, _name, server.ops.Store(os.path.join(_HOME, _name.lower() + ".json")))
server.ACTIVITY_FILE = os.path.join("/tmp", f"smoke-activity-{os.getpid()}.jsonl")
try:
    os.unlink(server.ACTIVITY_FILE)
except OSError:
    pass

FAILS = []


def check(name, cond):
    print(f"  {'ok ' if cond else 'FAIL'} {name}")
    if not cond:
        FAILS.append(name)


def main():
    token = server.new_session("tester", True)
    threading.Thread(target=server.main, daemon=True).start()
    time.sleep(1.0)
    auth = {"X-Lab-Request": "1", "Cookie": f"{server.COOKIE}={token}"}

    def call(method, path, headers, body=None):
        c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
        try:
            c.request(method, path, body=body, headers=headers)
            r = c.getresponse()
            data = r.read()
            return r.status, data
        finally:
            c.close()

    # 1) auth: session needs a cookie
    st, body = call("GET", "/api/session", auth)
    check("GET /api/session authenticated -> 200", st == 200 and b"tester" in body)
    st, _ = call("GET", "/api/session", {"X-Lab-Request": "1"})
    check("GET /api/session without cookie -> 401", st == 401)

    # 2) same-origin: a POST without the X-Lab-Request header is blocked
    st, _ = call("POST", "/api/refresh", {"Cookie": f"{server.COOKIE}={token}"})
    check("POST without X-Lab-Request -> 403", st == 403)

    # 3) unknown API path -> 404 (not a hang / not a 500)
    st, _ = call("GET", "/api/does-not-exist", auth)
    check("GET unknown /api path -> 404", st == 404)

    # 4) RST regression guard: a POST whose body the handler ignores must still
    #    get a clean 200 (the server has to drain the unread body).
    st, body = call("POST", "/api/refresh", {**auth, "Content-Type": "application/json"}, body=b'{}')
    check("POST /api/refresh with ignored body -> 200", st == 200)
    st, body = call("POST", "/api/refresh", {**auth, "Content-Type": "application/json"}, body=b'{"x":"' + b"y" * 4000 + b'"}')
    check("POST /api/refresh with large ignored body -> 200", st == 200)

    # 5) refresh state machine: POST starts it, GET reports progress to completion
    deadline = time.time() + 15
    final = None
    while time.time() < deadline:
        st, body = call("GET", "/api/refresh", auth)
        if st != 200:
            break
        s = json.loads(body)
        if not s["running"]:
            final = s
            break
        time.sleep(0.3)
    check("refresh finishes", final is not None and not final["running"])
    if final:
        check("refresh had no error", final.get("error") in (None, ""))
        check("refresh synced all sources", final.get("done") == final.get("total") == len(_SOURCES))
        check("refresh reports 'up to date'", "up to date" in final.get("message", "").lower())

    # 6) activity log: an action is recorded and reported newest-first
    st, _ = call("POST", "/api/labs/lab/action", {**auth, "Content-Type": "application/json"}, body=b'{"action":"power_on"}')
    check("POST lab action -> 200", st == 200)
    time.sleep(0.3)
    st, body = call("GET", "/api/activity", auth)
    items = json.loads(body).get("items", []) if st == 200 else []
    check("GET /api/activity -> 200 with items", st == 200 and isinstance(items, list) and len(items) >= 1)
    check("newest activity is the power_on we just did", items and items[0].get("action") == "power_on" and items[0].get("ok") is True)
    try:
        os.unlink(server.ACTIVITY_FILE)
    except OSError:
        pass

    # 7) health endpoint returns a status + checks
    st, body = call("GET", "/api/health", auth)
    rep = json.loads(body) if st == 200 else {}
    check("GET /api/health -> 200", st == 200)
    check("health has a status", rep.get("status") in ("ok", "warn", "critical", "unknown"))
    check("health has checks", isinstance(rep.get("checks"), list) and len(rep["checks"]) >= 1)

    # 8) the after-the-build routes are wired up, and alerts are for admins only
    js = {**auth, "Content-Type": "application/json"}
    st, body = call("GET", "/api/missions", auth)
    check("GET /api/missions -> 200", st == 200 and json.loads(body) == {"labs": []})
    st, body = call("GET", "/api/presets", auth)
    check("GET /api/presets -> 200", st == 200 and "presets" in json.loads(body))
    st, _ = call("DELETE", "/api/presets/abc123", auth)
    check("DELETE unknown preset -> 404", st == 404)
    st, _ = call("POST", "/api/labs/NOPE/power", js, body=b'{"off_at":"23:30"}')
    check("POST power for an unknown lab -> 404", st == 404)
    st, body = call("GET", "/api/alerts", auth)
    check("GET /api/alerts as admin -> 200, off by default", st == 200 and json.loads(body)["kind"] == "")
    st, _ = call("POST", "/api/alerts", js, body=b'{"kind":"discord","webhook":"https://example.com/x"}')
    check("POST a bad webhook -> 400", st == 400)
    player = {"X-Lab-Request": "1", "Cookie": f"{server.COOKIE}={server.new_session('player', False)}"}
    check("alerts are admin-only", call("GET", "/api/alerts", player)[0] == 403 and call("POST", "/api/alerts/test", player, body=b"{}")[0] == 403)
    playerjs = {**player, "Content-Type": "application/json"}

    # 9) templates: rebuild is admin-only, catalogue-guarded, and drives rm -> build
    st, body = call("GET", "/api/templates", auth)
    tp = json.loads(body) if st == 200 else {}
    win = next((t for t in tp.get("templates", []) if t["template"] == "win2025-server-x64-tpm-template"), None)
    check("GET /api/templates marks a built catalogue template rebuildable",
          st == 200 and win and win["state"] == "ready" and win["rebuildable"] is True)
    st, _ = call("POST", "/api/templates/rebuild", playerjs, body=b'{"template":"win2025-server-x64-tpm-template"}')
    check("rebuild is admin-only -> 403", st == 403)
    st, _ = call("POST", "/api/templates/rebuild", js, body=b'{"template":"not-a-real-template"}')
    check("rebuild rejects a template outside the catalogue -> 400", st == 400)
    st, body = call("POST", "/api/templates/rebuild", js, body=b'{"template":"win2025-server-x64-tpm-template"}')
    check("admin rebuild of a catalogue template -> 200 with a message",
          st == 200 and bool(json.loads(body).get("message")))

    # 10) the service worker is served at the root (so its scope is the whole app)
    st, body = call("GET", "/sw.js", auth)
    check("GET /sw.js -> 200 service worker", st == 200 and b"addEventListener" in body)

    print(f"\n{'PASS' if not FAILS else 'FAIL: ' + ', '.join(FAILS)}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
