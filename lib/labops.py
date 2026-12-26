"""What happens to a lab after it's built: the lab check, missions, automatic
power-off, presets and phone alerts.

Only the logic lives here. Anything that touches Ludus, Proxmox or the network is
passed in by web/server.py, so all of this can be tested without a node."""
import base64
import datetime as dt
import ipaddress
import json
import os
import re
import tempfile
import threading
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

import labcore as core


# --------------------------------------------------------------------------
# A small JSON file on disk, safe to update from several threads
# --------------------------------------------------------------------------
class Store:
    def __init__(self, path):
        self.path = path
        self._lock = threading.RLock()

    def read(self):
        with self._lock:
            try:
                with open(self.path) as fh:
                    data = json.load(fh)
                return data if isinstance(data, dict) else {}
            except FileNotFoundError:
                return {}
            except (OSError, ValueError):
                # Unreadable: keep it for inspection rather than overwriting it.
                try:
                    os.replace(self.path, self.path + ".bad")
                except OSError:
                    pass
                return {}

    def update(self, fn):
        """Run fn(data), save what it changed, and return what it returned."""
        with self._lock:
            data = self.read()
            before = json.dumps(data, sort_keys=True)
            out = fn(data)
            if json.dumps(data, sort_keys=True) != before:
                folder = os.path.dirname(self.path) or "."
                fd, tmp = tempfile.mkstemp(dir=folder, prefix="." + os.path.basename(self.path))   # 0600
                with os.fdopen(fd, "w") as fh:
                    json.dump(data, fh)
                os.replace(tmp, self.path)
            return out


# --------------------------------------------------------------------------
# What a lab's config says should be there
# --------------------------------------------------------------------------
def _has(vm, role):
    return any(str(r).split(".")[-1] == role for r in core.role_names(vm))


def _rv(vm, key, default):
    value = (vm.get("role_vars") or {}).get(key)
    return default if value is None else value


# Defaults of the homelab_ad_users role. tests/test_labops.py checks these, and the
# names below, against the role itself, so a mission can't ask for a wrong answer.
AD_COUNT = 25
AD_PASSWORD = "Password123!"
AD_GROUPS = ["IT", "HR", "Finance", "Sales", "Operations"]
AD_SERVICE = "svc-sql"
AD_NO_PREAUTH = "james.smith"
AD_CONTROLLER = "mary.davis"


def domain_plan(cfg):
    """What the domain should be populated with, or None when there isn't one."""
    for vm in core.primary_dcs(cfg):
        if _has(vm, "homelab_ad_users"):
            groups = _rv(vm, "ad_users_groups", AD_GROUPS)
            return {"vm": vm, "count": int(_rv(vm, "ad_users_count", AD_COUNT)),
                    "password": str(_rv(vm, "ad_users_password", AD_PASSWORD)),
                    "groups": groups if isinstance(groups, list) else AD_GROUPS,
                    "vulns": str(_rv(vm, "ad_users_vulns", True)).lower() not in ("false", "no", "0")}
    return None


# role on an endpoint -> (what it is, Windows service, Linux service)
AGENTS = [
    ("ludus_elastic_agent", "Elastic Agent", "Elastic Agent", "elastic-agent"),
    ("ludus_wazuh_agent", "Wazuh agent", "WazuhSvc", None),
    ("homelab_wazuh_agent_linux", "Wazuh agent", None, "wazuh-agent"),
    ("ludus_velociraptor_client", "Velociraptor client", "Velociraptor", "velociraptor_client"),
    ("homelab_sysmon", "Sysmon", "Sysmon*", None),
]


def agents_for(vm):
    """[(label, service)] that should be running on this machine."""
    windows = core.is_windows(vm)
    found = [(label, win if windows else lin) for role, label, win, lin in AGENTS
             if _has(vm, role) and (win if windows else lin)]
    if windows and _has(vm, "ludus_elastic_agent") and _rv(vm, "ludus_elastic_install_sysmon", False) is True:
        found.append(("Sysmon", "Sysmon*"))
    return found


# --------------------------------------------------------------------------
# Scripts the check runs inside the machines
# --------------------------------------------------------------------------
def powershell(script):
    """Arguments that run a PowerShell script with no quoting to get wrong."""
    return ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
            "-EncodedCommand", base64.b64encode(("$ProgressPreference='SilentlyContinue';" + script).encode("utf-16-le")).decode()]


