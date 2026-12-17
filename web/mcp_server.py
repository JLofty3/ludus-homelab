#!/usr/bin/env python3
"""
Lab builder MCP server.

Exposes the lab builder's actions as MCP tools so an assistant (Claude Desktop
over your LAN, via a custom connector / mcp-remote) can list the catalogue,
plan a lab, build it, check on it and tear it down - by calling tools, not by
clicking the GUI. All the real work still goes through lib/labcore.py and the
web layer's own planning helpers, so the MCP path and the GUI path stay in
lock-step and the node keeps doing the validating.

It speaks Streamable HTTP (the current remote-MCP transport) and runs as its own
unprivileged systemd service alongside the web GUI, sharing the same TLS cert.
Every request must carry a bearer token (LAB_MCP_TOKEN); the token is minted by
setup.sh and printed with the connector instructions.

Settings come from environment variables (see setup.sh):
  LAB_MCP_BIND, LAB_MCP_PORT     where to listen (0.0.0.0:8444)
  LAB_MCP_TOKEN                  the bearer token callers must present
  LAB_MCP_PATH                   the HTTP path to serve MCP on (default /mcp)
  LAB_WEB_CERT, LAB_WEB_KEY      TLS certificate and key (shared with the GUI)
  LAB_MCP_PLAIN_HTTP=1           serve plain HTTP (testing only)
"""

import os
import secrets
import sys
import urllib.parse

HERE = os.path.dirname(os.path.realpath(__file__))
for _candidate in (os.environ.get("LAB_LIB"), os.path.join(HERE, "..", "lib"), "/opt/ludus-homelab/lib"):
    if _candidate and os.path.isfile(os.path.join(_candidate, "labcore.py")):
        sys.path.insert(0, os.path.abspath(_candidate))
        break
sys.path.insert(0, HERE)  # so we can reuse the web layer's planning helpers

import labcore as core      # noqa: E402
import server as web        # noqa: E402  (import-safe: its main() is guarded)

BIND = os.environ.get("LAB_MCP_BIND", "0.0.0.0")
PORT = int(os.environ.get("LAB_MCP_PORT", "8444"))
PATH = os.environ.get("LAB_MCP_PATH", "/mcp")
TOKEN = os.environ.get("LAB_MCP_TOKEN", "")
CERT = os.environ.get("LAB_WEB_CERT", "/etc/ludus-lab/tls/cert.pem")
KEY = os.environ.get("LAB_WEB_KEY", "/etc/ludus-lab/tls/key.pem")
PLAIN_HTTP = os.environ.get("LAB_MCP_PLAIN_HTTP") == "1"


# --------------------------------------------------------------------------
# Errors surfaced to the model are plain strings; anything from labcore/web is
# wrapped so a failure reads as a sentence, not a stack trace.
# --------------------------------------------------------------------------
class ToolError(Exception):
    pass


def _guard(fn, *a, **k):
    try:
        return fn(*a, **k)
    except web.ApiError as exc:
        raise ToolError(getattr(exc, "message", str(exc)))
    except core.LudusError as exc:
        raise ToolError(f"Ludus error: {exc}")


# --------------------------------------------------------------------------
# The MCP app. FastMCP speaks the protocol for us; we only describe tools.
# A bearer-token verifier makes the server an OAuth2.1 resource server: it
# checks the token it's handed and never issues one.
# --------------------------------------------------------------------------
def build_app():
    # mcp 2.x: FastMCP was renamed MCPServer; host/port/transport options moved
    # to streamable_http_app() (see main). Auth is done here with a small bearer
    # guard rather than the SDK's OAuth flow, so a static LAN token works with
    # mcp-remote's --header and nothing tries to negotiate OAuth.
    from mcp.server.mcpserver import MCPServer
    mcp = MCPServer(
        "ludus-lab-builder",
        version=core.VERSION,
        instructions=(
            "Build and manage Ludus cyber-range labs on this Proxmox node. "
            "Call list_labs to see the catalogue and each lab's options, plan_lab "
            "to validate a choice and get the build plan (RAM, templates, time), "
            "then build_lab to deploy it. Use list_ranges / range_status to follow "
            "a build and destroy_lab to tear one down. Always plan_lab before "
            "build_lab and report the plan's warnings to the user first."
        ),
    )
    register_tools(mcp)
    return mcp


