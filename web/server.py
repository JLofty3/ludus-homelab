#!/usr/bin/env python3
"""
Lab launcher web GUI.

A small HTTPS server for the Proxmox/Ludus node. Sign in with a Proxmox
account (root, or a Ludus admin), pick a lab, choose options and add-ons, and
click Build. All the lab logic lives in lib/labcore.py, shared with the `lab`
terminal menu; this file is only the web layer.

Runs as the unprivileged `ludus-lab` user under systemd (see setup.sh).
Settings come from environment variables:
  LAB_WEB_BIND, LAB_WEB_PORT          where to listen (0.0.0.0:8443)
  LAB_WEB_CERT, LAB_WEB_KEY           TLS certificate and key
  LAB_WEB_PLAIN_HTTP=1                serve plain HTTP (testing only)
  PROXMOX_URL                         where to check sign-ins (https://127.0.0.1:8006)
  LAB_WEB_TMP                         scratch space for downloads
"""

import hashlib
import http.server
import json
import mimetypes
import os
import re
import secrets
import socket
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict, deque

HERE = os.path.dirname(os.path.realpath(__file__))
for _candidate in (os.environ.get("LAB_LIB"), os.path.join(HERE, "..", "lib"), "/opt/ludus-homelab/lib"):
    if _candidate and os.path.isfile(os.path.join(_candidate, "labcore.py")):
        sys.path.insert(0, os.path.abspath(_candidate))
        break

import labcore as core  # noqa: E402

STATIC_DIR = os.path.join(HERE, "static")
BIND = os.environ.get("LAB_WEB_BIND", "0.0.0.0")
PORT = int(os.environ.get("LAB_WEB_PORT", "8443"))
CERT = os.environ.get("LAB_WEB_CERT", "/etc/ludus-lab/tls/cert.pem")
KEY = os.environ.get("LAB_WEB_KEY", "/etc/ludus-lab/tls/key.pem")
CA = os.environ.get("LAB_WEB_CA", "/etc/ludus-lab/tls/ca.crt")
MCP_PORT = int(os.environ.get("LAB_MCP_PORT", "8444"))
MCP_TOKEN = os.environ.get("LAB_MCP_TOKEN", "")
# CALDERA's api_key_red. The caldera role pins it to CALDERA's standard --insecure
# default, so this works automatically; override with LAB_CALDERA_KEY if you changed it.
CALDERA_KEY = os.environ.get("LAB_CALDERA_KEY") or "ADMIN123"
PLAIN_HTTP = os.environ.get("LAB_WEB_PLAIN_HTTP") == "1"
PROXMOX_URL = os.environ.get("PROXMOX_URL", "https://127.0.0.1:8006").rstrip("/")
PROXMOX_NODE = os.environ.get("PROXMOX_NODE", "")
PROXMOX_VM_POOL = os.environ.get("PROXMOX_VM_POOL", "local")
PROXMOX_TOKEN_ID = os.environ.get("PROXMOX_TOKEN_ID", "")
PROXMOX_TOKEN_SECRET = os.environ.get("PROXMOX_TOKEN_SECRET", "")
LAB_UPDATE_DIR = os.environ.get("LAB_UPDATE_DIR", "")
LAB_UPDATE_GIT = os.environ.get("LAB_UPDATE_GIT") == "1"
LAB_UPDATE_REPO = os.environ.get("LAB_UPDATE_REPO", "")
LAB_UPDATE_WEB = os.environ.get("LAB_UPDATE_WEB") == "1"
LAB_UPDATE_TRIGGER = os.environ.get("LAB_UPDATE_TRIGGER", "")
LAB_UPDATE_CMD = os.environ.get("LAB_UPDATE_CMD", "sudo lab-update")
TMP_DIR = os.environ.get("LAB_WEB_TMP", "/var/lib/ludus-lab/tmp")
SESSION_TTL = 12 * 3600
MAX_BODY = 64 * 1024
COOKIE = "lab_session"
LAB_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
TEMPLATE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9.\-]*-template$")
# What a VM login name may contain, for password resets (local and AD accounts).
ACCOUNT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\\ -]{0,63}$")

LANE_NAMES = {
    "/ad-basic": {10: "Domain network", 99: "Attacker"},
    "/custom": {10: "LAN", 99: "Attacker"},
    "/goad": {10: "GOAD forests"},
    "/linux-net": {10: "DMZ", 20: "Internal", 30: "Management"},
}
STATE_WORDS = {"SUCCESS": "Ready", "DEPLOYING": "Building", "ERROR": "Failed", "ABORTED": "Stopped",
               "DESTROYING": "Deleting", "DESTROYED": "Deleted", "NEVER DEPLOYED": "Not built"}


# --------------------------------------------------------------------------
# Small caches so the page doesn't hammer Ludus on every keystroke
# --------------------------------------------------------------------------
class Cache:
    def __init__(self):
        self._lock = threading.Lock()
        self._data = {}

    def get(self, key, ttl, loader):
        now = time.time()
        with self._lock:
            hit = self._data.get(key)
            if hit and now - hit[0] < ttl:
                return hit[1]
        value = loader()
        with self._lock:
            self._data[key] = (time.time(), value)
        return value

    def drop(self, *prefixes):
        with self._lock:
            for key in list(self._data):
                if any(str(key).startswith(p) for p in prefixes):
                    del self._data[key]


CACHE = Cache()


def template_states():
    return CACHE.get("templates", 10, core.template_states)


def blueprints():
    return CACHE.get("blueprints", 30, lambda: core.ludus_json("blueprint", "list") or [])


def blueprint_config(bp_id):
    def load():
        raw = core.ludus_json("blueprint", "config", "get", bp_id)
        return core.load_yaml(raw.get("result", "") if isinstance(raw, dict) else "")
    return CACHE.get(f"bpcfg:{bp_id}", 60, load)


def ranges():
    return CACHE.get("ranges", 4, core.list_ranges)


def installed_roles_missing(cfg):
    key = "roles:" + hashlib.sha1(json.dumps(sorted(
        str(r) for v in core.vms(cfg) for r in core.role_names(v)), sort_keys=True).encode()).hexdigest()
    return CACHE.get(key, 30, lambda: core.missing_roles(cfg))


def allowed_users():
    def load():
        users = {"root@pam"}
        try:
            for u in core.ludus_json("users", "list", "all") or []:
                if u.get("isAdmin") and u.get("proxmoxUsername"):
                    users.add(f"{u['proxmoxUsername']}@pam")
        except core.LudusError:
            pass
        return users
    return CACHE.get("allowed-users", 300, load)


# --------------------------------------------------------------------------
# Sign-in: checked against Proxmox itself, so there's no separate password.
# --------------------------------------------------------------------------
SESSIONS = {}
SESSIONS_LOCK = threading.Lock()
FAILURES = defaultdict(deque)
FAILURES_LOCK = threading.Lock()


def proxmox_check(username, password):
    """True if Proxmox accepts the credentials. Raises ValueError with a message for odd cases."""
    data = urllib.parse.urlencode({"username": username, "password": password}).encode()
    ctx = ssl.create_default_context()
    if urllib.parse.urlparse(PROXMOX_URL).hostname in ("127.0.0.1", "localhost", "::1"):
        # Proxmox's own self-signed certificate on this machine.
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    req = urllib.request.Request(f"{PROXMOX_URL}/api2/json/access/ticket", data=data, method="POST")
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=15) as resp:
            body = json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            return False
        raise ValueError(f"Proxmox answered with an error ({exc.code}).")
    except (urllib.error.URLError, OSError, ValueError):
        raise ValueError("Couldn't reach Proxmox to check the sign-in.")
    data = body.get("data") or {}
    if data.get("NeedTFA"):
        raise ValueError("This account uses two-factor sign-in, which this page doesn't support. "
                         "Use an account without it.")
    return bool(data.get("ticket"))


def too_many_failures(ip):
    with FAILURES_LOCK:
        recent = FAILURES[ip]
        while recent and time.time() - recent[0] > 600:
            recent.popleft()
        return len(recent) >= 5


def note_failure(ip):
    with FAILURES_LOCK:
        FAILURES[ip].append(time.time())


def new_session(user, admin=False):
    token = secrets.token_urlsafe(32)
    with SESSIONS_LOCK:
        now = time.time()
        for t in [t for t, s in SESSIONS.items() if s["expires"] < now]:
            del SESSIONS[t]
        SESSIONS[token] = {"user": user, "admin": bool(admin), "expires": now + SESSION_TTL}
    return token


def session_user(token):
    if not token:
        return None
    with SESSIONS_LOCK:
        s = SESSIONS.get(token)
        if not s or s["expires"] < time.time():
            SESSIONS.pop(token, None)
            return None
        return s["user"]


def session_admin(token):
    if not token:
        return False
    with SESSIONS_LOCK:
        s = SESSIONS.get(token)
        return bool(s and s["expires"] >= time.time() and s.get("admin"))


# --------------------------------------------------------------------------
# Local accounts: usernames the admin creates so family or friends can sign in
# without the Proxmox password. Stored hashed (PBKDF2-SHA256) in the data dir.
# The first-run flag lives here too, so a fresh install gets the setup wizard.
# --------------------------------------------------------------------------
LOCAL_USER_RE = re.compile(r"^[a-z][a-z0-9_-]{1,30}$")
STATE_HOME = os.path.dirname(os.path.abspath(TMP_DIR))
ACCOUNTS_FILE = os.path.join(STATE_HOME, "accounts.json")
SETUP_FLAG = os.path.join(STATE_HOME, "setup-done")
ACTIVITY_FILE = os.path.join(STATE_HOME, "activity.jsonl")
ACCOUNTS_LOCK = threading.Lock()
ACTIVITY_LOCK = threading.Lock()


def load_accounts():
    try:
        with open(ACCOUNTS_FILE) as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_accounts(accounts):
    tmp = ACCOUNTS_FILE + ".new"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(accounts, fh, indent=1)
    os.replace(tmp, ACCOUNTS_FILE)


def hash_password(password):
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200000)
    return {"salt": salt.hex(), "hash": dk.hex(), "iter": 200000}