def shell(script):
    return ["/bin/sh", "-c", script]


def _ps_list(items):
    return "@(" + ",".join("'" + str(i).replace("'", "''") + "'" for i in items) + ")"


def windows_probe(services):
    return ("$o=@{services=@{}};foreach($s in " + _ps_list(services) + "){"
            "$g=Get-Service -Name $s -ErrorAction SilentlyContinue|Select-Object -First 1;"
            "$o.services[$s]=if($g){[string]$g.Status}else{'missing'}};"
            "$c=Get-CimInstance Win32_ComputerSystem;"
            "$o.domain=if($c.PartOfDomain){$c.Domain}else{''};"
            # A machine rolled back to an old snapshot can lose the domain's trust.
            "$o.trust=$null;if($c.PartOfDomain -and $c.DomainRole -lt 4){"
            "try{$o.trust=[bool](Test-ComputerSecureChannel -ErrorAction Stop)}catch{}};"
            "$o|ConvertTo-Json -Compress -Depth 4")


def linux_probe(services):
    # `systemctl is-active` prints one word and exits non-zero when it isn't running.
    return "".join(f"echo \"{s}=$(systemctl is-active {s} 2>/dev/null)\"; " for s in services) + "echo up=1"


def domain_probe():
    return ("$ErrorActionPreference='Stop';Import-Module ActiveDirectory;"
            "$u=@(Get-ADUser -Filter 'Enabled -eq $true' -Properties Department,DoesNotRequirePreAuth);"
            "$p=@($u|Where-Object{$_.Department});"
            "$o=@{people=$p.Count;departments=@($p|ForEach-Object{$_.Department}|Sort-Object -Unique).Count;"
            f"nopreauth=[bool]($u|Where-Object{{$_.SamAccountName -eq '{AD_NO_PREAUTH}' -and $_.DoesNotRequirePreAuth}});"
            "spn=$false;control=$false};"
            f"$s=Get-ADUser -Filter \"SamAccountName -eq '{AD_SERVICE}'\" -Properties ServicePrincipalNames;"
            "if($s){$o.spn=@($s.ServicePrincipalNames).Count -gt 0;"
            "$o.control=[bool]((Get-Acl ('AD:\\'+$s.DistinguishedName)).Access|Where-Object{"
            f"$_.ActiveDirectoryRights -match 'GenericAll' -and \"$($_.IdentityReference)\" -like '*\\{AD_CONTROLLER}'}})}};"
            "$o|ConvertTo-Json -Compress")


def owned_probe():
    return ("Import-Module ActiveDirectory;"
            f"(Get-ADUser -Identity '{AD_SERVICE}' -Properties Description).Description")


def last_json(text):
    """The last JSON object printed, ignoring anything a machine chats around it."""
    for line in reversed((text or "").strip().splitlines()):
        line = line.strip().lstrip("\ufeff")
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                return None
    return None


# --------------------------------------------------------------------------
# The lab check. Every result is ok, fail or unknown, and "unknown" is used
# whenever we couldn't look: a check that guesses is worse than no check.
# --------------------------------------------------------------------------
def _result(group, label, status, detail, fix=""):
    return {"group": group, "label": label, "status": status, "detail": detail, "fix": fix}


REBUILD = "Press Rebuild. It keeps your machines and only redoes what's missing."


def _short(name, lab_id):
    name = str(name or "")
    return name[len(lab_id) + 1:] if name.startswith(lab_id + "-") else name