def _bearer_guard(app, token):
    """Wrap an ASGI app so every HTTP request must carry Authorization: Bearer
    <token>. No OAuth metadata is advertised, so a client just presents the
    static token as a header. A missing/wrong token gets a plain 401."""
    async def guarded(scope, receive, send):
        if scope.get("type") == "http" and token:
            headers = dict(scope.get("headers") or [])
            auth = headers.get(b"authorization", b"").decode("latin-1")
            presented = auth[7:] if auth[:7].lower() == "bearer " else ""
            if not (presented and secrets.compare_digest(presented, token)):
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"text/plain; charset=utf-8")]})
                await send({"type": "http.response.body", "body": b"Unauthorized"})
                return
        await app(scope, receive, send)
    return guarded


def register_tools(mcp):
    # ---- Read-only: catalogue, capacity, status ----------------------------
    @mcp.tool()
    def list_labs() -> dict:
        """List the lab catalogue: every blueprint with its title, blurb, the
        options you can set (field schema) and its base size. Start here to see
        what can be built and what each lab accepts."""
        return _guard(web.catalog_payload)

    @mcp.tool()
    def node_status() -> dict:
        """The node's current capacity and what's running: total/free RAM,
        the labs (ranges) that exist and their state, and template build states.
        Check this before planning a big lab."""
        total, avail = core.host_memory_gb()
        return {
            "memory_gb": {"total": total, "available": avail},
            "ranges": _guard(web.labs_payload),
            "templates": _guard(core.template_states),
        }

    @mcp.tool()
    def list_ranges() -> list:
        """The labs that currently exist on the node, with their deploy state."""
        return _guard(web.labs_payload)

    @mcp.tool()
    def range_status(range_id: str) -> dict:
        """Deploy state and machine list for one lab, by its range id."""
        rid = _clean_id(range_id)
        for r in _guard(web.labs_payload):
            if r.get("id") == rid or r.get("range_id") == rid:
                return r
        raise ToolError(f"No lab called {rid!r}. Use list_ranges to see what exists.")

    # ---- Plan, build, destroy ---------------------------------------------
    @mcp.tool()
    def plan_lab(blueprint: str, options: dict | None = None,
                 addons: list | None = None, ram_profile: str = "standard") -> dict:
        """Validate a lab choice and return the build plan WITHOUT building:
        the machines and network, RAM needed vs free, templates that must be
        built first, missing roles, a time estimate and any warnings. Call this
        before build_lab and show the user the warnings. `blueprint` is a
        catalogue blueprint id; `options` are its fields from list_labs."""
        body = {"blueprint": blueprint, "options": options or {},
                "addons": addons or [], "ram_profile": ram_profile}
        return _guard(web.plan_payload, body)

    @mcp.tool()
    def build_lab(blueprint: str, range_id: str, name: str = "",
                  options: dict | None = None, addons: list | None = None,
                  ram_profile: str = "standard") -> dict:
        """Deploy a lab. This starts a real build on the node, so plan_lab first
        and confirm with the user. `range_id` is a short unique id for the new
        lab (see plan_lab's suggested_id). Fails cleanly if templates or roles
        are missing or the id is taken."""
        body = {"blueprint": blueprint, "range_id": _clean_id(range_id),
                "name": name, "options": options or {},
                "addons": addons or [], "ram_profile": ram_profile}
        return _guard(web.build_lab, body)

    @mcp.tool()
    def destroy_lab(range_id: str) -> dict:
        """Tear down a lab and free its resources. Destructive and not
        reversible - confirm with the user first."""
        rid = _clean_id(range_id)
        _guard(core.ludus, "range", "rm-range", "-r", rid, "--no-prompt", "--force")
        return {"range_id": rid, "message": f"Teardown started for {rid}."}

    # ---- Adversary emulation: hand off to the installed frameworks ---------
    # ---- Red side: drive a detection lab's CALDERA server --------------------
    @mcp.tool()
    def red_status() -> dict:
        """Where the red side stands across your detection labs: each CALDERA
        server, whether it's reachable from the node, and its current operations.
        Check this before starting or stopping an emulation."""
        return _guard(web.red_overview)

    @mcp.tool()
    def list_adversary_profiles(range_id: str) -> list:
        """CALDERA's built-in adversary profiles (ordered ATT&CK technique chains,
        some modelled on real groups) for a detection lab - pick one to run."""
        url = _caldera_url(range_id)
        data = _guard(web.caldera_request, url, "GET", "/api/v2/adversaries")
        return [{"id": a.get("adversary_id"), "name": a.get("name"),
                 "description": a.get("description")} for a in (data or [])]

    @mcp.tool()
    def start_operation(range_id: str, adversary_id: str, name: str = "") -> dict:
        """Start a CALDERA operation: run an adversary profile autonomously against
        the agents in a detection lab, so there's activity for the user to detect.
        This runs real emulation in the isolated range - confirm with the user
        first, then watch it with red_status."""
        url = _caldera_url(range_id)
        body = {"name": name or ("op-" + adversary_id[:8]),
                "adversary": {"adversary_id": adversary_id},
                "auto_close": False, "state": "running"}
        op = _guard(web.caldera_request, url, "POST", "/api/v2/operations", body)
        return {"started": True, "operation": op.get("name"), "id": op.get("id")}

    @mcp.tool()
    def stop_operation(range_id: str, operation_id: str) -> dict:
        """Stop a running CALDERA operation in a detection lab."""
        url = _caldera_url(range_id)
        _guard(web.caldera_request, url, "PATCH",
               "/api/v2/operations/" + urllib.parse.quote(str(operation_id), safe=""),
               {"state": "finished"})
        return {"stopped": True, "id": operation_id}

    @mcp.tool()
    def list_abilities(range_id: str, tactic: str = "", platform: str = "windows") -> list:
        """List the ATT&CK techniques (CALDERA abilities) available on a detection
        lab's CALDERA, optionally filtered by tactic (e.g. 'persistence',
        'lateral-movement', 'credential-access', 'discovery') and platform. Use it
        to see what you could drill for a given tactic before running it."""
        url = _caldera_url(range_id)
        data = _guard(web.caldera_request, url, "GET", "/api/v2/abilities")
        want = (tactic or "").strip().lower().replace(" ", "-")
        out = []
        for a in (data or []):
            tac = (a.get("tactic") or "").lower()
            if want and tac != want:
                continue
            if platform and not _ability_supports(a, platform):
                continue
            out.append({"ability_id": a.get("ability_id"), "name": a.get("name"), "tactic": tac,
                        "technique_id": a.get("technique_id"), "technique": a.get("technique_name")})
        return out

    @mcp.tool()
    def run_tactic(range_id: str, tactic: str, name: str = "", limit: int = 25) -> dict:
        """Build and run a CALDERA operation focused on one ATT&CK tactic: pick the
        Windows abilities on this lab's CALDERA that match the tactic, assemble a
        custom adversary from them, and start an operation against the range's
        agents. Ideal for drilling a specific gap like 'persistence'. This runs
        real emulation in the isolated range - confirm with the user, then follow
        it with red_status / operation_detail."""
        import uuid
        url = _caldera_url(range_id)
        data = _guard(web.caldera_request, url, "GET", "/api/v2/abilities")
        want = (tactic or "").strip().lower().replace(" ", "-")
        ids = [a.get("ability_id") for a in (data or [])
               if (a.get("tactic") or "").lower() == want and _ability_supports(a, "windows")]
        ids = [i for i in ids if i][:max(1, limit)]
        if not ids:
            raise ToolError("No %r abilities for Windows on this CALDERA. Use list_abilities to see "
                            "what tactics it has." % tactic)
        label = name or (tactic.replace("-", " ").title() + " drill")
        adv_id = str(uuid.uuid4())
        _guard(web.caldera_request, url, "POST", "/api/v2/adversaries",
               {"adversary_id": adv_id, "name": label,
                "description": "Built by the lab builder to drill the %s tactic." % tactic,
                "atomic_ordering": ids})
        op = _guard(web.caldera_request, url, "POST", "/api/v2/operations",
                    {"name": label, "adversary": {"adversary_id": adv_id},
                     "auto_close": False, "state": "running"})
        return {"started": True, "tactic": tactic, "techniques": len(ids),
                "operation": op.get("name"), "id": op.get("id")}

    @mcp.tool()
    def operation_detail(range_id: str, operation_id: str) -> dict:
        """What a CALDERA operation has done: its state and the steps run so far
        (ability, status, which agent, technique), so you can report what happened
        and tell the user what to hunt for."""
        url = _caldera_url(range_id)
        op = _guard(web.caldera_request, url, "GET",
                    "/api/v2/operations/" + urllib.parse.quote(str(operation_id), safe=""))
        links = op.get("chain") or op.get("links") or []
        steps = [{"ability": (link.get("ability") or {}).get("name") or link.get("ability_id"),
                  "technique": (link.get("ability") or {}).get("technique_id"),
                  "status": link.get("status"), "agent": link.get("paw")} for link in links][:60]
        return {"operation": op.get("name"), "state": op.get("state"), "steps": steps}

    @mcp.tool()
    def operation_report(range_id: str, operation_id: str) -> dict:
        """The ground-truth ANSWER KEY for a CALDERA operation: an ATT&CK-mapped
        timeline of exactly what ran, when, and on which host, plus the distinct
        tactics and techniques and the (decoded) commands. Use it to grade a blind
        hunt - ideally only after the user has done their own investigation. Pairs
        with run_random_emulation for blind IR drills."""
        return _guard(web.operation_report, _clean_id(range_id), str(operation_id))

    @mcp.tool()
    def operation_hint(range_id: str, operation_id: str, level: int = 1) -> dict:
        """A GRADUATED hint for a CALDERA operation, so a stuck analyst gets just a
        nudge instead of the whole answer. The tool returns ONLY as much as the
        level allows, so there's no risk of over-revealing:
          level 1 - how big it is and which ATT&CK tactics are involved
          level 2 - + which hosts were hit and the rough time window
          level 3 - + the specific techniques (IDs and names)
          level 4 - the full answer key (same as operation_report)
        Start at 1 and climb only as needed."""
        try:
            level = int(level)
        except (TypeError, ValueError):
            level = 1
        level = max(1, min(4, level))
        r = _guard(web.operation_report, _clean_id(range_id), str(operation_id))
        tl = r.get("timeline") or []
        times = [e.get("time") for e in tl if e.get("time")]
        out = {"operation": r.get("operation"), "state": r.get("state"), "level": level,
               "steps": r.get("steps"), "host_count": len(r.get("hosts") or []),
               "tactics": r.get("tactics") or []}
        if level >= 2:
            out["hosts"] = r.get("hosts") or []
            out["time_window"] = ({"first": times[0], "last": times[-1]} if times else {})
        if level >= 3:
            out["techniques"] = r.get("techniques") or []
        if level >= 4:
            out["timeline"] = tl
        out["next"] = ("That's the full answer key — nothing held back."
                       if level >= 4 else f"Still stuck? Ask for a level-{level + 1} hint.")
        return out

    @mcp.tool()
    def run_random_emulation(range_id: str, name: str = "") -> dict:
        """Start a CALDERA operation with a RANDOM adversary profile on this lab -
        a 'blind' incident for IR practice: the user investigates without knowing
        what it is. Ideal to call from a scheduled task so a fresh unknown attack
        is waiting. Returns the operation id; the chosen profile is included for
        your records as 'hidden_adversary' - don't reveal it to the trainee until
        they've investigated (grade them with operation_report). Runs real
        emulation in the isolated range."""
        import random
        url = _caldera_url(range_id)
        advs = _guard(web.caldera_request, url, "GET", "/api/v2/adversaries") or []
        advs = [a for a in advs if a.get("adversary_id")]
        if not advs:
            raise ToolError("No adversary profiles on this CALDERA. Enable the emu plugin or "
                            "add profiles first.")
        pick = random.choice(advs)
        op = _guard(web.caldera_request, url, "POST", "/api/v2/operations",
                    {"name": name or ("blind-" + str(pick.get("adversary_id"))[:8]),
                     "adversary": {"adversary_id": pick["adversary_id"]},
                     "auto_close": False, "state": "running"})
        return {"started": True, "operation": op.get("name"), "id": op.get("id"),
                "hidden_adversary": pick.get("name"),
                "note": "Blind drill: keep 'hidden_adversary' to yourself until the trainee has "
                        "investigated, then reveal it with operation_report."}

    # ---- Snapshots: reset the range cleanly around an emulation --------------
    @mcp.tool()
    def list_snapshots(range_id: str) -> list:
        """The snapshots that exist for a lab (name, description, time, whether
        they include RAM). Snapshot before an emulation and revert after to reset
        the range to a clean state."""
        return _guard(web.snapshots_payload, _clean_id(range_id)).get("snapshots", [])

    @mcp.tool()
    def snapshot_range(range_id: str, name: str = "pre-attack", description: str = "") -> dict:
        """Snapshot every VM in a lab (with RAM) so you can roll back after an
        emulation. Take one before starting an operation; revert_range restores it.
        Runs on the node and can take a minute or two."""
        return _guard(web.lab_action, _clean_id(range_id),
                      {"action": "snapshot_create", "name": name,
                       "description": description or "Before emulation (lab builder)"})

    @mcp.tool()
    def revert_range(range_id: str, name: str = "pre-attack") -> dict:
        """Revert a lab to a snapshot, resetting it to the clean pre-emulation
        state. Destructive to any changes since the snapshot - confirm with the
        user. Use a name from list_snapshots (default 'pre-attack')."""
        return _guard(web.lab_action, _clean_id(range_id),
                      {"action": "snapshot_revert", "name": name})

    @mcp.tool()
    def emulation_info() -> dict:
        """How adversary emulation works in a detection lab: which engines the
        lab can install (Atomic Red Team and/or MITRE CALDERA), and how to drive
        them. The technique and APT content comes from those frameworks' own
        ATT&CK-mapped libraries - this server points at them, it doesn't ship
        its own attack content."""
        return EMULATION_INFO