def verify_password(password, rec):
    try:
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(rec["salt"]), int(rec.get("iter", 200000)))
        return secrets.compare_digest(dk.hex(), rec["hash"])
    except (KeyError, ValueError, TypeError):
        return False


def create_account(username, password):
    username = str(username or "").strip().lower()
    if not LOCAL_USER_RE.match(username):
        raise ApiError(400, "Usernames are 2-31 characters: lowercase letters, digits, - and _, starting with a letter.")
    if len(password or "") < 8:
        raise ApiError(400, "Use a password of at least 8 characters.")
    with ACCOUNTS_LOCK:
        accounts = load_accounts()
        if username in accounts or f"{username}@pam" in allowed_users():
            raise ApiError(409, f"An account called {username} already exists.")
        accounts[username] = {"password": hash_password(password), "created": int(time.time())}
        save_accounts(accounts)
    return {"username": username}


def delete_account(username):
    username = str(username or "").strip().lower()
    with ACCOUNTS_LOCK:
        accounts = load_accounts()
        if username not in accounts:
            raise ApiError(404, "No such account.")
        del accounts[username]
        save_accounts(accounts)
    return {"username": username}


def list_accounts():
    return [{"username": u, "created": a.get("created")} for u, a in sorted(load_accounts().items())]


def first_run():
    return not os.path.exists(SETUP_FLAG)


def mark_setup_done():
    try:
        with open(SETUP_FLAG, "w") as fh:
            fh.write("done\n")
    except OSError:
        pass


def record_activity(user, action, target, ok, detail=""):
    """Append one line to the activity log: who did what to which lab, and whether
    it worked. A plain audit trail for the actions that change or destroy things -
    best-effort, never raises (the action itself matters more than logging it)."""
    rec = {"ts": time.time(), "user": user or "?", "action": action or "?",
           "target": target or "", "ok": bool(ok), "detail": (detail or "")[:300]}
    try:
        with ACTIVITY_LOCK:
            with open(ACTIVITY_FILE, "a") as fh:
                fh.write(json.dumps(rec) + "\n")
            # keep the file from growing forever: trim to the last 800 when it passes 1000
            try:
                with open(ACTIVITY_FILE) as fh:
                    count = sum(1 for _ in fh)
                if count > 1000:
                    with open(ACTIVITY_FILE) as fh:
                        lines = fh.readlines()[-800:]
                    tmp = ACTIVITY_FILE + ".new"
                    with open(tmp, "w") as fh:
                        fh.writelines(lines)
                    os.replace(tmp, ACTIVITY_FILE)
            except OSError:
                pass
    except OSError:
        pass


def activity_log(limit=50):
    """The most recent activity records, newest first."""
    try:
        with open(ACTIVITY_FILE) as fh:
            lines = fh.readlines()[-limit:]
    except OSError:
        return []
    out = []
    for line in reversed(lines):
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


# --------------------------------------------------------------------------
# Health watchdog. Samples node resources the web user can read without root
# (/proc/net/dev error counters, memory, load, disk) and flags trouble - most
# importantly a NIC that's throwing errors, which is how the e1000e "hardware
# unit hang" shows up. A background thread samples periodically and logs status
# transitions to the activity log, so a degrade is caught even when nobody's
# looking. Each reader is a separate function so tests can stub them.
# --------------------------------------------------------------------------
_health_lock = threading.Lock()
_health_state = {"status": "unknown", "checks": [], "ts": 0}
_net_prev = {"ts": 0, "counters": {}}

_WORST = {"ok": 0, "unknown": 1, "warn": 2, "critical": 3}


def _read_net_counters():
    """{iface: {rx_err, rx_drop, tx_err, tx_drop}} from /proc/net/dev (no root)."""
    out = {}
    try:
        with open("/proc/net/dev") as fh:
            for line in fh.readlines()[2:]:
                name, _, rest = line.partition(":")
                name = name.strip()
                if not name or name == "lo":
                    continue
                f = rest.split()
                if len(f) >= 16:
                    out[name] = {"rx_err": int(f[2]), "rx_drop": int(f[3]),
                                 "tx_err": int(f[10]), "tx_drop": int(f[11])}
    except OSError:
        pass
    return out


def _mem_avail_frac():
    total, avail = core.host_memory_gb()
    return (avail / total) if (total and avail is not None) else None


def _load_ratio():
    try:
        return os.getloadavg()[0] / (os.cpu_count() or 1)
    except (OSError, AttributeError):
        return None


def _disk_free_frac(path="/"):
    try:
        s = os.statvfs(path)
        return (s.f_bavail / s.f_blocks) if s.f_blocks else None
    except OSError:
        return None


def compute_health():
    """One health snapshot: a worst-of status plus a per-check breakdown."""
    checks = []

    # NIC errors: compare against the previous sample so we report the rate of new
    # errors, not the lifetime total (which is meaningless after a long uptime).
    now = time.time()
    cur = _read_net_counters()
    prev = _net_prev.get("counters") or {}
    had_prev = bool(prev)
    worst_iface, new_errs = None, 0
    for iface, c in cur.items():
        p = prev.get(iface)
        if not p:
            continue
        d = (c["rx_err"] - p["rx_err"]) + (c["tx_err"] - p["tx_err"]) \
            + (c["rx_drop"] - p["rx_drop"]) + (c["tx_drop"] - p["tx_drop"])
        if d > new_errs:
            new_errs, worst_iface = d, iface
    _net_prev["counters"] = cur
    _net_prev["ts"] = now
    if not had_prev:
        checks.append({"key": "nic", "label": "Network", "status": "ok", "value": "watching", "detail": "Baseline taken."})
    elif new_errs <= 0:
        checks.append({"key": "nic", "label": "Network", "status": "ok", "value": "no errors", "detail": "No NIC errors since the last check."})
    else:
        st = "critical" if new_errs >= 20 else "warn"
        checks.append({"key": "nic", "label": "Network", "status": st, "value": f"{new_errs} new errors",
                       "detail": f"{worst_iface} reported {new_errs} new error/drop events — check the NIC (e1000e hang?)."})

    frac = _mem_avail_frac()
    if frac is not None:
        st = "critical" if frac < 0.05 else "warn" if frac < 0.12 else "ok"
        checks.append({"key": "mem", "label": "Memory", "status": st, "value": f"{round(frac * 100)}% free",
                       "detail": "Very little memory free." if st != "ok" else "Plenty of memory free."})

    free = _disk_free_frac("/")
    if free is not None:
        st = "critical" if free < 0.03 else "warn" if free < 0.10 else "ok"
        checks.append({"key": "disk", "label": "Disk", "status": st, "value": f"{round(free * 100)}% free",
                       "detail": "Root filesystem nearly full." if st != "ok" else "Root filesystem has room."})

    ratio = _load_ratio()
    if ratio is not None:
        st = "critical" if ratio > 4 else "warn" if ratio > 2 else "ok"
        checks.append({"key": "load", "label": "CPU load", "status": st, "value": f"{ratio:.2f}× cores",
                       "detail": "Load is well above the core count." if st != "ok" else "Load is healthy."})

    status = "ok"
    for c in checks:
        if _WORST[c["status"]] > _WORST[status]:
            status = c["status"]
    return {"status": status, "checks": checks, "ts": now}


def health_report(max_age=35):
    """Cached health, recomputed when stale. Used by the endpoint and the sampler."""
    with _health_lock:
        fresh = _health_state["ts"] and (time.time() - _health_state["ts"]) < max_age
        if fresh:
            return dict(_health_state)
    rep = compute_health()
    with _health_lock:
        _health_state.clear()
        _health_state.update(rep)
    return dict(rep)


def _health_sampler():
    prev = None
    while True:
        try:
            rep = compute_health()
            with _health_lock:
                _health_state.clear()
                _health_state.update(rep)
            if prev and prev != rep["status"] and rep["status"] in ("warn", "critical"):
                record_activity("system", "health", "node", rep["status"] != "critical",
                                f"Node health is {rep['status']}.")
            prev = rep["status"]
        except Exception:   # noqa: BLE001 - a watchdog must never crash the server
            pass
        time.sleep(30)


# --------------------------------------------------------------------------
# Proxmox API, via a scoped read-only+guest-agent token created at setup.
# Powers live stats, node storage, and password resets. Everything degrades
# gracefully when no token is configured.
# --------------------------------------------------------------------------
class ProxmoxError(Exception):
    pass


def pve_enabled():
    return bool(PROXMOX_TOKEN_ID and PROXMOX_TOKEN_SECRET and (PROXMOX_NODE or socket.gethostname()))


def pve_node():
    return PROXMOX_NODE or socket.gethostname()


def _pve_ctx():
    ctx = ssl.create_default_context()
    if urllib.parse.urlparse(PROXMOX_URL).hostname in ("127.0.0.1", "localhost", "::1"):
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


def pve_request(method, path, data=None, timeout=20):
    if not pve_enabled():
        raise ProxmoxError("Live monitoring isn't set up. Re-run setup.sh on the node.")
    body = urllib.parse.urlencode(data).encode() if data else None
    req = urllib.request.Request(f"{PROXMOX_URL}/api2/json{path}", data=body, method=method)
    req.add_header("Authorization", f"PVEAPIToken={PROXMOX_TOKEN_ID}={PROXMOX_TOKEN_SECRET}")
    try:
        with urllib.request.urlopen(req, context=_pve_ctx(), timeout=timeout) as resp:
            return json.loads(resp.read().decode() or "{}").get("data")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = (json.loads(exc.read().decode() or "{}").get("errors") or {})
        except (ValueError, OSError):
            pass
        if exc.code == 401:
            raise ProxmoxError("the monitoring token's credentials were rejected by Proxmox")
        if exc.code == 403:
            raise ProxmoxError("the monitoring token is missing the VM.Audit permission on Proxmox")
        raise ProxmoxError(f"Proxmox returned an error ({exc.code}){': ' + str(detail) if detail else ''}.")
    except (urllib.error.URLError, OSError, ValueError):
        raise ProxmoxError("Couldn't reach Proxmox.")


def pve_node_status():
    return CACHE.get("pve:status", 4, lambda: pve_request("GET", f"/nodes/{pve_node()}/status") or {})