def check_machine(lab_id, live, vm, probe):
    """Checks for one machine. `vm` is its config entry, `live` what Ludus reports."""
    name = _short(live["name"], lab_id)
    if not live.get("on"):
        return [_result("Machines", name, "fail", "Powered off", "Press Power on, then check again.")]
    windows = core.is_windows(vm)
    ports = (5986, 5985, 3389) if windows else (22,)
    answering = any(probe.port(live.get("ip"), p) for p in ports) if live.get("ip") else False
    agents = agents_for(vm)
    try:
        if windows:
            code, out, err = probe.guest(live["id"], powershell(windows_probe([s for _, s in agents])))
            seen = last_json(out)
        else:
            code, out, err = probe.guest(live["id"], shell(linux_probe([s for _, s in agents])))
            seen = {"services": dict(line.split("=", 1) for line in out.splitlines() if "=" in line)}
            seen = seen if seen["services"].get("up") else None
        inside = "" if seen else "The machine answered, but not in a way I understood."
    except Exception as exc:   # noqa: BLE001 - guest agent off, no permission, timeout...
        seen, inside = None, str(exc)

    if answering or seen:
        results = [_result("Machines", name, "ok", "Up and answering")] if answering else [
            _result("Machines", name, "fail", "Running, but not reachable over the network",
                    "Give it a few minutes if it just started. If it stays like this, power it off and on.")]
    else:
        results = [_result("Machines", name, "fail", "Switched on, but not answering at all",
                           "It may still be starting. Open its Console to see what it's doing.")]

    fqdn = str((vm.get("domain") or {}).get("fqdn") or "")
    if not seen:   # say it once, not once for every agent on the machine
        skipped = (["its place in the domain"] if fqdn else []) + ([f"{len(agents)} agent{'s' if len(agents) > 1 else ''}"] if agents else [])
        if skipped:
            results.append(_result("Machines", f"Inside {name}", "unknown", f"Couldn't check {' and '.join(skipped)}. {inside}"))
        return results
    if fqdn:
        label = f"{name} is in the domain"
        if str(seen.get("domain") or "").lower() != fqdn.lower():
            results.append(_result("Domain", label, "fail", f"Not joined to {fqdn}", REBUILD))
        elif seen.get("trust") is False:
            results.append(_result("Domain", label, "fail", f"Joined to {fqdn}, but the domain no longer trusts it",
                                   "This happens when machines are rolled back to different points in time. Roll the "
                                   "whole lab back to one snapshot, or rebuild it."))
        else:
            results.append(_result("Domain", label, "ok", fqdn))
    for label, service in agents:
        what = f"{label} on {name}"
        state = str(seen.get("services", {}).get(service, "")).lower()
        if state in ("running", "active"):
            results.append(_result("Security tools", what, "ok", "Running"))
        else:
            results.append(_result("Security tools", what, "fail", "Not installed" if state == "missing" else "Not running", REBUILD))
    return results


def check_domain(plan, live, probe):
    """Is the domain filled in, and are the planted weaknesses really there?"""
    if not live or not live.get("on"):
        return []   # already reported as a machine that's off
    want = min(plan["count"], 676)
    try:
        code, out, err = probe.guest(live["id"], powershell(domain_probe()))
        seen = last_json(out)
        why = (err or out or "no answer").strip().splitlines()[-1][:160] if not seen else ""
    except Exception as exc:   # noqa: BLE001
        seen, why = None, str(exc)
    if not seen:
        return [_result("Domain", "People and departments", "unknown", f"Couldn't ask the domain controller. {why}")]
    people, depts = int(seen.get("people") or 0), int(seen.get("departments") or 0)
    done = people >= want and depts >= min(len(plan["groups"]), want)
    results = [_result("Domain", "People and departments", "ok" if done else "fail",
                       f"{people} of {want} people in {depts} of {len(plan['groups'])} departments", "" if done else REBUILD)]
    if plan["vulns"]:
        parts = [("service account to crack", seen.get("spn")), ("account without pre-authentication", seen.get("nopreauth")),
                 ("over-generous permission", seen.get("control"))]
        missing = [label for label, there in parts if not there]
        results.append(_result("Domain", "Planted weaknesses", "fail" if missing else "ok",
                               "Missing: " + ", ".join(missing) if missing else f"All {len(parts)} in place", REBUILD if missing else ""))
    return results


def _same_host(a, b):
    return str(a).lower().split(".")[0][:15] == str(b).lower().split(".")[0][:15]   # Windows names stop at 15


def _coverage(group, label, expected, seen, verb):
    quiet = [e for e in expected if not any(_same_host(e, s) for s in seen)]
    heard = len(expected) - len(quiet)
    if not quiet:
        return _result(group, label, "ok", f"{verb} from all {len(expected)}" if len(expected) > 1 else f"{verb} from {expected[0]}")
    return _result(group, label, "fail", f"{verb} from {heard} of {len(expected)}. Nothing from {', '.join(quiet[:6])}",
                   "New machines can take 10 minutes to report in. If it's been longer, press Rebuild.")


def check_tool(tool, probe):
    url = tool["url"]
    parts = urllib.parse.urlsplit(url)
    if parts.scheme == "rdp":
        up = probe.port(tool["ip"], 3389)
    else:
        up = probe.web(url)
    return _result("Security tools", tool["label"], "ok" if up else "fail",
                   "Answering" if up else f"Nothing is answering at {url}",
                   "" if up else "Big tools can take 10 minutes to start. If it's been longer, press Rebuild.")