def _caldera_url(range_id):
    """Resolve a detection lab's CALDERA base URL (and confirm a key is set)."""
    rid = _clean_id(range_id)
    detail = _guard(web.lab_detail, rid)
    cal = next((t for t in detail.get("tools", []) if "CALDERA" in t.get("label", "")), None)
    if not cal:
        raise ToolError("No CALDERA server in lab %r. Build a detection lab with the CALDERA "
                        "engine (or 'both') first." % rid)
    if not web.CALDERA_KEY:
        raise ToolError("No CALDERA key set on the node (LAB_CALDERA_KEY). It's printed in the "
                        "detection lab's CALDERA deploy log.")
    return cal["url"]


def _ability_supports(ability, platform):
    """Whether a CALDERA ability has an executor for the given platform."""
    execs = ability.get("executors") or ability.get("platforms") or []
    if not execs:
        return True
    if isinstance(execs, dict):
        return platform in execs
    return any((e.get("platform") if isinstance(e, dict) else e) == platform for e in execs)


def _clean_id(range_id):
    rid = str(range_id or "").strip()
    if not rid or any(c for c in rid if not (c.isalnum() or c in "-_")):
        raise ToolError("A lab id is letters, numbers, dashes or underscores.")
    return rid


# Static, non-executable description of the emulation options. The actual
# techniques live in the frameworks installed by the detection-lab roles.
EMULATION_INFO = {
    "purpose": "Generate detectable, ATT&CK-mapped activity inside an isolated "
               "range so your SIEM (Wazuh/Elastic), Sysmon and Velociraptor have "
               "something to detect and hunt. Everything stays on the range's "
               "private VLANs.",
    "engines": [
        {"id": "atomic", "name": "Atomic Red Team",
         "what": "Red Canary's library of small, documented, ATT&CK-mapped tests, "
                 "run on a Windows endpoint with Invoke-AtomicTest by technique id. "
                 "Each test documents its own cleanup.",
         "drive": "Run a technique by its ATT&CK id on an endpoint in the range; "
                  "the framework supplies the procedure."},
        {"id": "caldera", "name": "MITRE CALDERA",
         "what": "MITRE's automated emulation platform: a server plus agents that "
                 "chain abilities into operations, including adversary profiles "
                 "modelled on real groups.",
         "drive": "Start an operation from a built-in adversary profile against "
                  "the agents in the range, from CALDERA's own UI/API."},
    ],
    "detection_loop": "After running something, pivot in your SIEM on the matching "
                      "ATT&CK technique id. Atomic Red Team and CALDERA both publish "
                      "the technique-to-data-source mapping; MITRE ATT&CK lists the "
                      "data sources and detections per technique.",
    "safety": "Snapshot the range before a run and revert after, so the lab resets "
              "cleanly. Only ever run against machines inside the range.",
}