def pve_version():
    """Proxmox VE manager version, e.g. {'version': '8.2.2', 'release': '8.2'}."""
    return CACHE.get("pve:version", 3600, lambda: pve_request("GET", "/version") or {})


def pve_vm_pool():
    """Usage of the datastore Ludus deploys VMs to, as {total, used, avail}."""
    def load():
        for s in pve_request("GET", f"/nodes/{pve_node()}/storage") or []:
            if s.get("storage") == PROXMOX_VM_POOL:
                return {"name": s.get("storage"), "total": s.get("total"), "used": s.get("used"),
                        "avail": s.get("avail")}
        return None
    return CACHE.get("pve:storage", 15, load)


def pve_vm_status(vmid):
    return pve_request("GET", f"/nodes/{pve_node()}/qemu/{int(vmid)}/status/current") or {}


def pve_lab_vmids(lab_id):
    """{proxmoxID: vm-dict} for a lab, from Ludus — the allow-list for any Proxmox action."""
    try:
        r = core.ludus_json("range", "list", "-r", lab_id)
    except core.LudusError:
        return {}
    return {int(v["proxmoxID"]): v for v in (r.get("VMs") or []) if v.get("proxmoxID") is not None}


def pve_set_os_password(vmid, username, password):
    pve_request("PUT", f"/nodes/{pve_node()}/qemu/{int(vmid)}/agent/set-user-password",
                {"username": username, "password": password, "crypted": 0}, timeout=30)


def pve_guest_exec(vmid, command, input_data=None, wait=25):
    """Run a command in a guest via the agent and return (exitcode, stdout, stderr)."""
    node = pve_node()
    payload = {"command": command}
    if input_data is not None:
        payload["input-data"] = input_data
    started = pve_request("POST", f"/nodes/{node}/qemu/{int(vmid)}/agent/exec", payload, timeout=30)
    pid = (started or {}).get("pid")
    if pid is None:
        raise ProxmoxError("The guest agent didn't start the command.")
    deadline = time.time() + wait
    while time.time() < deadline:
        status = pve_request("GET", f"/nodes/{node}/qemu/{int(vmid)}/agent/exec-status?pid={int(pid)}") or {}
        if status.get("exited"):
            return status.get("exitcode"), status.get("out-data") or "", status.get("err-data") or ""
        time.sleep(1.5)
    raise ProxmoxError("The command is taking too long; it may still be running on the VM.")


# --------------------------------------------------------------------------
# Self-update info for the GUI. The update itself runs as root via `lab-update`;
# the GUI only shows the version and whether a newer one has been published.
# --------------------------------------------------------------------------
def _github_releases_url(repo):
    m = re.search(r"github\.com[:/]+([^/]+)/([^/]+?)(?:\.git)?/?$", repo or "")
    return f"https://api.github.com/repos/{m.group(1)}/{m.group(2)}/releases/latest" if m else None


def _parse_version(v):
    return [int(x) for x in re.findall(r"\d+", str(v))[:3]] or [0]


def _latest_remote_version():
    url = _github_releases_url(LAB_UPDATE_REPO)
    if not url:
        return None
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                                   "User-Agent": "ludus-lab-web"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            tag = (json.loads(resp.read().decode() or "{}").get("tag_name") or "").lstrip("vV")
        return tag or None
    except (urllib.error.URLError, OSError, ValueError):
        return None


def update_info():
    info = {"version": core.VERSION, "git": LAB_UPDATE_GIT, "command": LAB_UPDATE_CMD,
            "repo": LAB_UPDATE_REPO or None, "latest": None, "newer": False,
            "web_update": LAB_UPDATE_WEB and LAB_UPDATE_GIT and bool(LAB_UPDATE_TRIGGER)}
    if LAB_UPDATE_GIT and LAB_UPDATE_REPO:
        latest = CACHE.get("update-latest", 900, _latest_remote_version)
        if latest:
            info["latest"] = latest
            info["newer"] = _parse_version(latest) > _parse_version(core.VERSION)
    return info


def _read_git_sha():
    """Short commit currently on disk, read straight from .git (no git binary, no
    cache). None when this isn't a Git checkout."""
    src = os.path.dirname(HERE)
    try:
        head = open(os.path.join(src, ".git", "HEAD")).read().strip()
    except OSError:
        return None
    if head.startswith("ref:"):
        ref = head[4:].strip()
        try:
            return open(os.path.join(src, ".git", ref)).read().strip()[:9]
        except OSError:
            pass
        try:
            for line in open(os.path.join(src, ".git", "packed-refs")):
                line = line.strip()
                if line and not line.startswith(("#", "^")) and line.endswith(ref):
                    return line.split()[0][:9]
        except OSError:
            pass
        return None
    return head[:9] or None   # detached HEAD


def _git_build():
    """Short commit, cached briefly. None when this isn't a Git checkout."""
    return CACHE.get("build-sha", 3600, _read_git_sha)


# The commit this running process started from. Compared against the live on-disk
# commit so the About page can warn when a `git pull` has landed newer code that a
# service restart hasn't picked up yet (a pitfall, since the static UI reloads but
# the Python server does not).
_BUILD_SHA_AT_START = _read_git_sha()


def _build_is_stale():
    """True when newer code is on disk than this process is running (pull without a
    restart). Safe when either SHA is unknown (not a checkout) - returns False."""
    disk = _read_git_sha()
    return bool(_BUILD_SHA_AT_START and disk and disk != _BUILD_SHA_AT_START)


def about_info():
    """Node specs, Proxmox version and build info for the About page. Node
    figures come live from Proxmox, so they track a hardware upgrade on their own."""
    counts = {"ready": 0, "building": 0, "not built": 0}
    for s in template_states().values():
        counts[s] = counts.get(s, 0) + 1
    total, avail = core.host_memory_gb()
    node = {"name": pve_node(), "monitoring": pve_enabled(),
            "ram_total": round(total, 1) if total is not None else None,
            "ram_available": round(avail, 1) if avail is not None else None}
    if pve_enabled():
        try:
            st = pve_node_status() or {}
            ci = st.get("cpuinfo") or {}
            node.update({
                "pve_version": (pve_version() or {}).get("version"),
                "kernel": st.get("kversion") or (st.get("current-kernel") or {}).get("release"),
                "cpu_model": ci.get("model"), "cpu_cores": ci.get("cpus") or ci.get("cores"),
                "cpu_sockets": ci.get("sockets"), "cpu_mhz": ci.get("mhz"),
                "uptime": st.get("uptime")})
        except (ProxmoxError, ValueError, TypeError):
            pass
        try:
            pool = pve_vm_pool()
            if pool and pool.get("total"):
                gb = 1024 ** 3
                node["storage_pool"] = pool.get("name")
                node["storage_total"] = round(pool["total"] / gb, 1)
                node["storage_available"] = round((pool.get("avail") or 0) / gb, 1)
        except ProxmoxError:
            pass
        try:
            qvms = CACHE.get("pve:qemu", 5, lambda: pve_request("GET", f"/nodes/{pve_node()}/qemu") or [])
            node["running_vms"] = sum(1 for v in qvms if v.get("status") == "running")
        except ProxmoxError:
            pass
    return {"app": {"name": "BASTION", "version": core.VERSION, "build": _BUILD_SHA_AT_START or _git_build(),
                    "channel": "git" if LAB_UPDATE_GIT else "manual",
                    "stale": _build_is_stale(), "disk_build": _read_git_sha()},
            "node": node, "counts": {"labs": len(ranges()), "templates": counts}}


def trigger_update():
    """Request an update by touching the trigger file. A root-owned systemd .path
    unit watches that file and starts ludus-lab-update.service (which runs the
    root-owned lab-update script). The web service itself stays unprivileged and
    needs no sudo - all it can do is create this one file, which Proxmox nodes
    allow even without the sudo package installed."""
    if not (LAB_UPDATE_WEB and LAB_UPDATE_GIT and LAB_UPDATE_TRIGGER):
        raise ApiError(400, "Web updates aren't enabled here. Run the update on the node "
                            "(the command is shown below), or re-run setup.sh to turn this on.")
    try:
        d = os.path.dirname(LAB_UPDATE_TRIGGER)
        if d and not os.path.isdir(d):
            raise OSError("trigger directory is missing")
        # atomic: write a temp file in the same dir, then rename onto the trigger
        tmp = LAB_UPDATE_TRIGGER + ".new"
        with open(tmp, "w") as fh:
            fh.write("update\n")
        os.replace(tmp, LAB_UPDATE_TRIGGER)
    except OSError:
        raise ApiError(502, "Couldn't request the update here. Run it on the node instead "
                            "(the command is shown below).")
    return {"message": "Update started. This page reloads once it's back on the new version.", "started": True}


def cert_info():
    """Summary of the local certificate authority for the 'trust this site on
    your devices' panel: whether a CA exists to download, its SHA-256
    fingerprint (so you can confirm you're installing the right one) and when it
    expires. The fingerprint and dates come from the public CA cert only."""
    info = {"available": os.path.isfile(CA), "download": "/ca.crt"}
    if not info["available"]:
        return info
    try:
        with open(CA) as fh:
            der = ssl.PEM_cert_to_DER_cert(fh.read())
        fp = hashlib.sha256(der).hexdigest().upper()
        info["fingerprint"] = ":".join(fp[i:i + 2] for i in range(0, len(fp), 2))
    except (OSError, ValueError):
        pass
    try:
        info["expires"] = ssl._ssl._test_decode_cert(CA).get("notAfter")
    except (OSError, AttributeError, ValueError):
        pass
    return info


def _reachable(ip, port, timeout=0.6):
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except OSError:
        return False


def caldera_request(base_url, method, path, body=None, timeout=8):
    """Call a detection lab's CALDERA REST API (plain HTTP on :8888 with --insecure;
    header auth). The SSL context below is a no-op for http and only matters if a
    CALDERA is ever fronted with TLS. Returns parsed JSON or raises ApiError. Shared
    by the Red page and the MCP red tools so there's one place that talks to CALDERA."""
    import urllib.request
    if not CALDERA_KEY:
        raise ApiError(400, "No CALDERA key set. Put the api_key_red from the detection "
                            "lab's CALDERA deploy log into LAB_CALDERA_KEY on the node.")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base_url.rstrip("/") + path, data=data, method=method,
                                 headers={"KEY": CALDERA_KEY, "Content-Type": "application/json"})
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            raw = resp.read()
        return json.loads(raw) if raw else {}
    except Exception as exc:
        raise ApiError(502, f"Couldn't reach CALDERA: {exc}")