def check_feeds(cfg, tools, live_by_role, probe):
    """Are the tools receiving anything? A SIEM with no data looks fine from outside."""
    results = []

    def names(role):
        return [str(v.get("hostname")) for v in core.vms(cfg) if _has(v, role)]

    def ask(label, expected, verb, fn):
        if not expected:
            return
        try:
            results.append(_coverage("Security tools", label, expected, fn(), verb))
        except Exception as exc:   # noqa: BLE001
            results.append(_result("Security tools", label, "unknown", f"Couldn't ask it. {exc}"))

    def servers(word):
        return [t for t in tools if t["label"].lower().startswith(word)]

    def gather(found, fn):
        """A lab can have two of a tool, so a machine counts if any of them hears it."""
        hosts, problem = [], None
        for t in found:
            try:
                hosts += fn(t)
            except Exception as exc:   # noqa: BLE001
                problem = exc
        if problem and not hosts:
            raise problem
        return hosts

    if servers("kibana"):
        ask("Logs reaching Elastic", names("ludus_elastic_agent"), "Heard in the last hour",
            lambda: gather(servers("kibana"), lambda t: probe.elastic_hosts(t["ip"], t["username"], t["password"])))
    if servers("wazuh"):
        server = live_by_role.get("wazuh_server_install")

        def wazuh():
            code, out, err = probe.guest(server["id"], shell("/var/ossec/bin/agent_control -l"))
            if code:
                raise ValueError((err or out or "It gave no reason.").strip()[:160])
            return re.findall(r"Name:\s*([^,]+),.*\bActive\b", out)
        if server and server.get("on"):
            ask("Agents connected to Wazuh", names("ludus_wazuh_agent") + names("homelab_wazuh_agent_linux"), "Connected", wazuh)
    if servers("caldera"):
        ask("CALDERA agents", names("homelab_caldera_agent"), "Checking in",
            lambda: gather(servers("caldera"), lambda t: probe.caldera_hosts(t["url"])))
    return results


ORDER = {"Machines": 0, "Domain": 1, "Security tools": 2}


def run_check(lab_id, lab, cfg, probe, progress=lambda done, total: None):
    """Run every check for a lab and return the list, problems first in each group."""
    entries = {str(v.get("vm_name", "")).replace("{{ range_id }}", lab_id): v for v in core.vms(cfg)}
    live = {m["name"]: m for m in lab["vms"] if not m.get("router")}
    results, jobs = [], []
    for router in (m for m in lab["vms"] if m.get("router")):
        results.append(_result("Machines", "Router", "ok" if router["on"] else "fail", "Up" if router["on"] else "Powered off",
                               "" if router["on"] else "Press Power on. Nothing can talk to anything without it."))
    for name, vm in entries.items():
        if name not in live:
            results.append(_result("Machines", _short(name, lab_id), "fail", "Was never created", REBUILD))
        else:
            jobs.append(lambda m=live[name], v=vm: check_machine(lab_id, m, v, probe))
    plan = domain_plan(cfg)
    if plan:
        dc = live.get(str(plan["vm"].get("vm_name", "")).replace("{{ range_id }}", lab_id))
        jobs.append(lambda: check_domain(plan, dc, probe))
    for tool in lab["tools"]:
        jobs.append(lambda t=tool: [check_tool(t, probe)])
    by_role = {str(r).split(".")[-1]: live[n] for n, v in entries.items() if n in live for r in core.role_names(v)}
    jobs.append(lambda: check_feeds(cfg, lab["tools"], by_role, probe))
    done = 0
    progress(done, len(jobs))
    with ThreadPoolExecutor(max_workers=6) as pool:
        for part in pool.map(lambda job: job(), jobs):
            results += part
            done += 1
            progress(done, len(jobs))
    bad_first = {"fail": 0, "unknown": 1, "ok": 2}
    results.sort(key=lambda r: (ORDER.get(r["group"], 9), bad_first[r["status"]]))
    return results


def summarise(results, now, took):
    count = {s: sum(r["status"] == s for r in results) for s in ("ok", "fail", "unknown")}
    return {"ts": now, "took": round(took), "results": results, "passed": count["ok"], "failed": count["fail"],
            "unknown": count["unknown"], "total": len(results),
            "status": "fail" if count["fail"] else "ok" if count["ok"] else "unknown"}


