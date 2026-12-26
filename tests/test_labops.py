#!/usr/bin/env python3
"""Lab check, missions, automatic power-off, presets and alerts: the decisions in
lib/labops.py and the server code that runs them. No Ludus or Proxmox needed; where
the wire format matters, a stand-in server records exactly what was sent."""
import copy
import datetime as dt
import http.server
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from unittest import mock

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("LAB_WEB_PLAIN_HTTP", "1")
sys.path.insert(0, os.path.join(ROOT, "lib"))
sys.path.insert(0, os.path.join(ROOT, "web"))

import labcore as core   # noqa: E402
import labops as ops     # noqa: E402
import server            # noqa: E402

LAB = "RANGE1"


def base_config(suffix):
    with open(os.path.join(ROOT, "source/blueprints", suffix, "range-config.yml")) as fh:
        return yaml.safe_load(fh)


def config(suffix="detection-lab", options=None, addons=("caldera",), difficulty="easy", seed=7):
    base = base_config(suffix)
    schema = core.lab_schema("src/" + suffix, base)
    cfg, _ = core.build_lab_config("src/" + suffix, base, core.validate_options(schema, options or {}),
                                   addons=list(addons), difficulty=difficulty)
    core.finalize_scenarios(cfg, seed=seed)   # bake the random scenario, as a real build would
    return cfg


def live_lab(cfg, **changes):
    """What lab_detail() returns for this config with everything switched on."""
    vms = [{"name": LAB + "-router", "ip": "10.7.10.254", "on": True, "router": True, "id": 100}]
    for i, v in enumerate(core.vms(cfg)):
        name = v["vm_name"].replace("{{ range_id }}", LAB)
        vms.append({"name": name, "ip": f"10.7.{v['vlan']}.{v['ip_last_octet']}", "on": True, "router": False, "id": 101 + i,
                    **changes.get(name, {})})
    return {"id": LAB, "state": "SUCCESS", "vms": vms, "tools": core.tool_logins(cfg, 7)}


class HealthyLab:
    """A probe that finds everything as it should be. Tests break one thing at a time."""

    def __init__(self, cfg, lab):
        self.cfg, self.closed, self.broken_guests = cfg, set(), {}
        self.by_id = {m["id"]: v for m in lab["vms"] if not m["router"]
                      for v in core.vms(cfg) if v["vm_name"].replace("{{ range_id }}", LAB) == m["name"]}
        self.stopped, self.untrusted, self.unjoined = {}, set(), set()
        dom = ops.scenario_for(cfg)
        self.scenario = dom[1] if dom else {"users": [], "groups": [], "weaknesses": []}
        self.people = len(self.scenario["users"])
        self.depts = len(self.scenario["groups"])
        self.weak = {w["type"]: True for w in self.scenario["weaknesses"]}   # everything planted
        self.owned = ""   # what the genericall-target account's description says
        self.hosts = [v["hostname"] for v in core.vms(cfg)]
        self.cpu_use, self.sessions, self.tty = 0.02, "", "quiet"

    def port(self, ip, port):
        return ip not in self.closed

    def web(self, url):
        return urllib.parse.urlsplit(url).hostname not in self.closed

    def cpu(self, vmid):
        return self.cpu_use

    def guest(self, vmid, command):
        if vmid in self.broken_guests:
            raise server.ProxmoxError(self.broken_guests[vmid])
        vm = self.by_id[vmid]
        if command[0] == "/bin/sh":
            if "agent_control" in command[2]:
                return 0, "\n".join(f"   ID: 00{i}, Name: {h}, IP: any, Active" for i, h in enumerate(self.hosts)), ""
            if "/dev/pts" in command[2]:
                return 0, self.tty, ""
            lines = [f"{s}={self.stopped.get((vmid, s), 'active')}" for _, s in ops.agents_for(vm)]
            return 0, "\n".join(lines + ["up=1"]), ""
        script = ops.base64.b64decode(command[-1]).decode("utf-16-le")
        if "quser" in script:
            return 0, self.sessions, ""
        if "Get-ADDomain" in script:   # the domain probe
            return 0, json.dumps({"people": self.people, "departments": self.depts, "weak": self.weak}), ""
        if "Description).Description" in script:   # the owned probe
            return 0, self.owned, ""
        joined = vmid not in self.unjoined
        return 0, "noise\n" + json.dumps({
            "domain": (vm.get("domain") or {}).get("fqdn", "") if joined else "", "trust": vmid not in self.untrusted,
            "services": {s: self.stopped.get((vmid, s), "Running") for _, s in ops.agents_for(vm)}}), ""

    def elastic_hosts(self, ip, user, password):
        return [h.lower() for h in self.hosts]

    def caldera_hosts(self, url):
        return self.hosts


FULL = ("elastic", "wazuh", "velociraptor", "caldera", "sysmon", "dashboard")