def main():
    if not TOKEN and not PLAIN_HTTP:
        print("Refusing to start: LAB_MCP_TOKEN is empty (no auth). "
              "Set a token, or LAB_MCP_PLAIN_HTTP=1 for local testing.", file=sys.stderr)
        sys.exit(1)
    try:
        import uvicorn
        from mcp.server.transport_security import TransportSecuritySettings
    except ImportError:
        print("The MCP SDK / uvicorn isn't installed. Re-run setup.sh with internet "
              "access, or install into the service's venv.", file=sys.stderr)
        sys.exit(1)

    # DNS-rebinding protection: keep it on, limited to the hosts/origins setup.sh
    # knows about (the node IP + hostname). With none configured (local testing)
    # it's off, since there's no node identity to pin to.
    hosts = [h.strip() for h in os.environ.get("LAB_MCP_ALLOWED_HOSTS", "").split(",") if h.strip()]
    origins = [o.strip() for o in os.environ.get("LAB_MCP_ALLOWED_ORIGINS", "").split(",") if o.strip()]
    if hosts or origins:
        sec = TransportSecuritySettings(enable_dns_rebinding_protection=True,
                                        allowed_hosts=hosts or ["*"], allowed_origins=origins or ["*"])
    else:
        sec = TransportSecuritySettings(enable_dns_rebinding_protection=False,
                                        allowed_hosts=[], allowed_origins=[])

    mcp = build_app()
    app = mcp.streamable_http_app(streamable_http_path=PATH, json_response=True,
                                  stateless_http=True, host=BIND, transport_security=sec)
    app = _bearer_guard(app, TOKEN)
    ssl_args = {}
    scheme = "http"
    if not PLAIN_HTTP:
        ssl_args = {"ssl_certfile": CERT, "ssl_keyfile": KEY}
        scheme = "https"
    print(f"Lab builder MCP server {core.VERSION} listening on {scheme}://{BIND}:{PORT}{PATH}", flush=True)
    uvicorn.run(app, host=BIND, port=PORT, log_level="warning", **ssl_args)


if __name__ == "__main__":
    main()