def red_overview():
    """The red side across the user's detection labs: each CALDERA server, whether
    it's reachable from the node, and a snapshot of its operations when a key is
    set. This is what the Red page shows so you can see where the MCP is up to."""
    out = {"key_set": bool(CALDERA_KEY), "servers": []}
    try:
        labs = labs_payload().get("labs", [])
    except ApiError:
        return out
    for lab in labs:
        rid = lab.get("id")
        if not rid:
            continue
        try:
            d = lab_detail(rid)
        except ApiError:
            continue
        cal = next((t for t in d.get("tools", []) if "CALDERA" in t.get("label", "")), None)
        if not cal:
            continue
        ip = cal.get("ip", "")
        entry = {"range": rid, "name": d.get("name") or rid, "state": d.get("state_label"),
                 "ip": ip, "url": cal.get("url"), "reachable": _reachable(ip, 8888) if ip else False,
                 "operations": None}
        if entry["reachable"] and CALDERA_KEY:
            try:
                ops = caldera_request(cal["url"], "GET", "/api/v2/operations")
                entry["operations"] = [{"name": o.get("name"), "state": o.get("state"), "id": o.get("id")}
                                       for o in (ops or [])][:20]
            except ApiError:
                entry["operations"] = None
        out["servers"].append(entry)
    return out


def _caldera_for(range_id):
    """Resolve a lab's CALDERA base URL, or raise ApiError."""
    check_lab_id(range_id)
    d = lab_detail(range_id)
    cal = next((t for t in d.get("tools", []) if "CALDERA" in t.get("label", "")), None)
    if not cal:
        raise ApiError(404, "No CALDERA server in this lab. Build one with the CALDERA engine or add-on.")
    return cal["url"]


def _decode_cmd(cmd):
    """CALDERA stores a link's command base64-encoded; decode and trim it."""
    if not cmd:
        return ""
    import base64
    try:
        s = base64.b64decode(cmd).decode("utf-8", "replace")
    except Exception:
        s = str(cmd)
    s = s.strip()
    return (s[:300] + "…") if len(s) > 300 else s


def operation_report(range_id, operation_id):
    """The 'answer key' for a CALDERA operation: an ATT&CK-mapped timeline of
    exactly what ran, when, and on which host, plus the distinct tactics and
    techniques. Lets you grade a blind hunt against ground truth. Shared by the
    Red page and the MCP operation_report tool."""
    url = _caldera_for(range_id)
    op = caldera_request(url, "GET", "/api/v2/operations/" + urllib.parse.quote(str(operation_id), safe=""))
    links = op.get("chain") or op.get("links") or []
    timeline = []
    for link in links:
        ab = link.get("ability") or {}
        ts = link.get("finish") or link.get("collect") or link.get("decide") or ""
        timeline.append({
            "time": ts,
            "host": link.get("host") or link.get("paw") or "",
            "tactic": ab.get("tactic") or "",
            "technique_id": ab.get("technique_id") or "",
            "technique": ab.get("technique_name") or "",
            "ability": ab.get("name") or link.get("ability_id") or "",
            "status": link.get("status"),
            "command": _decode_cmd(link.get("command")),
        })
    timeline.sort(key=lambda e: e["time"] or "")
    techniques, seen = [], set()
    for e in timeline:
        tid = e["technique_id"]
        if tid and tid not in seen:
            seen.add(tid)
            techniques.append({"technique_id": tid, "technique": e["technique"], "tactic": e["tactic"]})
    return {
        "operation": op.get("name"), "state": op.get("state"), "id": str(operation_id),
        "steps": len(timeline),
        "hosts": sorted({e["host"] for e in timeline if e["host"]}),
        "tactics": sorted({e["tactic"] for e in timeline if e["tactic"]}),
        "techniques": techniques,
        "timeline": timeline[:200],
    }


def mcp_info(is_admin=False):
    """Connector details for the 'build from Claude Desktop' panel: whether the
    MCP server is set up and reachable, its port and path, and the CA to trust.
    The bearer token is returned to an admin only - it can build and destroy."""
    info = {"available": bool(MCP_TOKEN), "port": MCP_PORT, "path": "/mcp",
            "ca_download": "/ca.crt", "running": False}
    if not MCP_TOKEN:
        return info
    try:
        with socket.create_connection(("127.0.0.1", MCP_PORT), timeout=0.6):
            info["running"] = True
    except OSError:
        info["running"] = False
    if is_admin:
        info["token"] = MCP_TOKEN
    return info


# --------------------------------------------------------------------------
# Building plans
# --------------------------------------------------------------------------
class ApiError(Exception):
    def __init__(self, status, message, **extra):
        super().__init__(message)
        self.status = status
        self.extra = extra


def find_blueprint(bp_id):
    for bp in blueprints():
        if bp.get("blueprintID") == bp_id:
            return bp
    raise ApiError(404, "That lab isn't in the catalogue any more. Reload the page.")


def catalog_payload():
    states = template_states()
    labs = []
    for bp in blueprints():
        info = core.lab_info(bp)
        try:
            cfg = blueprint_config(info["blueprint"])
            info.update(fields=core.lab_schema(info["blueprint"], cfg), base_ram=core.total_ram(cfg),
                        base_vms=len(core.vms(cfg)), addon_na=core.addon_applicability(cfg), error=None)
        except (core.LudusError, ValueError) as exc:
            info.update(fields=[], base_ram=None, base_vms=None, addon_na={}, error=str(exc))
        labs.append(info)
    labs.sort(key=lambda e: (not e["known"], e["title"].lower()))
    catalogs = {key: [{"label": label, "template": t, "state": states.get(t)} for label, t in entries]
                for key, entries in core.OS_CATALOGS.items()}
    apps = []
    for a in core.APPS:
        fams = []
        if a.get("win"):
            fams.append("windows")
        if core.lin_package(a, "debian"):
            fams.append("debian")
        if core.lin_package(a, "redhat"):
            fams.append("redhat")
        apps.append({"key": a["key"], "name": a["name"], "cat": a["cat"], "os": fams})
    return {"labs": labs, "addons": core.ADDONS, "dfir_field": core.DFIR_FIELD,
            "catalogs": catalogs, "apps": apps, "app_categories": core.APP_CATEGORIES,
            "timezone": core.host_timezone()}


def compose(body):
    """Validate a build request and return (cfg, details, extras)."""
    bp_id = str(body.get("blueprint") or "")
    bp = find_blueprint(bp_id)
    info = core.lab_info(bp)
    try:
        base = blueprint_config(bp_id)
    except core.LudusError as exc:
        raise ApiError(502, f"Couldn't read the lab's blueprint: {exc}")
    schema = core.lab_schema(bp_id, base)
    try:
        options = core.validate_options(schema, body.get("options") or {})
    except ValueError as exc:
        raise ApiError(400, str(exc))
    # Judge add-on applicability against the config the lab's own apply produces
    # from these options - not the raw blueprint, which is empty for the Custom
    # lab. This is what makes GHOSTS/BadBlood/etc. available once you've added a
    # DC or a Windows endpoint.
    try:
        applied = core.applied_base(bp_id, base, options)
    except ValueError as exc:
        raise ApiError(400, str(exc))   # e.g. Custom lab with nothing selected
    na = core.addon_applicability(applied)
    addons = [a for a in (body.get("addons") or []) if a in core.ADDON_KEYS and not na.get(a)]
    dfir_template = None
    if "dfir" in addons:
        dfir_template = body.get("dfir_template") or core.DFIR_FIELD["default"]
        if dfir_template not in [t for _, t in core.OS_CATALOGS["windows_any"]]:
            raise ApiError(400, "DFIR workstation version: pick one of the listed versions.")
    profile = "lean" if body.get("ram_profile") == "lean" else "standard"
    try:
        cfg, details = core.build_lab_config(bp_id, base, options, addons, dfir_template, profile)
    except ValueError as exc:
        raise ApiError(400, str(exc))
    return cfg, details, {"info": info, "addons": addons, "profile": profile, "addon_na": na}


def lane_label(bp_id, vlan, members, tools_vlan):
    if vlan == tools_vlan:
        return "Security tools"
    for suffix, names in LANE_NAMES.items():
        if bp_id.endswith(suffix) and vlan in names:
            return names[vlan]
    if members and all(m["kind"] == "kali" for m in members):
        return "Attacker"
    return f"VLAN {vlan}"


def plan_payload(body):
    cfg, details, extra = compose(body)
    bp_id = extra["info"]["blueprint"]
    states = template_states()
    machines = [core.describe_vm(vm, "") for vm in core.vms(cfg)]
    for m in machines:
        m["name"] = m["name"].lstrip("-")
    lanes = []
    for vlan in sorted({m["vlan"] for m in machines}, key=lambda v: (v == details["tools_vlan"], v)):
        members = [m for m in machines if m["vlan"] == vlan]
        lanes.append({"vlan": vlan, "label": lane_label(bp_id, vlan, members, details["tools_vlan"]),
                      "tools": vlan == details["tools_vlan"], "vms": members})
    total, avail = core.host_memory_gb()
    need = core.total_ram(cfg)
    missing = [{"template": t, "label": core.os_label(t), "state": s}
               for t, s in core.missing_templates(cfg, states)]
    needed = [{"template": t, "label": core.os_label(t), "state": states.get(t)} for t in core.templates_needed(cfg)]
    roles_missing = installed_roles_missing(cfg)
    existing = {r.get("rangeID") for r in ranges()}
    warnings = list(details["notes"])
    if avail and need > avail - 2:
        warnings.append(f"This needs about {core.fmt_gb(need)} GB but the node has {avail:.0f} GB free right now. "
                        "Power off another lab, or pick the Lean profile.")
    firewall = (cfg.get("network") or {}).get("inter_vlan_default", "ACCEPT")
    return {
        "lanes": lanes,
        "router_ram": core.router_ram(cfg),
        "firewall": "segmented" if firewall != "ACCEPT" else "open",
        "domains": sorted({(vm.get("domain") or {}).get("fqdn") for vm in core.vms(cfg) if vm.get("domain")}),
        "ram": need,
        "ram_standard": details["ram_standard"],
        "ram_lean": details["ram_lean"],
        "ram_profile": details["ram_profile"],
        "memory": {"total": total, "available": avail},
        "templates": needed,
        "missing_templates": missing,
        "missing_roles": roles_missing,
        "addons": details["addons"],
        "addon_na": extra["addon_na"],
        "warnings": warnings,
        "suggested_id": core.unique_range_id(extra["info"]["range_id"], existing),
        "existing_ids": sorted(i for i in existing if i),
        "default_name": extra["info"]["title"],
        "timezone": (cfg.get("defaults") or {}).get("timezone"),
        "estimate": build_estimate(cfg, states),
    }