class LabCheck(unittest.TestCase):
    def setUp(self):
        self.cfg = config("ad-basic", addons=FULL)
        self.lab = live_lab(self.cfg)
        self.probe = HealthyLab(self.cfg, self.lab)

    def run_it(self):
        report = ops.summarise(ops.run_check(LAB, self.lab, self.cfg, self.probe), 0, 1)
        return report, {r["label"]: r for r in report["results"]}

    def machine(self, part):
        return next(m for m in self.lab["vms"] if part in m["name"].lower() and not m["router"])

    def test_every_blueprint_passes_when_healthy(self):
        for suffix in ("detection-lab", "soc-lab", "ad-basic"):
            for addons in ((), ("caldera",), FULL, tuple(core.ADDON_KEYS)):
                cfg = config(suffix, addons=addons)
                lab = live_lab(cfg)
                results = ops.run_check(LAB, lab, cfg, HealthyLab(cfg, lab))
                self.assertEqual([r for r in results if r["status"] != "ok"], [], (suffix, addons))
                self.assertGreaterEqual(len(results), len(lab["vms"]))

    def test_covers_what_was_promised(self):
        _, by = self.run_it()
        for label in ("Router", "People and departments", "Planted weaknesses", "Logs reaching Elastic", "Agents connected to Wazuh", "CALDERA agents"):
            self.assertIn(label, by)
        self.assertTrue(any("CALDERA" in k and k != "CALDERA agents" for k in by), by.keys())

    def test_each_tool_is_listed_once_at_its_own_address(self):
        # The agent role's name starts with the server role's, which once put every
        # workstation down as a CALDERA server and sent the Red page to the wrong machine.
        for suffix, addons in (("detection-lab", ()), ("ad-basic", FULL)):
            cfg = config(suffix, addons=addons)
            found = [t["ip"] for t in core.tool_logins(cfg, 7) if "CALDERA" in t["label"]]
            server_vm = next(v for v in core.vms(cfg) if v["hostname"] == "caldera")
            self.assertEqual(found, [f"10.7.{server_vm['vlan']}.{server_vm['ip_last_octet']}"], suffix)

    def test_empty_domain_is_caught(self):
        self.probe.people, self.probe.depts, self.probe.weak = 0, 0, {}
        report, by = self.run_it()
        self.assertEqual(report["status"], "fail")
        self.assertTrue(by["People and departments"]["detail"].startswith("0 of "))
        self.assertTrue(by["Planted weaknesses"]["detail"].startswith("Missing:"))

    def test_quiet_siem_is_caught(self):
        self.probe.hosts = [h for h in self.probe.hosts if not h.upper().startswith("DC")]
        _, by = self.run_it()
        self.assertEqual(by["Logs reaching Elastic"]["status"], "fail")
        self.assertIn("Nothing from DC", by["Logs reaching Elastic"]["detail"])

    def test_tool_down_is_caught(self):
        tool = next(t for t in self.lab["tools"] if "CALDERA" in t["label"])
        self.probe.closed.add(tool["ip"])
        _, by = self.run_it()
        self.assertEqual(by[tool["label"]]["status"], "fail")

    def test_stopped_agent_and_lost_trust(self):
        ws = self.machine("ws")
        service = ops.agents_for(self.probe.by_id[ws["id"]])[0]
        self.probe.stopped[(ws["id"], service[1])] = "missing"
        self.probe.untrusted.add(ws["id"])
        report, by = self.run_it()
        failed = {r["label"]: r["detail"] for r in report["results"] if r["status"] == "fail"}
        self.assertEqual(len(failed), 2, failed)
        self.assertIn("Not installed", failed.values())
        self.assertTrue(any("no longer trusts it" in d for d in failed.values()))

    def test_cannot_look_is_unknown_not_failed(self):
        for m in self.lab["vms"]:
            self.probe.broken_guests[m["id"]] = "guest agent isn't running"
        report, by = self.run_it()
        self.assertEqual(report["failed"], 0)
        self.assertEqual(by["People and departments"]["status"], "unknown")
        self.assertGreater(report["unknown"], 3)

    def test_powered_off_and_missing(self):
        self.machine("ws")["on"] = False
        self.lab["vms"] = [m for m in self.lab["vms"] if "dc" not in m["name"].lower()]
        report, _ = self.run_it()
        details = [r["detail"] for r in report["results"] if r["status"] == "fail"]
        self.assertIn("Powered off", details)
        self.assertIn("Was never created", details)

    def test_problems_come_first_and_progress_ends(self):
        self.probe.people = 3
        seen = []
        results = ops.run_check(LAB, self.lab, self.cfg, self.probe, lambda d, t: seen.append((d, t)))
        domain = [r["status"] for r in results if r["group"] == "Domain"]
        self.assertEqual(domain[0], "fail")
        self.assertEqual(seen[0][0], 0)
        self.assertEqual(seen[-1][0], seen[-1][1])

    def test_answers_are_never_in_the_report(self):
        # Even with every weakness missing (so the check spells out what's wrong), the
        # report must never name an account, a who or a password - that's a mission answer.
        self.probe.weak = {}
        text = json.dumps(self.run_it()[0]).lower()
        secrets_ = set()
        for w in self.probe.scenario["weaknesses"]:
            secrets_ |= {str(w.get(k, "")).lower() for k in ("account", "who", "over", "password")}
        for secret in secrets_:
            if len(secret) > 3:
                self.assertNotIn(secret, text, secret)