# --------------------------------------------------------------------------
# Missions. Answers never leave the server until a mission is solved.
# --------------------------------------------------------------------------
HINT_COST = 0.2


def missions_for(cfg, can_look_inside=True):
    """The missions this lab can really support, in playing order."""
    out = []

    def add(mid, track, title, points, brief, hints, answers=None, live=None, placeholder="", learn=""):
        out.append({"id": mid, "track": track, "title": title, "points": points, "brief": brief, "hints": hints,
                    "answers": answers, "live": live, "placeholder": placeholder, "learn": learn})

    plan = domain_plan(cfg)
    roles = {str(r).split(".")[-1] for v in core.vms(cfg) for r in core.role_names(v)}
    siem = "Kibana" if "ludus_elastic_container" in roles else "Wazuh" if "wazuh_server_install" in roles else None
    if plan:
        n, groups = min(plan["count"], 676), plan["groups"]
        if groups:
            i = groups.index("Finance") if "Finance" in groups else 0
            staff = n // len(groups) + (1 if i < n % len(groups) else 0)
            add("crowd", "Attack the domain", "Count the crowd", 50,
                f"Sign in as an ordinary user (Connect on any machine has the login) and ask the directory who works here. "
                f"How many people are in {groups[i]}?",
                ["Any domain account can read almost the whole directory. That's normal, and it's why attackers only need one login.",
                 f'On a Windows machine in the lab, this lists a department: net group "{groups[i]}" /domain'],
                [str(staff)], placeholder="A number", learn="ATT&CK T1087.002, Domain Account Discovery")
    if plan and plan["vulns"]:
        add("odd-one", "Attack the domain", "The odd one out", 100,
            "One account isn't a person. It runs a database, and it has a service name registered in the directory. What's its username?",
            ["Accounts that run services carry a Service Principal Name (SPN). Search the directory for accounts that have one.",
             "On a Windows machine in the lab, setspn -Q */* lists them all. Skip krbtgt and anything that's a computer."],
            [AD_SERVICE], placeholder="Username", learn="Accounts with an SPN are the starting point for Kerberoasting")
        add("crack", "Attack the domain", "Crack the service account", 200,
            "Anyone in the domain can ask for a ticket to that service, and part of the ticket is locked with the account's password. "
            "Get one and crack it offline. What's the password?",
            ["The technique is called Kerberoasting. Impacket on Kali and Rubeus on Windows can both ask for the ticket in a format you can crack.",
             "Hashcat mode 13100 is for RC4 tickets. If yours came back as AES-256, it's 19700.",
             "Don't try every combination. It's a very common word with a capital, three digits in a row and a symbol, so a small wordlist with a rule finds it."],
            [plan["password"]], placeholder="Password", learn="ATT&CK T1558.003, Kerberoasting")
        add("no-preauth", "Attack the domain", "The forgotten setting", 150,
            "One person's account skips a step when it signs in, so an attacker can get something crackable without knowing any password at all. Whose is it?",
            ["The step is Kerberos pre-authentication, and the attack on accounts without it is AS-REP roasting.",
             "It's a tick box on the account: 'Do not require Kerberos preauthentication'. Search the directory for accounts that have it set."],
            [AD_NO_PREAUTH], placeholder="Username", learn="ATT&CK T1558.004, AS-REP Roasting")
        add("permissions", "Attack the domain", "Follow the permissions", 200,
            "Somebody with an ordinary job has full control over the service account, and probably has no idea. Who?",
            ["It's a permission on the account itself in the directory, not on a file or a group.",
             "BloodHound draws these for you: look at who has inbound control over the account. By hand, it's the Security tab in "
             "Active Directory Users and Computers, once Advanced Features is on."],
            [AD_CONTROLLER], placeholder="Username", learn="Access like this is called GenericAll")
        if can_look_inside:
            add("own-it", "Attack the domain", "Prove it", 250,
                "Sign in as that person and use the permission: change the service account's description to OWNED. Then press Check, "
                "and BASTION will look on the domain controller.",
                ["Everybody in this company was given the same password, and you may already have it.",
                 "PowerShell's Active Directory tools can set a description, and so can Active Directory Users and Computers."],
                live="owned", learn="ATT&CK T1098, Account Manipulation")
        where = f" Then find your own attack in {siem}." if siem else ""
        add("ticket-trail", "Defend it", "The ticket trail", 100,
            "The domain controller writes a Windows event every time it hands out a service ticket, so Kerberoasting leaves a trail. "
            f"Which event ID do you search for?{where}",
            ["Look in the Security log on the domain controller, not on the machine you attacked from.",
             "The event is called 'A Kerberos service ticket was requested'."],
            ["4769"], placeholder="Event ID", learn="Event 4769")
        add("giveaway", "Defend it", "The giveaway", 100,
            "Those events are constant, so you need a way to pick out the bad ones. One field shows a ticket used old RC4 encryption, "
            "which attackers ask for because it cracks fastest. What value does it have?",
            ["The field is Ticket Encryption Type.", "AES-256 is 0x12 and AES-128 is 0x11. RC4 is the one that isn't AES."],
            ["0x17", "23", "17"], placeholder="0x..", learn="Ticket Encryption Type 0x17 in event 4769")
        add("no-password", "Defend it", "No password needed", 100,
            "AS-REP roasting shows up in a different event: the one written when someone first signs in to Kerberos, with a pre-authentication type of 0. "
            "Which event ID?",
            ["It's the step before a service ticket: 'A Kerberos authentication ticket (TGT) was requested'."],
            ["4768"], placeholder="Event ID", learn="Event 4768 with Pre-Authentication Type 0")
        add("reset", "Defend it", "Caught in the act", 150,
            "With that much control, the attacker could have simply reset the service account's password. Which event ID records one account "
            "resetting another's password?",
            ["It's not 4723. That one is somebody changing their own password.", "'An attempt was made to reset an account's password.'"],
            ["4724"], placeholder="Event ID", learn="Event 4724")
    if "homelab_caldera" in roles:
        add("operation", "Emulate an attacker", "Run an attack", 100,
            "Start an operation in CALDERA and let it finish, then press Check. The login is under Security tools on the lab's page.",
            ["In CALDERA, open Operations, create one, pick an adversary and choose the group your agents are in.",
             "No agents listed? Run the lab check: it says which machines haven't checked in."],
            live="operation", learn="The Red page shows what each operation did")
        add("name-it", "Emulate an attacker", "Name that technique", 200,
            "Now find it from the other side. Look through your logs and give one ATT&CK technique ID the operation used, like T1059.",
            ["Start from when the operation ran and look for odd commands on the machines it touched.",
             "The Red page has the full answer key. Try the logs first."],
            live="technique", placeholder="T....", learn="attack.mitre.org explains every technique")
    return out