def build_estimate(cfg, states):
    est = core.build_time_estimate(cfg, states)
    return {
        "total": core.fmt_duration(est["total_min"]),
        "low": core.fmt_duration(est["low_min"]),
        "high": core.fmt_duration(est["high_min"]),
        "deploy": core.fmt_duration(est["deploy_min"]),
        "templates": core.fmt_duration(est["templates_min"]) if est["templates_min"] else None,
    }


def build_lab(body):
    cfg, details, extra = compose(body)
    range_id = str(body.get("range_id") or "").strip()
    name = str(body.get("name") or "").strip()[:80] or extra["info"]["title"]
    existing = {r.get("rangeID") for r in core.list_ranges()}
    problem = core.valid_range_id(range_id, existing)
    if problem:
        raise ApiError(400, f"Lab ID: {problem}")
    missing = core.missing_templates(cfg, core.template_states())
    if missing:
        raise ApiError(409, "Some templates aren't built yet. Build them first, then come back.",
                       missing_templates=[t for t, _ in missing])
    roles_missing = core.missing_roles(cfg)
    if roles_missing:
        raise ApiError(409, "Some add-on roles aren't installed on the server. Re-run setup.sh, then try again: "
                       + ", ".join(roles_missing))
    try:
        core.launch(cfg, range_id, name, extra["info"]["blueprint"], details["ram_profile"])
    except core.LaunchError as exc:
        raise ApiError(502, str(exc), stage=exc.stage)
    finally:
        CACHE.drop("ranges")
    return {"range_id": range_id, "message": f"Build started for {range_id}."}


# --------------------------------------------------------------------------
# Labs, templates, downloads
# --------------------------------------------------------------------------
def labs_payload():
    items = []
    for r in ranges():
        state = r.get("rangeState") or "NEVER DEPLOYED"
        items.append({"id": r.get("rangeID"), "name": r.get("name") or "", "number": r.get("rangeNumber"),
                      "state": state, "state_label": STATE_WORDS.get(state, state.title()),
                      "vms": r.get("numberOfVMs", len(r.get("VMs") or [])),
                      "testing": bool(r.get("testingEnabled")), "last": r.get("lastDeployment")})
    total, avail = core.host_memory_gb()
    return {"labs": items, "memory": {"total": total, "available": avail}}


def check_lab_id(lab_id):
    if not LAB_ID_RE.match(lab_id or ""):
        raise ApiError(400, "That isn't a valid lab ID.")
    return lab_id


def vm_order_key(is_router, ip, name):
    """Order VM lists sensibly: the router first, then grouped by subnet (VLAN
    octet, then host octet) so the AD box sits with its workstations, the tool
    boxes cluster together and the attacker lands at the end; anything without an
    IP yet falls to the bottom, by name."""
    name = name or ""
    if is_router:
        return (0, 0, 0, name)
    parts = (ip or "").split(".")
    try:
        return (1, int(parts[2]), int(parts[3]), name)
    except (IndexError, ValueError):
        return (2, 0, 0, name)


def lab_detail(lab_id):
    check_lab_id(lab_id)
    try:
        r = core.ludus_json("range", "list", "-r", lab_id)
    except core.LudusError as exc:
        raise ApiError(404, f"Couldn't load {lab_id}: {exc}")
    state = r.get("rangeState") or "NEVER DEPLOYED"
    number = r.get("rangeNumber")
    try:
        cfg = core.load_lab_config(lab_id)
    except (core.LudusError, ValueError, OSError):
        cfg = None
    by_name = {}
    if cfg:
        for v in core.vms(cfg):
            by_name[str(v.get("vm_name", "")).replace("{{ range_id }}", lab_id)] = v
    # Ludus' range list can report the same VM more than once while a deploy is in
    # flight, which showed up as duplicate rows that flickered in and out. Key by
    # name so each VM appears exactly once (last mention wins - the freshest).
    by_vm = {}
    for v in r.get("VMs") or []:
        name = v.get("name")
        if not name:
            continue
        cv = by_name.get(name)
        template = cv.get("template") if cv else None
        router = bool(v.get("isRouter"))
        by_vm[name] = {
            "name": name, "ip": v.get("ip") or "", "on": bool(v.get("poweredOn")),
            "router": router, "id": v.get("proxmoxID"),
            "os": "Router" if router else (core.os_label(template) if template else ""),
            "family": "" if router else (core.os_family(template) if template else ""),
            "default_account": "" if (router or not template) else core.default_os_account(template),
            "is_dc": bool(cv and core.is_dc(cv)),
            "domain": (cv.get("domain") or {}).get("fqdn") if cv else None,
            "can_reset": pve_enabled() and not router and v.get("proxmoxID") is not None,
        }
    machines = sorted(by_vm.values(), key=lambda m: vm_order_key(m["router"], m["ip"], m["name"]))
    tools = core.tool_logins(cfg, number) if cfg else []
    return {"id": r.get("rangeID", lab_id), "name": r.get("name") or "", "number": number,
            "state": state, "state_label": STATE_WORDS.get(state, state.title()),
            "testing": bool(r.get("testingEnabled")), "last": r.get("lastDeployment"),
            "monitoring": pve_enabled(), "vms": machines, "tools": tools}


# Last good per-VM status, so a transient Proxmox blip doesn't flap a running VM
# to "unknown" (which showed as "Powered off" and resized the live-stats panel).
_LAST_VM_STAT = {}


def _vm_status_retry(vmid):
    """pve_vm_status with one quick retry - rides out a single transient blip."""
    try:
        return pve_vm_status(vmid)
    except ProxmoxError:
        time.sleep(0.3)
        return pve_vm_status(vmid)


def lab_stats(lab_id):
    check_lab_id(lab_id)
    if not pve_enabled():
        return {"enabled": False, "vms": []}
    out = []
    metrics_error = None
    for vmid, v in sorted(pve_lab_vmids(lab_id).items(),
                          key=lambda kv: vm_order_key(bool(kv[1].get("isRouter")), kv[1].get("ip"), kv[1].get("name"))):
        # Ludus is the source of truth for power - the same field the VM table
        # shows - so the two panels can never contradict each other. Proxmox only
        # layers on the live resource metrics, when the monitoring token can read
        # them. If it can't, we say so rather than claiming a running VM is off.
        on = bool(v.get("poweredOn"))
        base = {"id": vmid, "name": v.get("name"), "on": on}
        try:
            st = _vm_status_retry(vmid)
            rec = {**base, "status": st.get("status"), "cpu": st.get("cpu"), "cpus": st.get("cpus"),
                   "mem": st.get("mem"), "maxmem": st.get("maxmem"), "maxdisk": st.get("maxdisk"),
                   "uptime": st.get("uptime"), "netin": st.get("netin"), "netout": st.get("netout"),
                   "agent": bool(st.get("agent")), "metrics": True}
            _LAST_VM_STAT[vmid] = rec
            out.append(rec)
        except ProxmoxError as exc:
            metrics_error = metrics_error or str(exc)
            prev = _LAST_VM_STAT.get(vmid)
            if prev and on:
                out.append({**prev, "name": v.get("name"), "on": True})   # reuse last good numbers
            else:
                out.append({**base, "status": "running" if on else "stopped", "metrics": False})
    return {"enabled": True, "vms": out, "metrics_error": metrics_error}


def reset_os_password(lab_id, vmid, username, password):
    vmids = pve_lab_vmids(lab_id)
    if vmid not in vmids:
        raise ApiError(404, "That VM isn't part of this lab.")
    if not ACCOUNT_RE.match(username or ""):
        raise ApiError(400, "That account name has characters I won't pass through.")
    if len(password) < 8:
        raise ApiError(400, "Use a password of at least 8 characters.")
    try:
        pve_set_os_password(vmid, username, password)
    except ProxmoxError as exc:
        raise ApiError(502, f"Couldn't set the password: {exc} The VM must be running with its guest agent up.")
    return {"message": f"Password for {username} on {vmids[vmid].get('name')} was reset."}


def reset_domain_password(lab_id, vmid, username, password):
    vmids = pve_lab_vmids(lab_id)
    if vmid not in vmids:
        raise ApiError(404, "That VM isn't part of this lab.")
    if not ACCOUNT_RE.match(username or ""):
        raise ApiError(400, "That account name has characters I won't pass through.")
    if len(password) < 8 or password.lower() == password or password.upper() == password or not any(c.isdigit() for c in password):
        raise ApiError(400, "Active Directory needs a complex password: 8+ characters with upper, lower and a digit.")
    # Single quotes are the only metacharacter inside a PowerShell single-quoted string.
    u = username.replace("'", "''")
    p = password.replace("'", "''")
    script = ("$ErrorActionPreference='Stop';"
              f"$s=ConvertTo-SecureString '{p}' -AsPlainText -Force;"
              f"Set-ADAccountPassword -Identity '{u}' -Reset -NewPassword $s;"
              f"Set-ADUser -Identity '{u}' -ChangePasswordAtLogon $false;"
              "Write-Output 'OK'")
    try:
        code, out, err = pve_guest_exec(vmid, ["powershell.exe", "-NonInteractive", "-Command", script])
    except ProxmoxError as exc:
        raise ApiError(502, f"Couldn't run the reset on the domain controller: {exc}")
    if code != 0:
        msg = (err or out or "").strip() or "the domain controller rejected it"
        if "cannot find an object" in msg.lower() or "cannot find object" in msg.lower():
            msg = f"the domain has no account called '{username}'"
        raise ApiError(400, f"Reset failed: {msg[:300]}")
    return {"message": f"Domain password for {username} was reset."}