class Missions(unittest.TestCase):
    def setUp(self):
        self.cfg = config()
        self.missions = ops.missions_for(self.cfg)
        self.by = {m["id"]: m for m in self.missions}

    def test_role_defaults_match(self):
        with open(os.path.join(ROOT, "source/ansible/roles/homelab_ad_users/defaults/main.yml")) as fh:
            d = yaml.safe_load(fh)
        self.assertEqual((d["ad_users_count"], d["ad_users_password"], d["ad_users_groups"], d["ad_users_vulns"]),
                         (ops.AD_COUNT, ops.AD_PASSWORD, ops.AD_GROUPS, True))

    def test_only_offered_when_the_lab_supports_them(self):
        self.assertEqual(len(self.missions), 15)   # 12 + 3 Harden missions (easy: kerberoast, asrep, genericall)
        no_red = [m["id"] for m in ops.missions_for(config("ad-basic", addons=()))]
        self.assertNotIn("operation", no_red)
        self.assertIn("crack", no_red)
        self.assertNotIn("own-it", [m["id"] for m in ops.missions_for(self.cfg, can_look_inside=False)])
        self.assertEqual(ops.missions_for({"ludus": []}), [])

    def test_page_never_gets_answers_early(self):
        text = json.dumps(ops.mission_view(self.missions, {}, [])).lower()
        for m in self.missions:
            for answer in m["answers"] or []:
                if len(answer) > 3:
                    self.assertNotIn(answer.lower(), text, m["id"])
            for hint in m["hints"]:
                self.assertNotIn(hint.lower(), text)

    def test_answers_as_people_type_them(self):
        acct = self.by["odd-one"]["answers"][0]
        self.assertTrue(ops.answer_ok(self.by["odd-one"], f"RANGE\\{acct}"))
        self.assertTrue(ops.answer_ok(self.by["odd-one"], f" {acct.upper()}@range.lab "))
        self.assertFalse(ops.answer_ok(self.by["odd-one"], "krbtgt"))
        pw = self.by["crack"]["answers"][0]
        self.assertTrue(ops.answer_ok(self.by["crack"], pw))
        self.assertFalse(ops.answer_ok(self.by["crack"], pw.lower()) and pw.lower() != pw)
        self.assertTrue(ops.answer_ok(self.by["ticket-trail"], "Event ID 4769"))
        for m in self.missions:
            if not m["live"]:
                self.assertFalse(ops.answer_ok(m, ""), m["id"])

    def test_techniques(self):
        used = ["T1059.001", "T1082"]
        self.assertTrue(ops.technique_ok("t1059", used))
        self.assertTrue(ops.technique_ok("T1059.001", used))
        self.assertFalse(ops.technique_ok("T1059.003", used))
        self.assertFalse(ops.technique_ok("T1", used))

    def test_hints_cost_points(self):
        m = self.by["crack"]
        self.assertEqual([ops.earned(m, n) for n in (0, 1, 3, 9)], [200, 160, 80, 40])

    def test_difficulty_changes_the_lab(self):
        easy = ops.missions_for(config("ad-basic", addons=(), difficulty="easy", seed=1))
        expert = ops.missions_for(config("ad-basic", addons=(), difficulty="expert", seed=1))
        self.assertGreater(len(expert), len(easy))                 # more weaknesses at expert
        self.assertGreater(sum(m["points"] for m in expert), sum(m["points"] for m in easy))
        # Two labs at the same difficulty are different puzzles (different answers).
        a = {m["id"]: m["answers"] for m in ops.missions_for(config("ad-basic", addons=(), difficulty="hard", seed=1)) if m["answers"]}
        b = {m["id"]: m["answers"] for m in ops.missions_for(config("ad-basic", addons=(), difficulty="hard", seed=2)) if m["answers"]}
        self.assertNotEqual(a.get("crack"), b.get("crack"))

    def test_every_lab_is_fair(self):
        for difficulty in ops.scn.ORDER:
            for seed in range(300):
                s = ops.scn.build_scenario(seed, difficulty)
                self.assertEqual(ops.scn.unpack(ops.scn.pack(s)), s)
                kinds = [w["type"] for w in s["weaknesses"]]
                self.assertEqual(len(set(kinds)), ops.scn.DIFFICULTY[difficulty]["weaknesses"], (difficulty, seed))
                missions = {m["id"]: m for m in ops.scn.build_missions(s, True)}
                self.assertEqual(sorted(missions["odd-one"]["answers"]), sorted(w["account"] for w in s["weaknesses"] if w.get("spn")))
                if "own-it" in missions:   # signing in as someone needs a password you can earn
                    self.assertIn("asrep", missions)
                targets = [w["who"] for w in s["weaknesses"] if w.get("who")]
                self.assertEqual(len(targets), len(set(targets)))

    def test_renamed_missions_keep_their_scores(self):
        data = {"A": {"missions": {"me": {"no-preauth": {"done": 1, "points": 150}, "crack": {"done": 1, "points": 200}}}}, "B": {}}
        server._carry_scores_over(data)
        self.assertEqual(data["A"]["missions"]["me"], {"asrep": {"done": 1, "points": 150}, "crack": {"done": 1, "points": 200}})

    def test_scoreboard(self):
        board = ops.score_board(self.missions, {"a": {"crowd": {"done": 1, "points": 50}},
                                                "b": {"crack": {"done": 1, "points": 160}, "gone": {"done": 1, "points": 999}}, "c": {"crowd": {"hints": 1}}})
        self.assertEqual([(r["user"], r["score"]) for r in board], [("b", 160), ("a", 50)])


class Power(unittest.TestCase):
    NIGHT = dt.datetime(2026, 12, 26, 23, 20)

    def decide(self, p, now=None):
        now = now or self.NIGHT
        return ops.power_decision(p, now, now.timestamp())[0]

    def test_schedule(self):
        p = {"off_at": "23:30"}
        self.assertEqual(self.decide(p), "warn")
        self.assertIsNone(self.decide(p, self.NIGHT.replace(hour=22)))
        self.assertEqual(self.decide(p, self.NIGHT.replace(minute=30)), "off")
        self.assertIsNone(self.decide({**p, "last_off": "2026-12-26"}, self.NIGHT.replace(minute=31)))

    def test_does_not_fire_hours_late(self):
        self.assertIsNone(self.decide({"off_at": "23:30"}, dt.datetime(2026, 12, 27, 9, 0)))

    def test_across_midnight(self):
        p = {"off_at": "00:05"}
        self.assertEqual(self.decide(p, dt.datetime(2026, 12, 26, 23, 55)), "warn")
        self.assertEqual(self.decide(p, dt.datetime(2026, 12, 27, 0, 6)), "off")
        self.assertEqual(self.decide({"off_at": "23:50"}, dt.datetime(2026, 12, 27, 0, 5)), "off")
        self.assertIsNone(self.decide({"off_at": "23:50", "last_off": "2026-12-26"}, dt.datetime(2026, 12, 27, 0, 5)))

    def test_skip_is_only_tonight(self):
        p = {"off_at": "23:30", "skip": "2026-12-26"}
        self.assertIsNone(self.decide(p, self.NIGHT.replace(minute=35)))
        self.assertEqual(self.decide(p, dt.datetime(2026, 12, 27, 23, 35)), "off")

    def test_idle(self):
        t = self.NIGHT.timestamp()
        self.assertIsNone(self.decide({"idle_hours": 2, "idle_since": t - 3600}))
        self.assertEqual(self.decide({"idle_hours": 2, "idle_since": t - 6600}), "warn")
        self.assertEqual(self.decide({"idle_hours": 2, "idle_since": t - 7300}), "off")
        self.assertIsNone(self.decide({"idle_hours": 2, "idle_since": None}))

    def test_remote_desktop_sessions(self):
        head = " USERNAME              SESSIONNAME        ID  STATE   IDLE TIME  LOGON TIME\n"
        self.assertFalse(ops.rdp_in_use(head + ">localuser             console             1  Active      none   26/12/2026 10:00"))
        self.assertTrue(ops.rdp_in_use(head + " jane                  rdp-tcp#3           2  Active          .   26/12/2026 10:00"))
        self.assertTrue(ops.rdp_in_use(head + " jane                  rdp-tcp#3           2  Active          4   26/12/2026 10:00"))
        self.assertFalse(ops.rdp_in_use(head + " jane                  rdp-tcp#3           2  Active       2:14   26/12/2026 10:00"))
        self.assertFalse(ops.rdp_in_use(head + " jane                                      2  Disc         1:02   26/12/2026 10:00"))
        self.assertFalse(ops.rdp_in_use(""))

    def test_in_use(self):
        cfg = config()
        lab = live_lab(cfg)
        probe = HealthyLab(cfg, lab)
        machines = [{"id": m["id"], "name": m["name"], "windows": core.is_windows(probe.by_id[m["id"]])} for m in lab["vms"] if not m["router"]]
        self.assertEqual(ops.lab_in_use(machines, probe), (False, ""))
        probe.cpu_use = 0.8
        self.assertTrue(ops.lab_in_use(machines, probe)[0])
        probe.cpu_use = 0.01
        probe.tty = "busy"
        self.assertTrue(ops.lab_in_use(machines, probe)[0])
        probe.tty = "quiet"
        probe.broken_guests[machines[0]["id"]] = "no agent"
        self.assertTrue(ops.lab_in_use(machines, probe)[0], "can't tell must count as in use")

    def test_settings(self):
        self.assertEqual(ops.valid_power({"off_at": "07:05", "idle_hours": "4"}), {"off_at": "07:05", "idle_hours": 4})
        for bad in ({"off_at": "7:05"}, {"off_at": "24:00"}, {"idle_hours": 3}, {"idle_hours": "x"}):
            with self.assertRaises(ValueError):
                ops.valid_power(bad)