def normalise_answer(text):
    """Forgive the ways people naturally type an account name or an ID."""
    text = str(text or "").strip()
    if "\\" in text:
        text = text.rsplit("\\", 1)[1]
    if re.fullmatch(r"[\w.-]+@[\w-]+(\.[\w-]+)+", text):
        text = text.split("@", 1)[0]
    return re.sub(r"\s+", " ", text).lower()


def answer_ok(mission, text):
    if mission["id"] == "crack":   # a password means exactly what it says
        return str(text or "").strip() in mission["answers"]
    given = normalise_answer(text).replace("event id", "").strip()
    return bool(given) and given in {a.lower() for a in mission["answers"]}


def technique_ok(text, used):
    given = str(text or "").strip().upper()
    if not re.fullmatch(r"T\d{4}(\.\d{3})?", given):
        return False
    return any(given == t or given == t.split(".")[0] for t in (str(u).upper() for u in used))


def earned(mission, hints):
    return max(round(mission["points"] * (1 - HINT_COST * hints)), round(mission["points"] * HINT_COST))


def mission_view(missions, record, board):
    """What the page may see for one player: no answers or unused hints."""
    items = []
    for m in missions:
        r = record.get(m["id"]) or {}
        hints = min(int(r.get("hints") or 0), len(m["hints"]))
        solved = r.get("done")
        items.append({
            "id": m["id"], "track": m["track"], "title": m["title"], "points": m["points"], "brief": m["brief"],
            "kind": "check" if m["live"] and m["live"] != "technique" else "answer", "placeholder": m["placeholder"],
            "hints": m["hints"][:hints], "hints_left": len(m["hints"]) - hints, "worth": earned(m, hints),
            "hint_cost": round(m["points"] * HINT_COST),
            "can_reveal": not solved and hints == len(m["hints"]) and bool(m["answers"]),
            "solved": bool(solved), "revealed": bool(r.get("revealed")), "earned": r.get("points", 0) if solved else 0,
            "answer": (m["answers"] or [None])[0] if solved else None, "learn": m["learn"] if solved else None})
    return {"missions": items, "score": sum(i["earned"] for i in items), "max": sum(m["points"] for m in missions),
            "done": sum(i["solved"] for i in items), "total": len(items), "board": board}