def log_text(args):
    raw = core.ludus_json(*args)
    return (raw.get("result") if isinstance(raw, dict) else "") or ""


def template_log():
    lines, last = [], None
    for line in log_text(("templates", "logs", "-t", "300")).splitlines():
        if "QEMU guest agent is not running" in line:
            line = line[:20] + " Waiting for the VM to boot and finish its first setup..."
        if line != last:
            lines.append(line)
        last = line
    return "\n".join(lines[-200:])


def snapshots_payload(lab_id):
    check_lab_id(lab_id)
    raw = core.ludus_json("snapshots", "list", "-r", lab_id)
    grouped = {}
    for s in (raw or {}).get("snapshots") or []:
        if s.get("name") == "current":
            continue
        g = grouped.setdefault(s["name"], {"name": s["name"], "description": s.get("description") or "",
                                           "time": s.get("snaptime") or 0, "vms": 0, "ram": False})
        g["vms"] += 1
        g["time"] = max(g["time"], s.get("snaptime") or 0)
        g["ram"] = g["ram"] or bool(s.get("includesRAM"))
    return {"snapshots": sorted(grouped.values(), key=lambda g: -g["time"])}


# Long actions (power, testing mode, snapshots, delete) can run for minutes on the
# node - snapshotting or reverting every VM especially. Running them inline would
# hold the HTTP request open that whole time, and the browser drops a connection
# held that long ("Can't reach the lab builder"). So these run in a background job
# and the UI polls for the result. Quick, already-async Ludus calls (deploy/abort)
# and the password resets stay inline.
_JOBS = {}
_JOBS_LOCK = threading.Lock()
_ASYNC_ACTIONS = {"power_on", "power_off", "testing_start", "testing_stop",
                  "snapshot_create", "snapshot_revert", "delete"}
_ACTION_VERB = {"power_on": "Powering on", "power_off": "Powering off",
                "testing_start": "Starting testing mode", "testing_stop": "Stopping testing mode",
                "snapshot_create": "Taking the snapshot", "snapshot_revert": "Rolling back",
                "delete": "Deleting the lab"}


def _prune_jobs():
    cutoff = time.time() - 1800
    for jid in [j for j, v in _JOBS.items() if v.get("status") != "running" and v.get("ts", 0) < cutoff]:
        _JOBS.pop(jid, None)


def run_job(fn):
    """Run fn() in a background thread and track it; fn returns a result message.
    Returns a job id the UI polls via /api/jobs/<id>."""
    job_id = secrets.token_hex(8)
    with _JOBS_LOCK:
        _prune_jobs()
        _JOBS[job_id] = {"status": "running", "message": "", "ts": time.time()}

    def work():
        try:
            status, message = "done", (fn() or "Done.")
        except (core.LudusError, ApiError) as exc:
            status, message = "error", str(exc)
        except Exception as exc:   # noqa: BLE001 - surface anything else to the UI too
            status, message = "error", f"Unexpected error: {exc}"
        CACHE.drop("ranges")
        with _JOBS_LOCK:
            _JOBS[job_id].update(status=status, message=message, ts=time.time())

    threading.Thread(target=work, daemon=True).start()
    return job_id


def start_job(args, timeout):
    """Background a single ludus command (used by the long lab actions)."""
    return run_job(lambda: core.result_message(core.run(args, timeout)))


def job_status(job_id):
    with _JOBS_LOCK:
        j = _JOBS.get(job_id)
        return dict(j) if j else {"status": "unknown", "message": "That job is no longer tracked."}


def lab_action(lab_id, body):
    check_lab_id(lab_id)
    action = body.get("action")
    simple = {
        "power_on": (["power", "on", "-n", "all", "-r", lab_id], 300),
        "power_off": (["power", "off", "-n", "all", "-r", lab_id], 300),
        "testing_start": (["testing", "start", "-r", lab_id], 1800),
        "testing_stop": (["testing", "stop", "-r", lab_id], 1800),
        "redeploy": (["range", "deploy", "-r", lab_id], 120),
        "abort": (["range", "abort", "-r", lab_id], 120),
    }
    if action in simple:
        args, timeout = simple[action]
    elif action == "snapshot_create":
        name = str(body.get("name") or "")
        problem = core.valid_snapshot_name(name)
        if problem:
            raise ApiError(400, f"Snapshot name: {problem}")
        args, timeout = ["snapshots", "create", name, "-d", str(body.get("description") or "")[:200], "-r", lab_id], 1800
    elif action == "snapshot_revert":
        name = str(body.get("name") or "")
        if core.valid_snapshot_name(name):
            raise ApiError(400, "Pick a snapshot from the list.")
        args, timeout = ["snapshots", "revert", name, "-r", lab_id], 1800
    elif action == "delete":
        if body.get("confirm") != lab_id:
            raise ApiError(400, f"Type {lab_id} exactly to confirm.")
        args, timeout = ["range", "rm-range", "-r", lab_id, "--no-prompt", "--force"], 300
    elif action == "reset_os_password":
        return reset_os_password(lab_id, int(body.get("vmid") or 0),
                                 str(body.get("username") or ""), str(body.get("password") or ""))
    elif action == "reset_domain_password":
        return reset_domain_password(lab_id, int(body.get("vmid") or 0),
                                     str(body.get("username") or ""), str(body.get("password") or ""))
    else:
        raise ApiError(400, "Unknown action.")
    if action in _ASYNC_ACTIONS:
        job_id = start_job(args, timeout)
        return {"message": f"{_ACTION_VERB.get(action, 'Working')} - this runs in the background.",
                "job": job_id}
    try:
        message = core.result_message(core.run(args, timeout))
    except core.LudusError as exc:
        raise ApiError(502, str(exc))
    finally:
        CACHE.drop("ranges")
    return {"message": message}


# Typed confirmation phrases for the destructive node reset.
RESET_PHRASES = {"labs": "delete all labs", "full": "reset everything"}


def reset_node(level, confirm):
    """Validate, then tear everything down in the background. Removing every range
    (and templates) can take minutes - too long to hold the HTTP request open, so
    the destructive work runs as a job the UI polls. 'labs' deletes all ranges;
    'full' also deletes every built template. Only touches Ludus's own objects."""
    if level not in RESET_PHRASES:
        raise ApiError(400, "Unknown reset level.")
    if (confirm or "").strip().lower() != RESET_PHRASES[level]:
        raise ApiError(400, f'Type "{RESET_PHRASES[level]}" exactly to confirm.')
    job_id = run_job(lambda: _do_reset(level)["message"])
    return {"message": "Reset started - it runs in the background.", "job": job_id}


def _do_reset(level):
    labs = templates = 0
    errors = []
    for r in core.list_ranges():
        rid = r.get("rangeID")
        if not rid:
            continue
        try:
            core.run(["range", "rm-range", "-r", rid, "--no-prompt", "--force"], 600)
            labs += 1
        except core.LudusError as exc:
            errors.append(f"lab {rid}: {exc}")
    if level == "full":
        for name, state in template_states().items():
            if state != "ready":   # only remove built templates; leave builds in progress alone
                continue
            try:
                core.run(["templates", "rm", "-n", name], 300)
                templates += 1
            except core.LudusError as exc:
                errors.append(f"template {name}: {exc}")
    CACHE.drop("ranges")
    CACHE.drop("templates")
    parts = [f"{labs} lab{'s' if labs != 1 else ''}"]
    if level == "full":
        parts.append(f"{templates} template{'s' if templates != 1 else ''}")
    msg = "Removed " + " and ".join(parts) + "."
    if errors:
        msg += f" {len(errors)} couldn't be removed - see the Ludus logs."
    return {"message": msg, "labs": labs, "templates": templates, "errors": errors[:5]}


# Catalogue refresh runs in the background: `ludus source sync` pulls from every
# registered source (the external GOAD source included), which can take minutes -
# far longer than an HTTP request should stay open. We sync each source in turn so
# the UI can poll /api/refresh (GET) and show which source it's on. POST starts it.
_refresh_lock = threading.Lock()
_refresh_state = {"running": False, "phase": "idle", "started_at": 0, "finished_at": 0,
                  "error": None, "sources": [], "total": 0, "done": 0}


def _refresh_set(**kw):
    with _refresh_lock:
        _refresh_state.update(kw)


def _refresh_source_status(i, status):
    with _refresh_lock:
        if 0 <= i < len(_refresh_state["sources"]):
            _refresh_state["sources"][i]["status"] = status
            _refresh_state["done"] = sum(1 for s in _refresh_state["sources"] if s["status"] in ("done", "error"))


def _refresh_work():
    err = None
    try:
        _refresh_set(phase="listing")
        try:
            raw = core.ludus_json("source", "list") or []
            ids = [s.get("sourceID") or s.get("name") for s in raw if isinstance(s, dict)]
            ids = [i for i in ids if i]
        except Exception:   # noqa: BLE001 - fall back to a single all-sources sync
            ids = []
        if ids:
            with _refresh_lock:
                _refresh_state["sources"] = [{"id": i, "status": "pending"} for i in ids]
                _refresh_state["total"] = len(ids)
            _refresh_set(phase="syncing")
            failed = []
            for i, sid in enumerate(ids):
                _refresh_source_status(i, "syncing")
                try:
                    core.run(["source", "sync", sid], 600)
                    _refresh_source_status(i, "done")
                except Exception:   # noqa: BLE001 - note the failure, keep going
                    failed.append(sid)
                    _refresh_source_status(i, "error")
            if failed and len(failed) == len(ids):
                err = f"Couldn't sync any source (first failure: {failed[0]})."
        else:
            _refresh_set(phase="syncing", total=0)
            core.run(["source", "sync"], 900)
        _refresh_set(phase="caching")
        CACHE.drop("blueprints", "templates")
    except Exception as exc:   # noqa: BLE001 - record any failure for the status line
        err = str(exc)
    with _refresh_lock:
        _refresh_state.update({"running": False, "finished_at": time.time(),
                               "error": err, "phase": "error" if err else "done"})