class Alerts(unittest.TestCase):
    HOOK = "https://discord.com/api/webhooks/123/abc-DEF_1"

    def test_ntfy(self):
        s = ops.valid_alerts({"kind": "ntfy", "topic": "bastion-abc123"}, {})
        self.assertEqual(s["server"], "https://ntfy.sh")
        url, body = ops.alert_request(s, "Tïtle ✓", "m", True, "https://x/#/labs/A")
        self.assertEqual((url, body["topic"], body["title"], body["click"], body["priority"]),
                         ("https://ntfy.sh/", "bastion-abc123", "Tïtle ✓", "https://x/#/labs/A", 4))

    def test_refused(self):
        for bad in ({"kind": "ntfy", "topic": "short"}, {"kind": "ntfy", "topic": "has space here"},
                    {"kind": "ntfy", "topic": "longenough", "server": "http://example.com"},
                    {"kind": "ntfy", "topic": "longenough", "server": "file:///etc/passwd"},
                    {"kind": "discord", "webhook": "https://evil.example/api/webhooks/1/a"},
                    {"kind": "discord", "webhook": ""}, {"kind": "email"}):
            with self.assertRaises(ValueError, msg=bad):
                ops.valid_alerts(bad, {})
        ops.valid_alerts({"kind": "ntfy", "topic": "longenough", "server": "http://192.168.8.20:8080"}, {})

    def test_blank_webhook_keeps_saved(self):
        self.assertEqual(ops.valid_alerts({"kind": "discord"}, {"webhook": self.HOOK})["webhook"], self.HOOK)


class StoreFile(unittest.TestCase):
    def test_round_trip_private_and_survives_damage(self):
        with tempfile.TemporaryDirectory() as d:
            s = ops.Store(d + "/x.json")
            self.assertEqual(s.read(), {})
            s.update(lambda x: x.update(a=1))
            self.assertEqual(ops.Store(d + "/x.json").read(), {"a": 1})
            self.assertEqual(os.stat(d + "/x.json").st_mode & 0o777, 0o600)
            with open(d + "/x.json", "w") as fh:
                fh.write("{half")
            self.assertEqual(s.read(), {})
            self.assertTrue(os.path.exists(d + "/x.json.bad"))

    def test_an_error_saves_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            s = ops.Store(d + "/x.json")

            def bad(data):
                data["a"] = 1
                raise ValueError("no")
            with self.assertRaises(ValueError):
                s.update(bad)
            self.assertEqual(s.read(), {})