def score_board(missions, players):
    known = {m["id"] for m in missions}
    rows = [{"user": user, "score": sum(int(r.get("points") or 0) for mid, r in rec.items() if mid in known and r.get("done")),
             "done": sum(1 for mid, r in rec.items() if mid in known and r.get("done"))} for user, rec in players.items()]
    return sorted((r for r in rows if r["done"]), key=lambda r: (-r["score"], r["user"]))


# --------------------------------------------------------------------------
# Automatic power-off
# --------------------------------------------------------------------------
IDLE_CHOICES = (0, 1, 2, 4, 8)
WARN_MINUTES = 15
LATE_MINUTES = 30   # still act if a build or a restart was in the way, but not hours later
BUSY_CPU = 0.30


def valid_power(body):
    """Clean power settings, or raise ValueError."""
    off_at = str(body.get("off_at") or "").strip()
    if off_at and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", off_at):
        raise ValueError("Pick a time like 23:30.")
    try:
        idle = int(body.get("idle_hours") or 0)
    except (TypeError, ValueError):
        idle = -1
    if idle not in IDLE_CHOICES:
        raise ValueError("Pick one of the listed idle times.")
    return {"off_at": off_at, "idle_hours": idle}


def next_off(off_at, now):
    """The scheduled power-off this moment belongs to: the coming one, or one that
    only just passed. Returns a datetime."""
    hour, minute = map(int, off_at.split(":"))
    today = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    for day in (-1, 0, 1):
        when = today + dt.timedelta(days=day)
        if now < when + dt.timedelta(minutes=LATE_MINUTES):
            return when
    return today + dt.timedelta(days=1)


def power_decision(p, now, now_ts):
    """What to do about a running lab. p holds its settings and runtime notes.
    Returns (action, why, when) where action is None, 'warn' or 'off'."""
    due = []
    if p.get("off_at"):
        when = next_off(p["off_at"], now)
        key = when.strftime("%Y-%m-%d")
        if key not in (p.get("skip"), p.get("last_off")):
            due.append(((when - now).total_seconds(), "daily power-off", when.strftime("%H:%M")))
    if p.get("idle_hours") and p.get("idle_since"):
        hours, at = p["idle_hours"], p["idle_since"] + p["idle_hours"] * 3600
        due.append((at - now_ts, f"{hours} hour{'s' if hours > 1 else ''} without anyone using it",
                    dt.datetime.fromtimestamp(at).strftime("%H:%M")))
    if not due:
        return None, "", ""
    left, why, when = min(due)
    if left <= 0:
        return "off", why, when
    return ("warn" if left <= WARN_MINUTES * 60 else None), why, when


WINDOWS_SESSIONS = "quser 2>$null; exit 0"
# A terminal's timestamps move when someone types in it or something prints to it.
LINUX_SESSIONS = (f"find /dev/pts -type c ! -name ptmx \\( -amin -{WARN_MINUTES} -o -mmin -{WARN_MINUTES} \\) 2>/dev/null"
                  " | grep -q . && echo busy || echo quiet")


def rdp_in_use(quser_text):
    """True when someone is active in a Remote Desktop session. The console session
    is ignored: Windows always reports it as active, even with nobody there."""
    for line in (quser_text or "").splitlines():
        m = re.search(r"\s(rdp-\S+)\s+\d+\s+Active\s+(\S+)", line, re.IGNORECASE)
        if m and _idle_minutes(m.group(2)) < WARN_MINUTES:
            return True
    return False


def _idle_minutes(text):
    m = re.fullmatch(r"(?:(\d+)\+)?(?:(\d+):)?(\d+)", text)
    if not m:
        return 0   # 'none' or '.', which mean less than a minute
    days, hours, minutes = (int(g or 0) for g in m.groups())
    return days * 1440 + hours * 60 + minutes