def refresh_status():
    """A snapshot of the current/last refresh, with a human status line."""
    with _refresh_lock:
        s = dict(_refresh_state)
        s["sources"] = [dict(x) for x in _refresh_state["sources"]]
    now = time.time()
    s["elapsed"] = int((s["finished_at"] or now) - s["started_at"]) if s["started_at"] else 0
    if s["running"]:
        if s["phase"] == "listing":
            s["message"] = "Checking registered sources\u2026"
        elif s["phase"] == "syncing" and s["total"]:
            s["message"] = f"Syncing sources ({s['done']}/{s['total']})\u2026"
        elif s["phase"] == "syncing":
            s["message"] = "Syncing sources from upstream\u2026"
        elif s["phase"] == "caching":
            s["message"] = "Refreshing the catalogue\u2026"
        else:
            s["message"] = "Starting\u2026"
    elif s["error"]:
        s["message"] = s["error"]
    elif s["finished_at"]:
        s["message"] = "Catalogue up to date."
    else:
        s["message"] = ""
    return s


def refresh_sources():
    """Start a source sync in the background (or return the running one) at once."""
    with _refresh_lock:
        if _refresh_state["running"]:
            already = True
        else:
            already = False
            _refresh_state.update({"running": True, "phase": "starting", "started_at": time.time(),
                                   "finished_at": 0, "error": None, "sources": [], "total": 0, "done": 0})
    if not already:
        threading.Thread(target=_refresh_work, daemon=True).start()
    return refresh_status()


# When a template was first seen building, so we can show elapsed/estimated
# progress. In-memory: a web-service restart just restarts the estimate.
_BUILD_SINCE = {}


def templates_payload():
    states = template_states()
    known = {t for entries in core.OS_CATALOGS.values() for _, t in entries}
    now = time.time()
    installed = []
    for name, state in sorted(states.items(), key=lambda kv: core.os_label(kv[0])):
        row = {"template": name, "label": core.os_label(name), "state": state}
        if state == "building":
            start = _BUILD_SINCE.setdefault(name, now)
            total = max(60, core.typical_template_minutes(name) * 60)
            elapsed = max(0, int(now - start))
            row["elapsed"] = elapsed
            row["eta"] = total
            # Honest estimate, not a real packer %. Hold at 95 until it's ready.
            row["pct"] = min(95, int(elapsed * 100 / total))
        else:
            _BUILD_SINCE.pop(name, None)
        installed.append(row)
    extra = [{"template": t, "label": core.os_label(t)} for t in sorted(known - set(states), key=core.os_label)]
    return {"templates": installed, "available": extra}


def start_templates(body):
    states = core.template_states()
    if body.get("all"):
        names = [n for n, s in states.items() if s == "not built"]
        if not names:
            return {"message": "Every installed template is already built or building."}
    else:
        names = [str(n) for n in body.get("templates") or []]
        known = {t for entries in core.OS_CATALOGS.values() for _, t in entries} | set(states)
        if not names or not all(TEMPLATE_NAME_RE.match(n) and n in known for n in names):
            raise ApiError(400, "Pick templates from the list.")
    try:
        message = core.start_template_builds(names, states)
    except core.LudusError as exc:
        raise ApiError(502, str(exc))
    finally:
        CACHE.drop("templates")
    return {"message": message}