class Recorder:
    """A tiny web server that remembers what it was sent."""

    def __init__(self, reply=lambda path: {}, status=200):
        self.seen, outer = [], self

        class H(http.server.BaseHTTPRequestHandler):
            def handle_any(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
                outer.seen.append((self.command, self.path, body, dict(self.headers)))
                data = json.dumps(reply(self.path)).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            do_GET = do_POST = handle_any

            def log_message(self, *a):
                pass
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class ServerCase(unittest.TestCase):
    """Server glue with its files in a temp folder and a made-up lab behind it."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.cfg = config()
        self.lab = live_lab(self.cfg)
        self.probe = HealthyLab(self.cfg, self.lab)
        self.range = {"rangeID": LAB, "rangeNumber": 7, "rangeState": "SUCCESS", "name": "My lab",
                      "VMs": [{"name": m["name"], "poweredOn": True} for m in self.lab["vms"]]}
        self.alerts, self.ran = [], []

        def run(args, timeout=900):
            self.ran.append(list(args))
            return mock.Mock(returncode=0, stdout='{"result":"ok"}', stderr="")
        for target, value in {
            "LABS": ops.Store(self.dir.name + "/labs.json"), "PRESETS": ops.Store(self.dir.name + "/presets.json"),
            "ALERTS": ops.Store(self.dir.name + "/alerts.json"), "ACTIVITY_FILE": self.dir.name + "/activity.jsonl",
            "PROBE": self.probe, "CACHE": server.Cache(), "lab_detail": lambda lab_id: self.lab,
            "ranges": lambda: [self.range], "_lab_config": lambda lab_id: self.cfg, "pve_enabled": lambda: True,
            "send_alert": lambda event, title, message, bad=False, page="": self.alerts.append((event, title, message, bad)),
            "AUTO_CHECK_WAIT": 0, "AUTO_CHECK_RETRY": 0,
        }.items():
            p = mock.patch.object(server, target, value)
            p.start()
            self.addCleanup(p.stop)
        for name, value in {"run": run, "ludus_json": lambda *a, **k: [self.range]}.items():
            p = mock.patch.object(core, name, value)
            p.start()
            self.addCleanup(p.stop)

    def wait_for(self, fn, what="something"):
        end = time.time() + 5
        while time.time() < end:
            if fn():
                return
            time.sleep(0.02)
        self.fail(f"waited 5 seconds for {what}")

    def entry(self):
        return server.LABS.read().get(LAB) or {}

    def entry_state_deploying(self):
        server.LABS.update(lambda d: server._lab_entry(d, LAB).__setitem__("state", "DEPLOYING"))


class GuestCommands(unittest.TestCase):
    def test_proxmox_gets_the_command_as_a_list(self):
        def reply(path):
            return {"data": {"pid": 5} if path.endswith("/exec") else {"exited": 1, "exitcode": 0, "out-data": "hi"}}
        rec = Recorder(reply)
        self.addCleanup(rec.close)
        command = ["powershell.exe", "-Command", "Write-Output 'a & b=c'"]
        with mock.patch.multiple(server, PROXMOX_URL=rec.url, PROXMOX_TOKEN_ID="t", PROXMOX_TOKEN_SECRET="s",
                                 pve_enabled=lambda: True, pve_node=lambda: "pve"):
            self.assertEqual(server.pve_guest_exec(101, command, input_data="x"), (0, "hi", ""))
        sent = urllib.parse.parse_qs(rec.seen[0][2])
        self.assertEqual(sent, {"command": command, "input-data": ["x"]})


class ServerCheck(ServerCase):
    def test_finished_build_is_checked_and_announced(self):
        self.range["rangeState"] = "DEPLOYING"
        server.watch_once()
        self.range["rangeState"] = "SUCCESS"
        server.watch_once()
        self.wait_for(lambda: self.alerts, "the alert")
        event, title, message, bad = self.alerts[0]
        self.assertEqual((event, title, bad), ("builds", f"{LAB} is ready", False))
        report = server.check_info(LAB, self.entry())["report"]
        self.assertEqual((report["failed"], report["status"]), (0, "ok"))
        server.watch_once()
        time.sleep(0.1)
        self.assertEqual(len(self.alerts), 1, "announced twice")
        self.assertNotIn("check_due", self.entry())

    def test_a_clean_build_is_snapshotted_once(self):
        self.range["rangeState"] = "DEPLOYING"
        server.watch_once()
        self.range["rangeState"] = "SUCCESS"
        server.watch_once()
        self.wait_for(lambda: any(r[:2] == ["snapshots", "create"] for r in self.ran), "the snapshot")
        snap = next(r for r in self.ran if r[:2] == ["snapshots", "create"])
        self.assertEqual(snap[2], server.CLEAN_SNAPSHOT)
        self.assertTrue(self.entry().get("clean_snapshot"))
        server.watch_once()
        time.sleep(0.1)
        self.assertEqual(sum(r[:2] == ["snapshots", "create"] for r in self.ran), 1, "snapshotted twice")

    def test_a_build_with_problems_is_not_snapshotted(self):
        self.probe.people = 0
        self.range["rangeState"] = "DEPLOYING"
        server.watch_once()
        self.range["rangeState"] = "SUCCESS"
        server.watch_once()
        self.wait_for(lambda: self.alerts, "the alert")
        time.sleep(0.1)
        self.assertEqual([r for r in self.ran if r[:2] == ["snapshots", "create"]], [])

    def test_problems_are_named_after_retrying(self):
        self.probe.people = 0
        server.LABS.update(lambda d: d.update({LAB: {"state": "DEPLOYING"}}))
        with mock.patch.object(server, "run_lab_check", side_effect=server.run_lab_check) as check:
            server.watch_once()
            self.wait_for(lambda: self.alerts, "the alert")
            self.assertEqual(check.call_count, server.AUTO_CHECK_TRIES)
        self.assertTrue(self.alerts[0][3])
        self.assertIn("People and departments", self.alerts[0][2])

    def test_check_survives_a_restart(self):
        server.LABS.update(lambda d: d.update({LAB: {"state": "SUCCESS", "check_due": True}}))
        server.watch_once()
        self.wait_for(lambda: self.alerts, "the alert")

    def test_a_failed_build_retries_itself_then_gives_up(self):
        with mock.patch.multiple(server, BUILD_RETRY_DELAY=0, DC_REBOOT_SETTLE=0):
            # first failure -> schedules a retry (a redeploy), no "failed" alert yet
            server.LABS.update(lambda d: d.update({LAB: {"state": "DEPLOYING"}}))
            self.range["rangeState"] = "ERROR"
            server.watch_once()
            self.wait_for(lambda: any(r[:2] == ["range", "deploy"] for r in self.ran), "the auto-redeploy")
            self.assertTrue(any(r[:2] == ["power", "off"] for r in self.ran), "DC not rebooted before retry")
            self.assertLess(self.ran.index(next(r for r in self.ran if r[:2] == ["power", "off"])),
                            self.ran.index(next(r for r in self.ran if r[:2] == ["range", "deploy"])))
            self.assertEqual(self.entry()["build_retries"], 1)
            self.assertEqual([a for a in self.alerts if "failed" in a[1]], [])
            # keep failing: after the cap it gives up and tells you
            for _ in range(5):
                self.entry_state_deploying()
                self.range["rangeState"] = "ERROR"
                server.watch_once()
                time.sleep(0.05)
            self.assertLessEqual(self.entry()["build_retries"], server.MAX_BUILD_RETRIES)
            self.assertTrue(any("failed to build" in a[1] for a in self.alerts))

    def test_a_user_rebuild_resets_the_retry_budget(self):
        server.LABS.update(lambda d: d.update({LAB: {"state": "ERROR", "build_retries": 2}}))
        with mock.patch.object(server, "job_status"):
            server.lab_action(LAB, {"action": "redeploy"})
        self.assertIsNone(self.entry().get("build_retries"))

    def test_failed_build_is_announced(self):
        server.LABS.update(lambda d: d.update({LAB: {"state": "DEPLOYING", "build_retries": server.MAX_BUILD_RETRIES}}))
        self.range["rangeState"] = "ERROR"
        server.watch_once()
        self.assertTrue(any("failed to build" in a[1] for a in self.alerts))

    def test_already_built_labs_stay_quiet(self):
        server.watch_once()
        server.watch_once()
        time.sleep(0.1)
        self.assertEqual(self.alerts, [])

    def test_deleted_lab_is_forgotten_but_an_outage_is_not_a_deletion(self):
        server.LABS.update(lambda d: d.update(OLD={"state": "SUCCESS"}))
        with mock.patch.object(core, "ludus_json", side_effect=core.LudusError("down")):
            for _ in range(5):
                with self.assertRaises(core.LudusError):
                    server.watch_once()
        self.assertIn("OLD", server.LABS.read())
        for _ in range(3):
            server.watch_once()
        self.assertNotIn("OLD", server.LABS.read())


class ServerMissions(ServerCase):
    def play(self, mission, do, answer="", user="me"):
        return server.play_mission(LAB, user, {"mission": mission, "do": do, "answer": answer})

    def test_play_through(self):
        pw = {m["id"]: m for m in ops.missions_for(self.cfg)}["crack"]["answers"][0]
        out = self.play("crack", "answer", "nope")
        self.assertIs(out["correct"], False)
        self.assertEqual(out["score"], 0)
        self.play("crack", "hint")
        out = self.play("crack", "answer", pw)
        self.assertEqual((out["correct"], out["score"], out["done"]), (True, 160, 1))
        again = self.play("crack", "answer", pw)
        self.assertEqual(again["score"], 160)
        self.assertEqual(again["board"], [{"user": "me", "score": 160, "done": 1}])
        self.assertEqual(server.missions_info(LAB, "someone else")["score"], 0)

    def test_reveal_only_after_hints_and_worth_nothing(self):
        with self.assertRaises(server.ApiError):
            self.play("odd-one", "reveal")
        self.play("odd-one", "hint"); self.play("odd-one", "hint"); self.play("odd-one", "hint")
        out = self.play("odd-one", "reveal")
        answer = {m["id"]: m for m in ops.missions_for(self.cfg)}["odd-one"]["answers"][0]
        item = next(m for m in out["missions"] if m["id"] == "odd-one")
        self.assertEqual((item["earned"], item["answer"], out["score"]), (0, answer, 0))

    def test_prove_it_looks_at_the_domain(self):
        with mock.patch.object(self.probe, "guest", return_value=(0, "SQL service account\r\n", "")):
            out = self.play("own-it", "answer")
            self.assertFalse(out["correct"])
            self.assertIn("SQL service account", out["note"])
        with mock.patch.object(self.probe, "guest", return_value=(0, "OWNED\r\n", "")):
            self.assertTrue(self.play("own-it", "answer")["correct"])

    def test_caldera_missions(self):
        ran = [{"state": "finished", "chain": [{"ability": {"technique_id": "T1082"}}]}]
        with mock.patch.multiple(server, _caldera_for=lambda i: "http://c", caldera_request=lambda *a, **k: []):
            self.assertFalse(self.play("operation", "answer")["correct"])
            with self.assertRaises(server.ApiError):
                self.play("name-it", "answer", "T1082")
        with mock.patch.multiple(server, _caldera_for=lambda i: "http://c", caldera_request=lambda *a, **k: ran):
            self.assertTrue(self.play("operation", "answer")["correct"])
            self.assertFalse(self.play("name-it", "answer", "T1059")["correct"])
            self.assertTrue(self.play("name-it", "answer", "t1082")["correct"])

    def test_overview(self):
        self.assertEqual(server.missions_overview("me")["labs"][0]["total"], 15)

    def test_harden_mission_needs_the_weakness_actually_gone(self):
        out = self.play("fix-asrep", "answer")       # still there in the (healthy) lab
        self.assertFalse(out["correct"])
        self.assertNotIn("asrep", (self.entry().get("remediated") or {}))
        self.probe.weak["asrep"] = False             # the player closed it
        out = self.play("fix-asrep", "answer")
        self.assertTrue(out["correct"])
        self.assertIn("asrep", self.entry().get("remediated") or {})

    def test_a_closed_weakness_is_not_flagged_by_the_check(self):
        self.probe.weak["asrep"] = False
        report = server.run_lab_check(LAB)           # not remediated yet: the check minds
        planted = next(r for r in report["results"] if r["label"] == "Planted weaknesses")
        self.assertEqual(planted["status"], "fail")
        self.play("fix-asrep", "answer")             # close it for real
        report = server.run_lab_check(LAB)
        planted = next(r for r in report["results"] if r["label"] == "Planted weaknesses")
        self.assertEqual(planted["status"], "ok")

    def test_debrief_lists_the_path_without_leaking_answers(self):
        info = server.missions_info(LAB, "me")
        self.assertEqual([d["title"] for d in info["debrief"]][:1], ["Kerberoasting"])
        text = json.dumps(info["debrief"]).lower()
        for w in self.probe.scenario["weaknesses"]:
            for key in ("account", "who", "password"):
                if len(str(w.get(key, ""))) > 3:
                    self.assertNotIn(str(w[key]).lower(), text)


class ServerReshuffle(ServerCase):
    def test_shuffles_in_a_new_puzzle_and_wipes_scores(self):
        before = self.cfg["ludus"][0]["role_vars"]["ad_users_scenario"] if False else None
        dc = next(v for v in core.vms(self.cfg) if core.is_dc(v))
        old = dc["role_vars"]["ad_users_scenario"]
        server.LABS.update(lambda d: d.update({LAB: {"state": "SUCCESS", "missions": {"me": {"crack": {"done": 1, "points": 200}}},
                                                     "remediated": {"asrep": 1}}}))
        with mock.patch.object(core, "save_config", return_value="/tmp/x.yml"):
            out = server.reshuffle_lab(LAB, "me")
        self.assertIn("redeploy", out["message"].lower())
        self.assertNotEqual(dc["role_vars"]["ad_users_scenario"], old)       # a new scenario
        self.assertEqual(dc["role_vars"]["ad_users_retire"], old)            # old one handed to the role to undo
        self.assertEqual(ops.scn.unpack(dc["role_vars"]["ad_users_scenario"])["users"],
                         ops.scn.unpack(old)["users"])                       # same cast
        self.assertTrue(any(r[:2] == ["range", "deploy"] for r in self.ran))
        self.assertEqual(self.entry().get("missions"), None)                 # scores wiped
        self.assertEqual(self.entry().get("remediated"), None)
        self.assertEqual(self.entry()["state"], "DEPLOYING")

    def test_refuses_a_lab_with_no_domain(self):
        with mock.patch.object(server, "_lab_config", return_value={"ludus": []}):
            with self.assertRaises(server.ApiError):
                server.reshuffle_lab(LAB, "me")


class ServerPower(ServerCase):
    def set(self, **p):
        server.LABS.update(lambda d: d.update({LAB: {"state": "SUCCESS", "power": p}}))

    def offs(self):
        return [r for r in self.ran if r[:2] == ["power", "off"]]

    def test_schedule_powers_off_once(self):
        now = dt.datetime.now()
        self.set(off_at=now.strftime("%H:%M"))
        server.watch_once()
        self.wait_for(self.offs, "the power-off")
        self.assertEqual(self.offs(), [["power", "off", "-n", "all", "-r", LAB]])
        server.watch_once()
        time.sleep(0.1)
        self.assertEqual(len(self.offs()), 1)
        self.wait_for(lambda: self.alerts, "the alert")
        self.assertEqual(self.alerts[-1][1], f"{LAB} is powered off")

    def test_warns_once_then_keep_it_on(self):
        soon = dt.datetime.now() + dt.timedelta(minutes=5)
        self.set(off_at=soon.strftime("%H:%M"))
        server.watch_once()
        server.watch_once()
        self.assertEqual([a[1] for a in self.alerts], [f"{LAB} powers off at {soon:%H:%M}"])
        server.set_power(LAB, {"skip": True})
        info = server.power_info(LAB, self.entry(), "SUCCESS", True)
        self.assertTrue(info["skipping"])
        self.assertIsNone(info["next"])

    def test_keeping_an_idle_lab_on_leaves_tonights_schedule_alone(self):
        later = dt.datetime.now() + dt.timedelta(hours=5)
        self.set(off_at=later.strftime("%H:%M"), idle_hours=1, idle_since=time.time() - 3500)
        server.set_power(LAB, {"skip": True})
        self.assertNotIn("skip", self.entry()["power"])
        self.assertGreater(self.entry()["power"]["idle_since"], time.time() - 5)

    def test_idle_needs_a_quiet_lab(self):
        self.set(idle_hours=1, idle_since=time.time() - 4000, sampled=time.time())
        self.probe.sessions = " jane   rdp-tcp#3   2  Active  .  26/12/2026 10:00"
        server.watch_once()
        time.sleep(0.1)
        self.assertEqual(self.offs(), [])
        self.assertIn("someone is on", self.entry()["power"]["in_use"])
        self.probe.sessions = ""
        self.set(idle_hours=1, idle_since=time.time() - 4000, sampled=time.time())
        server.watch_once()
        self.wait_for(self.offs, "the power-off")

    def test_never_during_a_build_or_when_already_off(self):
        self.set(off_at=dt.datetime.now().strftime("%H:%M"))
        self.range["rangeState"] = "DEPLOYING"
        server.watch_once()
        self.range["rangeState"] = "SUCCESS"
        for v in self.range["VMs"]:
            v["poweredOn"] = False
        with mock.patch.object(server, "_build_finished"):
            server.watch_once()
        time.sleep(0.1)
        self.assertEqual(self.offs(), [])

    def test_setting_a_time_just_gone_means_tomorrow(self):
        server.set_power(LAB, {"off_at": dt.datetime.now().strftime("%H:%M")})
        server.watch_once()
        time.sleep(0.1)
        self.assertEqual(self.offs(), [])

    def test_touch_resets_the_idle_clock(self):
        self.set(idle_hours=1, idle_since=1)
        server.set_power(LAB, {"touch": True})
        self.assertGreater(self.entry()["power"]["idle_since"], time.time() - 5)

    def test_unknown_lab_and_bad_time(self):
        with self.assertRaises(server.ApiError):
            server.set_power("NOPE", {"off_at": "10:00"})
        with self.assertRaises(server.ApiError):
            server.set_power(LAB, {"off_at": "25:00"})


class ServerPresets(ServerCase):
    def setUp(self):
        super().setUp()
        for name, value in {"find_blueprint": lambda i: {"id": i, "name": i}, "blueprint_config": lambda i: copy.deepcopy(base_config(i.split("/")[-1]))}.items():
            p = mock.patch.object(server, name, value)
            p.start()
            self.addCleanup(p.stop)

    BODY = {"blueprint": "src/detection-lab", "options": {"workstations": 2, "domain": "corp.lab"}, "addons": ["caldera", "nonsense"], "ram_profile": "lean"}

    def test_save_list_replace_delete(self):
        server.save_preset("me", {**self.BODY, "name": "  Big   lab "})
        p = server.presets_info()["presets"][0]
        self.assertEqual((p["name"], p["by"], p["options"]["workstations"], p["addons"], p["ram_profile"]), ("Big lab", "me", 2, ["caldera"], "lean"))
        with self.assertRaises(server.ApiError) as err:
            server.save_preset("me", {**self.BODY, "name": "big lab"})
        self.assertEqual(err.exception.status, 409)
        server.save_preset("me", {**self.BODY, "name": "big lab", "replace": True, "options": {"workstations": 3}})
        presets = server.presets_info()["presets"]
        self.assertEqual([x["options"]["workstations"] for x in presets], [3])
        server.delete_preset(presets[0]["id"])
        self.assertEqual(server.presets_info()["presets"], [])
        with self.assertRaises(server.ApiError):
            server.delete_preset(presets[0]["id"])

    def test_a_saved_preset_builds_the_same_lab(self):
        server.save_preset("me", {**self.BODY, "name": "x"})
        p = server.presets_info()["presets"][0]
        self.assertEqual(server.compose(p)[0], server.compose(self.BODY)[0])

    def test_unbuildable_is_refused(self):
        with self.assertRaises(server.ApiError):
            server.save_preset("me", {**self.BODY, "name": "x", "options": {"workstations": 9999}})
        with self.assertRaises(server.ApiError):
            server.save_preset("me", {**self.BODY, "name": "  "})

    def test_from_a_built_lab(self):
        with self.assertRaises(server.ApiError):
            server.save_preset("me", {"lab": LAB, "name": "x"})
        with mock.patch.multiple(core, list_ranges=lambda: [], template_states=lambda: {}, missing_templates=lambda *a: [],
                                 missing_roles=lambda *a: [], launch=lambda *a: None):
            server.build_lab({**self.BODY, "range_id": LAB})
        self.assertEqual(self.entry()["state"], "DEPLOYING")
        server.save_preset("me", {"lab": LAB, "name": "x"})
        self.assertEqual(server.presets_info()["presets"][0]["options"]["workstations"], 2)

    def test_passwords_are_not_kept(self):
        schema = [{"key": "pw", "label": "Admin password", "type": "password"}, {"key": "n", "label": "N", "type": "int"}]
        p = ops.make_preset("x", "me", {"blueprint": "b", "options": {"pw": "Secret123!", "n": 2, "junk": 1}}, schema, 0)
        self.assertEqual((p["options"], p["ask"]), ({"n": 2}, ["Admin password"]))
        self.assertNotIn("Secret123!", json.dumps(p))


class UpdateBadge(unittest.TestCase):
    """The first version of this asked for GitHub releases, which this repo has never had,
    and its tests handed it the answer - so it passed and could never have worked."""

    def setUp(self):
        for p in (mock.patch.multiple(server, LAB_UPDATE_GIT=True, LAB_UPDATE_REPO="https://github.com/o/r.git"),
                  mock.patch.dict(server._LATEST, version=None, checked=0)):
            p.start()
            self.addCleanup(p.stop)

    def test_reads_the_version_an_update_would_install(self):
        self.assertEqual(server._published_version_url("https://github.com/o/r.git"), "https://raw.githubusercontent.com/o/r/HEAD/lib/labcore.py")
        self.assertEqual(server._published_version_url("git@github.com:o/r"), "https://raw.githubusercontent.com/o/r/HEAD/lib/labcore.py")
        with open(os.path.join(ROOT, "lib/labcore.py"), "rb") as fh, mock.patch.object(server.urllib.request, "urlopen", return_value=fh):
            self.assertEqual(server._latest_remote_version(), core.VERSION)   # our own file, as GitHub serves it

    def test_newer_older_same(self):
        self.assertTrue(server.is_newer("99.0.0"))
        self.assertFalse(server.is_newer(core.VERSION) or server.is_newer("1.2.3") or server.is_newer(None))

    def test_a_slow_or_missing_internet_never_holds_the_page_up(self):
        gate = threading.Event()
        with mock.patch.object(server, "_latest_remote_version", side_effect=lambda: gate.wait(5) and "99.0.0") as look:
            started = time.time()
            self.assertIsNone(server.latest_version())
            self.assertIsNone(server.latest_version())
            self.assertLess(time.time() - started, 1)
            gate.set()
            end = time.time() + 5
            while server._LATEST["version"] is None and time.time() < end:
                time.sleep(0.02)
            self.assertEqual((server.latest_version(), look.call_count), ("99.0.0", 1))
        server._LATEST["checked"] = 0
        with mock.patch.object(server, "_latest_remote_version", return_value=None):
            self.assertEqual(server.latest_version(wait=True), "99.0.0", "a failed lookup must not hide a known update")


class ServerLivefire(ServerCase):
    def arm(self, **kw):
        server.LABS.update(lambda d: d.update({LAB: {"state": "SUCCESS", "livefire": {"on": True, "window": 4, "detected": {}, **kw}}}))

    def caldera(self, **routes):
        def fake(url, method, path, body=None, timeout=8):
            if path == "/api/v2/adversaries":
                return routes.get("advs", [{"adversary_id": "a1", "name": "Hunter", "atomic_ordering": ["x"]}])
            if method == "POST" and path == "/api/v2/operations":
                return routes.get("op", {"id": "op1", "name": "live-fire"})
            if path.startswith("/api/v2/operations/"):
                return routes.get("report", {"state": "running", "chain": [{"ability": {"technique_id": "T1059"}}]})
            return []
        return mock.patch.object(server, "caldera_request", side_effect=fake)

    def test_arming_needs_caldera(self):
        with mock.patch.object(server, "_has_caldera", return_value=False):
            with self.assertRaises(server.ApiError):
                server.set_livefire(LAB, {"on": True})
        with mock.patch.object(server, "_has_caldera", return_value=True):
            server.set_livefire(LAB, {"on": True, "window": 2})
            lf = self.entry()["livefire"]
            self.assertTrue(lf["on"] and lf["next"] and lf["window"] == 2)
            server.set_livefire(LAB, {"on": False})
            self.assertNotIn("next", self.entry()["livefire"])

    def test_it_fires_when_the_time_comes(self):
        self.arm(next=time.time() - 1)
        with self.caldera():
            server.watch_once()
        op = self.entry()["livefire"]["op"]
        self.assertEqual(op["id"], "op1")
        self.assertGreater(op["started"], 0)
        # re-armed for later, not immediately
        self.assertGreater(self.entry()["livefire"]["next"], time.time() + 3000)

    def test_it_waits_until_its_time(self):
        self.arm(next=time.time() + 9999)
        with self.caldera():
            server.watch_once()
        self.assertIsNone(self.entry()["livefire"].get("op"))

    def test_the_detection_mission_appears_and_scores(self):
        self.arm(op={"id": "op1", "name": "live-fire", "started": time.time() - 600, "done": False})
        ids = [m["id"] for m in server._missions(LAB)]
        self.assertIn("livefire", ids)
        with self.caldera(report={"state": "finished", "chain": [{"ability": {"technique_id": "T1021"}}]}):
            miss = server.play_mission(LAB, "me", {"mission": "livefire", "do": "answer", "answer": "T1059"})
            self.assertFalse(miss["correct"])
            good = server.play_mission(LAB, "me", {"mission": "livefire", "do": "answer", "answer": "t1021"})
            self.assertTrue(good["correct"])
        detected = self.entry()["livefire"]["detected"]
        self.assertIn("me", detected)
        self.assertGreaterEqual(detected["me"], 9)   # ~10 minutes

    def test_no_mission_before_anything_fires(self):
        self.arm(next=time.time() + 100)
        self.assertNotIn("livefire", [m["id"] for m in server._missions(LAB)])


class ServerAlerts(ServerCase):
    def test_delivery(self):
        rec = Recorder()
        self.addCleanup(rec.close)
        server.save_alerts({"kind": "ntfy", "server": rec.url, "topic": "bastion-test1"}, "https://192.168.8.10:8443")
        self.assertEqual(server.deliver_alert(server.ALERTS.read(), "Hello", "There", page="#/labs/A"), "")
        method, path, body, headers = rec.seen[0]
        sent = json.loads(body)
        self.assertEqual((method, path, sent["topic"], sent["click"]), ("POST", "/", "bastion-test1", "https://192.168.8.10:8443/#/labs/A"))
        self.assertTrue(headers["User-Agent"].startswith("BASTION/"))
        self.assertEqual(server.alerts_info()["last"]["error"], "")

    def test_refused_delivery_is_explained(self):
        rec = Recorder(status=403)
        self.addCleanup(rec.close)
        server.save_alerts({"kind": "ntfy", "server": rec.url, "topic": "bastion-test1"}, "")
        self.assertIn("refused", server.deliver_alert(server.ALERTS.read(), "a", "b"))
        self.assertEqual(len(rec.seen), 1, "a refusal shouldn't be retried")

    def test_webhook_is_never_sent_to_the_page(self):
        server.save_alerts({"kind": "discord", "webhook": Alerts.HOOK}, "")
        info = server.alerts_info()
        self.assertTrue(info["webhook_set"])
        self.assertNotIn("abc-DEF_1", json.dumps(info))


if __name__ == "__main__":
    unittest.main()