def lab_in_use(machines, probe):
    """(in_use, why). When we can't tell, the answer is yes: switching off a lab
    somebody is using is worse than leaving an idle one on."""
    def look(m):
        if m["windows"]:
            code, out, err = probe.guest(m["id"], powershell(WINDOWS_SESSIONS))
            return rdp_in_use(out)
        code, out, err = probe.guest(m["id"], shell(LINUX_SESSIONS))
        if "busy" not in out and "quiet" not in out:
            raise ValueError("no answer")
        return "busy" in out

    for m in machines:
        try:
            if probe.cpu(m["id"]) > BUSY_CPU:
                return True, f"{m['name']} is busy"
        except Exception:   # noqa: BLE001
            return True, f"couldn't check {m['name']}"
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [(m, pool.submit(look, m)) for m in machines]
        for m, f in futures:
            try:
                if f.result():
                    return True, f"someone is on {m['name']}"
            except Exception:   # noqa: BLE001
                return True, f"couldn't check {m['name']}"
    return False, ""


# --------------------------------------------------------------------------
# Phone alerts, through ntfy (free app, no account) or a Discord webhook
# --------------------------------------------------------------------------
ALERT_EVENTS = {"builds": True, "power": True, "health": True}
DISCORD_RE = re.compile(r"https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]+")
TOPIC_RE = re.compile(r"[A-Za-z0-9_-]{8,64}")


def valid_alerts(body, current):
    """Clean alert settings, or raise ValueError. A blank webhook keeps the saved one."""
    kind = str(body.get("kind") or "")
    out = {"kind": kind, "events": {k: bool((body.get("events") or {}).get(k, d)) for k, d in ALERT_EVENTS.items()}}
    if kind == "ntfy":
        server = str(body.get("server") or "https://ntfy.sh").strip().rstrip("/")
        parts = urllib.parse.urlsplit(server)
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.query or parts.fragment:
            raise ValueError("The ntfy server should look like https://ntfy.sh.")
        if parts.scheme == "http" and not _on_lan(parts.hostname):
            raise ValueError("Use https for an ntfy server outside your own network.")
        topic = str(body.get("topic") or "").strip()
        if not TOPIC_RE.fullmatch(topic):
            raise ValueError("The topic needs 8 to 64 letters, digits, hyphens or underscores. Anyone who guesses it can read your alerts.")
        out.update(server=server, topic=topic)
    elif kind == "discord":
        hook = str(body.get("webhook") or "").strip() or (current.get("webhook") or "")
        if not DISCORD_RE.fullmatch(hook):
            raise ValueError("Paste the whole webhook address from Discord. It starts with https://discord.com/api/webhooks/.")
        out["webhook"] = hook
    elif kind:
        raise ValueError("Pick ntfy or Discord.")
    return out


def _on_lan(host):
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return host == "localhost" or host.endswith((".local", ".lan", ".home", ".internal")) or "." not in host


def alert_request(settings, title, message, bad=False, link=""):
    """(url, json body) for one alert."""
    if settings["kind"] == "ntfy":
        body = {"topic": settings["topic"], "title": title, "message": message,
                "tags": ["warning" if bad else "white_check_mark"], "priority": 4 if bad else 3}
        if link:
            body["click"] = link
        return settings["server"] + "/", body
    embed = {"title": title, "description": message, "color": 0xE5484D if bad else 0x30A46C}
    if link:
        embed["url"] = link
    return settings["webhook"], {"username": "BASTION", "embeds": [embed], "allowed_mentions": {"parse": []}}


# --------------------------------------------------------------------------
# Presets: a saved build form
# --------------------------------------------------------------------------
MAX_PRESETS = 40


def make_preset(name, user, body, schema, now):
    """A preset from a build request that has already been validated. Passwords in
    the settings aren't kept; `ask` names them so the page can say so."""
    name = re.sub(r"\s+", " ", str(name or "")).strip()[:60]
    if not name:
        raise ValueError("Give the preset a name.")
    secret = {f["key"]: f["label"] for f in schema if f["type"] == "password"}
    options = body.get("options") or {}
    return {"name": name, "by": user, "ts": round(now), "blueprint": body.get("blueprint"),
            "options": {f["key"]: options[f["key"]] for f in schema if f["key"] in options and f["key"] not in secret},
            "addons": list(body.get("addons") or []), "dfir_template": body.get("dfir_template") or "",
            "ram_profile": "lean" if body.get("ram_profile") == "lean" else "standard", "ask": sorted(secret.values())}