# --------------------------------------------------------------------------
# HTTP plumbing
# --------------------------------------------------------------------------
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
                               "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
                               "form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
}


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "ludus-lab-web"
    sys_version = ""
    timeout = 60

    def log_message(self, fmt, *args):
        sys.stdout.write("%s %s\n" % (self.client_address[0], fmt % args))
        sys.stdout.flush()

    # ---- responses
    def _send(self, status, body=b"", ctype="application/json", headers=None):
        self.send_response(status)
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status, payload, headers=None):
        self._send(status, json.dumps(payload, default=str).encode(), "application/json", headers)

    def _error(self, status, message, **extra):
        self._json(status, {"error": message, **extra})

    # ---- request helpers
    def _cookie(self, name):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == name:
                return v
        return None

    def _user(self):
        return session_user(self._cookie(COOKIE))

    def _is_admin(self):
        return session_admin(self._cookie(COOKIE))

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise ApiError(413, "Request too large.")
        raw = self.rfile.read(length) if length else b"{}"
        self._body_read = True
        try:
            data = json.loads(raw.decode() or "{}")
        except ValueError:
            raise ApiError(400, "Request body isn't valid JSON.")
        if not isinstance(data, dict):
            raise ApiError(400, "Request body must be a JSON object.")
        return data

    def _same_origin(self):
        if self.headers.get("X-Lab-Request") != "1":
            return False
        origin = self.headers.get("Origin")
        if origin:
            return urllib.parse.urlparse(origin).netloc == self.headers.get("Host")
        return True

    def _cookie_header(self, token, max_age):
        secure = "" if PLAIN_HTTP else " Secure;"
        return f"{COOKIE}={token}; Path=/; HttpOnly;{secure} SameSite=Strict; Max-Age={max_age}"

    # ---- routing
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/ca.crt":
            return self._send_ca()
        if not path.startswith("/api/"):
            return self._static(path)
        self._api("GET", path)

    def do_POST(self):
        try:
            path = urllib.parse.urlparse(self.path).path
            if not path.startswith("/api/"):
                return self._error(404, "Not found.")
            if not self._same_origin():
                return self._error(403, "Request blocked: it didn't come from this page.")
            self._api("POST", path)
        finally:
            self._drain_body()

    def do_DELETE(self):
        try:
            path = urllib.parse.urlparse(self.path).path
            if not path.startswith("/api/"):
                return self._error(404, "Not found.")
            if not self._same_origin():
                return self._error(403, "Request blocked: it didn't come from this page.")
            self._api("DELETE", path)
        finally:
            self._drain_body()

    def _drain_body(self):
        # Read any request body the handler didn't consume. We serve HTTP/1.0 and
        # close the socket after each response; closing it while an unread body
        # still sits in the receive buffer makes the OS send a TCP RST instead of
        # a clean FIN, which the browser reports as a failed fetch ("Can't reach
        # the lab builder"). Draining first guarantees a clean close. (A handler
        # that already read the body via _body() sets _body_read, so we skip.)
        if getattr(self, "_body_read", False):
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            return
        remaining = min(length, MAX_BODY)
        while remaining > 0:
            chunk = self.rfile.read(min(remaining, 65536))
            if not chunk:
                break
            remaining -= len(chunk)

    def _send_ca(self):
        # The local CA's public certificate, offered for download so it can be
        # installed as trusted on phones and laptops. This is only the public
        # cert - the CA's private key lives in a root-only file and is never
        # served. No sign-in required: a public cert is safe to hand out.
        try:
            with open(CA, "rb") as fh:
                body = fh.read()
        except OSError:
            return self._error(404, "No certificate authority has been set up on this node.")
        self._send(200, body, "application/x-x509-ca-cert",
                   headers={"Content-Disposition": 'attachment; filename="lab-builder-ca.crt"'})

    def _static(self, path):
        if path in ("/", "/index.html"):
            path = "/index.html"
        elif not path.startswith("/static/"):
            path = "/index.html"  # single-page app
        rel = path[len("/static/"):] if path.startswith("/static/") else "index.html"
        full = os.path.realpath(os.path.join(STATIC_DIR, rel))
        if not full.startswith(os.path.realpath(STATIC_DIR) + os.sep) or not os.path.isfile(full):
            return self._error(404, "Not found.")
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if full.endswith(".woff2"):
            ctype = "font/woff2"
        elif full.endswith(".webmanifest"):
            ctype = "application/manifest+json"
        elif full.endswith(".svg"):
            ctype = "image/svg+xml"
        if ctype.startswith("text/") or ctype in ("application/javascript",):
            ctype += "; charset=utf-8"
        with open(full, "rb") as fh:
            self._send(200, fh.read(), ctype)

    ROUTES = [
        ("GET", r"/api/session", "session", False),
        ("POST", r"/api/login", "login", False),
        ("POST", r"/api/logout", "logout", False),
        ("GET", r"/api/accounts", "accounts", True),
        ("POST", r"/api/accounts", "accounts", True),
        ("DELETE", r"/api/accounts/(?P<username>[^/]+)", "account_delete", True),
        ("POST", r"/api/setup/done", "setup_done", True),
        ("GET", r"/api/overview", "overview", True),
        ("GET", r"/api/catalog", "catalog", True),
        ("GET", r"/api/gen/domain", "gen_domain", True),
        ("POST", r"/api/plan", "plan", True),
        ("POST", r"/api/build", "build", True),
        ("GET", r"/api/labs", "labs", True),
        ("GET", r"/api/labs/(?P<id>[^/]+)", "lab", True),
        ("GET", r"/api/labs/(?P<id>[^/]+)/stats", "lab_stats", True),
        ("GET", r"/api/labs/(?P<id>[^/]+)/log", "lab_log", True),
        ("GET", r"/api/labs/(?P<id>[^/]+)/errors", "lab_errors", True),
        ("GET", r"/api/labs/(?P<id>[^/]+)/snapshots", "lab_snapshots", True),
        ("POST", r"/api/labs/(?P<id>[^/]+)/action", "lab_action", True),
        ("GET", r"/api/templates", "templates", True),
        ("GET", r"/api/templates/log", "templates_log", True),
        ("POST", r"/api/templates/build", "templates_build", True),
        ("GET", r"/api/wireguard", "wireguard", True),
        ("GET", r"/api/updates", "updates", True),
        ("GET", r"/api/about", "about", True),
        ("GET", r"/api/cert", "cert", True),
        ("GET", r"/api/mcp", "mcp", True),
        ("GET", r"/api/red", "red", True),
        ("GET", r"/api/red/report", "red_report", True),
        ("POST", r"/api/update", "update", True),
        ("POST", r"/api/refresh", "refresh", True),
        ("GET", r"/api/refresh", "refresh_status", True),
        ("POST", r"/api/reset", "reset", True),
        ("GET", r"/api/activity", "activity", True),
        ("GET", r"/api/health", "health", True),
        ("GET", r"/api/jobs/(?P<job_id>[0-9a-f]+)", "job", True),
    ]

    def _api(self, method, path):
        for verb, pattern, name, needs_auth in self.ROUTES:
            m = re.fullmatch(pattern, path)
            if verb == method and m:
                break
        else:
            return self._error(404, "Not found.")
        user = self._user()
        if needs_auth and not user:
            return self._error(401, "Sign in first.")
        try:
            getattr(self, "api_" + name)(user=user, **m.groupdict())
        except ApiError as exc:
            self._error(exc.status, str(exc), **exc.extra)
        except core.LudusError as exc:
            self._error(502, str(exc))
        except Exception as exc:  # keep the server up; report the problem
            self.log_message("error in %s: %r", path, exc)
            self._error(500, "Something went wrong on the server. Check: journalctl -u ludus-lab-web")

    # ---- endpoints
    def api_session(self, user):
        if not user:
            return self._error(401, "Sign in first.")
        admin = self._is_admin()
        self._json(200, {"user": user, "admin": admin, "version": core.VERSION,
                         "node": socket.gethostname(), "first_run": admin and first_run()})

    def api_login(self, user):
        ip = self.client_address[0]
        if too_many_failures(ip):
            return self._error(429, "Too many failed sign-ins. Wait a few minutes and try again.")
        body = self._body()
        username = str(body.get("username") or "").strip()
        password = str(body.get("password") or "")
        if not username or not password:
            return self._error(400, "Enter your username and password.")
        # A bare username that matches an account the admin created signs in locally.
        bare = username.lower()
        accounts = load_accounts()
        if "@" not in username and bare in accounts:
            if verify_password(password, accounts[bare].get("password") or {}):
                with FAILURES_LOCK:
                    FAILURES.pop(ip, None)
                token = new_session(bare, admin=False)
                return self._json(200, {"user": bare, "admin": False}, {"Set-Cookie": self._cookie_header(token, SESSION_TTL)})
            note_failure(ip)
            return self._error(401, "That username and password weren't accepted.")
        # Otherwise it's the Proxmox admin path (root or a Ludus admin).
        full = username if "@" in username else f"{username}@pam"
        if full not in allowed_users():
            note_failure(ip)
            return self._error(401, "Sign in with root, your Ludus admin account, or an account your admin set up.")
        try:
            accepted = proxmox_check(full, password)
        except ValueError as exc:
            return self._error(502, str(exc))
        if not accepted:
            note_failure(ip)
            return self._error(401, "That username and password weren't accepted.")
        with FAILURES_LOCK:
            FAILURES.pop(ip, None)
        token = new_session(full, admin=True)
        self._json(200, {"user": full, "admin": True}, {"Set-Cookie": self._cookie_header(token, SESSION_TTL)})

    def api_accounts(self, user):
        if not self._is_admin():
            raise ApiError(403, "Only the admin account can manage sign-ins.")
        if self.command == "POST":
            body = self._body()
            return self._json(200, create_account(body.get("username"), body.get("password")))
        self._json(200, {"accounts": list_accounts()})

    def api_account_delete(self, user, username):
        if not self._is_admin():
            raise ApiError(403, "Only the admin account can manage sign-ins.")
        self._json(200, delete_account(urllib.parse.unquote(username)))

    def api_setup_done(self, user):
        if not self._is_admin():
            raise ApiError(403, "Only the admin account can dismiss the setup page.")
        mark_setup_done()
        self._json(200, {"ok": True})

    def api_logout(self, user):
        token = self._cookie(COOKIE)
        with SESSIONS_LOCK:
            SESSIONS.pop(token, None)
        self._json(200, {"ok": True}, {"Set-Cookie": self._cookie_header("", 0)})

    def api_overview(self, user):
        total, avail = core.host_memory_gb()
        states = template_states()
        counts = {"ready": 0, "building": 0, "not built": 0}
        for s in states.values():
            counts[s] = counts.get(s, 0) + 1
        storage = None
        cpu = None
        uptime = None
        running = None
        if pve_enabled():
            try:
                pool = pve_vm_pool()
                if pool and pool.get("total"):
                    gb = 1024 ** 3
                    storage = {"name": pool.get("name"),
                               "total": round(pool["total"] / gb, 1),
                               "available": round((pool.get("avail") or 0) / gb, 1)}
            except ProxmoxError:
                storage = None
            try:
                st = pve_node_status()
                if st:
                    info = st.get("cpuinfo") or {}
                    la = st.get("loadavg") or []
                    cpu = {"usage": round((st.get("cpu") or 0) * 100, 1),
                           "cores": info.get("cpus") or info.get("cores"),
                           "load1": round(float(la[0]), 2) if la else None}
                    uptime = st.get("uptime")
            except (ProxmoxError, ValueError, TypeError):
                cpu = None
            try:
                qvms = CACHE.get("pve:qemu", 5, lambda: pve_request("GET", f"/nodes/{pve_node()}/qemu") or [])
                running = sum(1 for v in qvms if v.get("status") == "running")
            except ProxmoxError:
                running = None
        self._json(200, {"node": pve_node(), "version": core.VERSION,
                         "memory": {"total": total, "available": avail}, "templates": counts,
                         "storage": storage, "cpu": cpu, "uptime": uptime, "running_vms": running,
                         "monitoring": pve_enabled(), "labs": len(ranges())})

    def api_lab_stats(self, user, id):
        self._json(200, lab_stats(id))

    def api_catalog(self, user):
        self._json(200, catalog_payload())

    def api_updates(self, user):
        self._json(200, update_info())

    def api_about(self, user):
        self._json(200, about_info())

    def api_cert(self, user):
        self._json(200, cert_info())

    def api_mcp(self, user):
        self._json(200, mcp_info(self._is_admin()))

    def api_gen_domain(self, user):
        self._json(200, {"value": core.themed_domain()})

    def api_red(self, user):
        self._json(200, red_overview())

    def api_red_report(self, user):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        rid = (q.get("range") or [""])[0]
        op = (q.get("op") or [""])[0]
        if not rid or not op:
            raise ApiError(400, "Need a range and an operation id.")
        self._json(200, operation_report(rid, op))

    def api_update(self, user):
        if not self._is_admin():
            raise ApiError(403, "Only the admin account can update this install.")
        self._json(200, trigger_update())

    def api_refresh(self, user):
        self._json(200, refresh_sources())

    def api_refresh_status(self, user):
        self._json(200, refresh_status())

    def api_reset(self, user):
        if not self._is_admin():
            raise ApiError(403, "Only the admin account can reset the node.")
        body = self._body()
        level = str((body or {}).get("level") or "")
        try:
            result = reset_node(body.get("level"), body.get("confirm"))
        except Exception as exc:
            record_activity(user, "reset:" + level, "node", False, str(exc))
            raise
        record_activity(user, "reset:" + level, "node", True, result.get("message") if isinstance(result, dict) else "")
        self._json(200, result)

    def api_plan(self, user):
        self._json(200, plan_payload(self._body()))

    def api_build(self, user):
        body = self._body()
        target = str((body or {}).get("range_id") or (body or {}).get("blueprint") or "")
        try:
            result = build_lab(body)
        except Exception as exc:
            record_activity(user, "build", target, False, str(exc))
            raise
        record_activity(user, "build", result.get("range_id") or target, True, result.get("message"))
        self._json(200, result)

    def api_activity(self, user):
        self._json(200, {"items": activity_log()})

    def api_health(self, user):
        self._json(200, health_report())

    def api_labs(self, user):
        self._json(200, labs_payload())

    def api_lab(self, user, id):
        self._json(200, lab_detail(id))

    def api_lab_log(self, user, id):
        check_lab_id(id)
        self._json(200, {"text": log_text(("range", "logs", "-r", id, "-t", "400"))})

    def api_lab_errors(self, user, id):
        check_lab_id(id)
        try:
            text = core.clean_output(core.ludus("range", "errors", "-r", id, timeout=60))
        except core.LudusError as exc:
            text = str(exc)
        self._json(200, {"text": text or "No errors recorded for the last build."})

    def api_lab_snapshots(self, user, id):
        self._json(200, snapshots_payload(id))

    def api_lab_action(self, user, id):
        body = self._body()
        action = str((body or {}).get("action") or "action")
        try:
            result = lab_action(id, body)
        except Exception as exc:
            record_activity(user, action, id, False, str(exc))
            raise
        record_activity(user, action, id, True, result.get("message") if isinstance(result, dict) else "")
        self._json(200, result)

    def api_job(self, user, job_id):
        self._json(200, job_status(job_id))

    def api_templates(self, user):
        self._json(200, templates_payload())

    def api_templates_log(self, user):
        self._json(200, {"text": template_log()})

    def api_templates_build(self, user):
        self._json(200, start_templates(self._body()))

    def api_wireguard(self, user):
        try:
            conf = core.ludus("user", "wireguard", timeout=60)
        except core.LudusError as exc:
            raise ApiError(502, f"Couldn't get the WireGuard config: {exc}")
        self._send(200, conf.encode(), "text/plain; charset=utf-8",
                   {"Content-Disposition": 'attachment; filename="ludus-wireguard.conf"'})


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    ssl_ctx = None

    def finish_request(self, request, client_address):
        # Runs in the per-connection thread, so a slow TLS handshake can't stall other visitors.
        if self.ssl_ctx:
            request.settimeout(30)
            try:
                request = self.ssl_ctx.wrap_socket(request, server_side=True)
            except (ssl.SSLError, OSError):
                return
        super().finish_request(request, client_address)

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionError, ssl.SSLError, TimeoutError)):
            return
        super().handle_error(request, client_address)


def main():
    try:
        core.check_connection()
    except core.LudusError as exc:
        print(f"Warning: {exc}", file=sys.stderr)
    httpd = Server((BIND, PORT), Handler)
    scheme = "http"
    if not PLAIN_HTTP:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(CERT, KEY)
        httpd.ssl_ctx = ctx
        scheme = "https"
    print(f"Lab launcher web GUI {core.VERSION} listening on {scheme}://{BIND}:{PORT}", flush=True)
    threading.Thread(target=_health_sampler, daemon=True).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
