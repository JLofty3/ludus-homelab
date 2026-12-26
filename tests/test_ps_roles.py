"""Runs the lab's PowerShell instead of only reading it.

The AD population script swallows per-object errors by design, so a bug in it does
not fail a build - it leaves a half-built domain behind. v1.40.0 shipped exactly
that. These tests run it against tests/fake_ad.ps1, which mimics Windows PowerShell
5.1, planting a real random scenario and then checking that every weakness took and
that the lab check and missions agree with what's on the (fake) wire.
Needs `pwsh` (and ansible-playbook for the report); skipped when they're missing."""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "lib"))
import labops as ops  # noqa: E402
import labscenario as scn  # noqa: E402

ROLES = os.path.join(ROOT, "source/ansible/roles")
AD = os.path.join(ROLES, "homelab_ad_users/tasks/main.yml")
ENV = {**os.environ, "DOTNET_SYSTEM_GLOBALIZATION_INVARIANT": "1", "ANSIBLE_NOCOLOR": "1", "ANSIBLE_LOCALHOST_WARNING": "False",
       "ANSIBLE_INVENTORY_UNPARSED_WARNING": "False"}
DEPTS = ["IT", "HR", "Finance", "Sales", "Operations"]


def read(path):
    with open(path) as fh:
        return fh.read()


def scripts():
    """Every PowerShell script we ship: {name: text}."""
    out = {os.path.relpath(f, ROLES): read(f) for f in glob.glob(ROLES + "/homelab_*/files/*.ps1")}

    def walk(tasks, where):
        for t in tasks or []:
            for k, v in t.items():
                if k.endswith(("win_powershell", "win_shell")):
                    out[f"{where}: {t.get('name')}"] = v if isinstance(v, str) else v.get("script") or v.get("cmd") or ""
            for b in ("block", "rescue", "always"):
                walk(t.get(b), where)
    for f in glob.glob(ROLES + "/homelab_*/tasks/*.yml"):
        walk(yaml.safe_load(read(f)), os.path.relpath(f, ROLES))
    return out


def populate(scenario=None, count=25, password="Password123!", depts=DEPTS, vulns=True, runs=1, not_ready=0, then=()):
    """Run the role's planting script against the fake AD. Pass a scenario, or leave
    it out to exercise the legacy path from the old count/password/groups/vulns vars."""
    script = yaml.safe_load(read(AD))[0]["ansible.windows.win_powershell"]["script"]
    params = {"ScenarioJson": json.dumps(scenario) if scenario else "{}",
              "Count": count, "Password": password, "GroupsJson": json.dumps(depts), "Vulns": vulns}
    with tempfile.TemporaryDirectory() as d:
        with open(d + "/s.ps1", "w") as fh:
            fh.write(script)
        with open(d + "/p.json", "w") as fh:
            json.dump(params, fh)
        for i, text in enumerate(then):
            with open(f"{d}/then{i}.ps1", "w") as fh:
                fh.write(text)
        r = subprocess.run(["pwsh", "-NoLogo", "-NoProfile", "-File", os.path.join(ROOT, "tests/fake_ad.ps1"),
                            d + "/s.ps1", d + "/p.json", str(runs), str(not_ready),
                            ";".join(f"{d}/then{i}.ps1" for i in range(len(then)))],
                           capture_output=True, text=True, env=ENV, timeout=180)
    if not r.stdout.strip():
        raise AssertionError("fake AD produced nothing: " + r.stderr[-800:])
    return json.loads(r.stdout.strip().splitlines()[-1])


class Traps(unittest.TestCase):
    """PowerShell mistakes that parse fine and then quietly do the wrong thing."""

    def test_no_known_traps(self):
        for name, text in scripts().items():
            code = re.sub(r"(?m)^\s*#.*$", "", text)
            block = re.search(r"param\s*\((.*?)\)\s*\n", code, re.S)
            typed = {v.lower() for v in re.findall(r"\[(?:string|int|bool)[^\]]*\]\s*\$(\w+)", block.group(1))} if block else set()
            for var in re.findall(r"(?m)^\s*\$(\w+)\s*=", code):
                self.assertNotIn(var.lower(), typed, f"{name}: ${var} reuses a typed parameter (names ignore case)")
            self.assertNotRegex(code, r"@\(\s*ConvertFrom-Json", f"{name}: 5.1 returns a JSON array as one object; use @((...))")
            self.assertNotRegex(code, r'"[^"\n]*\$(?!env:|script:|global:|using:)\w+:\w', f'{name}: "$var:x" needs "${{var}}:x"')


def expert_scenario(seed=5):
    """A single, self-consistent scenario that carries every weakness type, so one
    planting run exercises them all. Any type the random draw missed is added using
    this scenario's own users and its own kerberoast account, so every reference
    resolves (no dangling who/over)."""
    s = scn.build_scenario(seed, "expert")
    have = {w["type"]: w for w in s["weaknesses"]}
    kerb = next(w["account"] for w in s["weaknesses"] if w["type"] == "kerberoast")
    used = {w.get("who") for w in s["weaknesses"]}
    spare = (p["sam"] for p in s["users"] if p["sam"] not in used)
    extra = {
        "asrep": lambda: {"type": "asrep", "who": next(spare)},
        "genericall": lambda: {"type": "genericall", "who": next(spare), "over": kerb},
        "desc_password": lambda: {"type": "desc_password", "account": "svc-desc", "display": "x", "password": "Welcome1!", "dept": "IT"},
        "priv_group": lambda: {"type": "priv_group", "who": next(spare), "group": "Backup Operators"},
        "unconstrained": lambda: {"type": "unconstrained", "account": "svc-deleg", "display": "x", "spn": "HTTP/x.{dns}", "dept": "IT"},
        "dcsync": lambda: {"type": "dcsync", "who": next(spare)},
        "nested_admins": lambda: {"type": "nested_admins", "who": next(spare), "group": "IT Admins"},
    }
    for t in scn.POOL:
        if t not in have and t in extra:
            have[t] = extra[t]()
    s["weaknesses"] = [have[t] for t in scn.POOL if t in have]
    return s


@unittest.skipUnless(shutil.which("pwsh"), "pwsh not installed")
class PlantScenario(unittest.TestCase):
    def test_a_random_scenario_is_planted_in_full(self):
        s = expert_scenario()
        o = populate(s)
        self.assertIsNone(o["error"])
        self.assertEqual(o["result"]["problems"], [])
        people = [u for u in o["users"] if u["SamAccountName"] in {p["sam"] for p in s["users"]}]
        self.assertEqual(len(people), len(s["users"]))
        self.assertEqual(o["ous"], sorted(s["groups"]))
        self.assertEqual({u["Password"] for u in people}, {s["password"]})
        self.assertEqual(o["result"]["planted"] and len(o["result"]["planted"]), len(s["weaknesses"]))

    def test_each_weakness_type_really_took(self):
        s = expert_scenario()
        o = populate(s)
        by = {u["SamAccountName"]: u for u in o["users"]}
        w = {x["type"]: x for x in s["weaknesses"]}
        self.assertTrue(any(by[w["kerberoast"]["account"]]["SPN"]))
        self.assertTrue(by[w["asrep"]["who"]]["NoPreAuth"])
        self.assertTrue(by[w["unconstrained"]["account"]]["Deleg"])
        self.assertIn(w["desc_password"]["password"], by[w["desc_password"]["account"]]["Description"])
        self.assertIn("GenericAll", [r["Right"] for r in o["acl"][by[w["genericall"]["over"]]["DistinguishedName"]]])
        self.assertEqual(sorted(r["ObjectType"] for r in o["acl"]["DC=range,DC=lab"]),
                         sorted(["1131f6aa-9c07-11d1-f79f-00c04fc2dcd2", "1131f6ad-9c07-11d1-f79f-00c04fc2dcd2"]))
        self.assertIn(w["priv_group"]["who"], o["groups"][w["priv_group"]["group"]])
        self.assertIn(w["nested_admins"]["group"], o["groups"]["Domain Admins"])
        self.assertIn(w["nested_admins"]["who"], o["groups"][w["nested_admins"]["group"]])

    def test_rebuild_adds_nobody_twice(self):
        s = scn.build_scenario(3, "medium")
        o = populate(s, runs=2)
        self.assertEqual((o["result"]["made"], o["result"]["present"]), (0, len(s["users"])))

    def test_waits_for_a_directory_that_is_still_starting(self):
        s = scn.build_scenario(3, "easy")
        self.assertEqual(populate(s, not_ready=5)["result"]["present"], len(s["users"]))
        self.assertIn("didn't respond", populate(s, not_ready=99)["error"])


@unittest.skipUnless(shutil.which("pwsh"), "pwsh not installed")
class LegacyPath(unittest.TestCase):
    """A config saved before this feature has no scenario: the role rebuilds the
    classic fixed domain, which must still match the legacy scenario the GUI uses."""

    def test_old_vars_plant_the_classic_domain(self):
        o = populate(None)   # no scenario -> legacy path
        people = [u for u in o["users"] if u["SamAccountName"] not in ("svc-sql",)]
        self.assertEqual((len(people), o["ous"]), (25, sorted(DEPTS)))
        by = {u["SamAccountName"]: u for u in o["users"]}
        self.assertTrue(any(by["svc-sql"]["SPN"]))
        self.assertTrue(by["james.smith"]["NoPreAuth"])          # first user, as the old role did
        self.assertIn("GenericAll", [r["Right"] for r in o["acl"][by["svc-sql"]["DistinguishedName"]]])
        self.assertEqual(by["svc-sql"]["DistinguishedName"].count("OU=IT"), 1)

    def test_legacy_scenario_targets_match_what_was_planted(self):
        o = populate(None)
        leg = scn.legacy_scenario()
        by = {w["type"]: w for w in leg["weaknesses"]}
        self.assertEqual(by["asrep"]["who"], "james.smith")
        self.assertEqual(by["genericall"]["who"], "mary.davis")
        self.assertIn("mary.davis", [u["SamAccountName"] for u in o["users"]])


@unittest.skipUnless(shutil.which("pwsh"), "pwsh not installed")
class CheckLooksInside(unittest.TestCase):
    """The lab check's probe, run against the domain the role actually built."""

    def test_probe_sees_every_planted_weakness(self):
        s = expert_scenario()
        seen = ops.last_json(populate(s, then=[ops.domain_probe(s)])["then"][0])
        self.assertEqual(seen["people"], len(s["users"]))
        self.assertEqual(seen["departments"], len(s["groups"]))
        self.assertTrue(all(seen["weak"].values()), seen["weak"])
        self.assertEqual(set(seen["weak"]), {w["type"] for w in s["weaknesses"]})

    def test_probe_reports_a_weakness_that_did_not_take(self):
        s = scn.build_scenario(9, "easy")
        # Probe for an extra weakness the role was never asked to plant.
        probe_for = {**s, "weaknesses": s["weaknesses"] + [{"type": "priv_group", "who": "nobody.here", "group": "Backup Operators"}]}
        seen = ops.last_json(populate(s, then=[ops.domain_probe(probe_for)])["then"][0])
        self.assertFalse(seen["weak"]["priv_group"])
        self.assertTrue(seen["weak"]["kerberoast"])

    def test_mission_answers_match_the_real_domain(self):
        s = expert_scenario()
        cfg = {"ludus": [{"vm_name": "x-dc01", "hostname": "DC01", "template": "win2022-server-x64-template",
                          "vlan": 10, "ip_last_octet": 10, "domain": {"fqdn": "range.lab", "role": "primary-dc"},
                          "roles": ["homelab.homelab_ad_users"],
                          "role_vars": {"ad_users_scenario": s}}]}
        m = {x["id"]: x for x in ops.missions_for(cfg)}
        o = populate(s)
        by = {u["SamAccountName"]: u for u in o["users"]}
        # The account the SPN is on is the odd-one answer; its password is the crack answer.
        spn_accounts = [u for u, x in by.items() if any(x["SPN"]) and u in {w["account"] for w in s["weaknesses"] if w["type"] == "kerberoast"}]
        self.assertEqual(m["odd-one"]["answers"], spn_accounts)
        self.assertTrue(ops.answer_ok(m["crack"], by[m["odd-one"]["answers"][0]]["Password"]))
        self.assertTrue(ops.answer_ok(m["asrep"], next(u for u, x in by.items() if x["NoPreAuth"])))
        self.assertTrue(ops.answer_ok(m["crowd"], len(o["groups"][s["crowd"]["dept"]])))

    def test_prove_it_round_trips(self):
        s = scn.build_scenario(2, "easy")   # easy always has genericall + own-it
        over = next(w["over"] for w in s["weaknesses"] if w["type"] == "genericall")
        o = populate(s, then=[ops.owned_probe(over), f"Set-ADUser {over} -Description OWNED", ops.owned_probe(over)])
        self.assertNotIn("OWNED", o["then"][0])
        self.assertEqual(o["then"][2], "OWNED")

    def test_windows_probe(self):
        o = populate(scn.build_scenario(1, "easy"),
                     then=[ops.windows_probe(["Elastic Agent", "Sysmon*", "WazuhSvc", "Velociraptor"])])
        self.assertEqual(ops.last_json(o["then"][0]), {"domain": "range.lab", "trust": True, "services": {
            "Elastic Agent": "Running", "Sysmon*": "Running", "WazuhSvc": "Stopped", "Velociraptor": "missing"}})

    def test_encoded_command_survives(self):
        r = subprocess.run(["pwsh", *ops.powershell("Write-Output \"it's a \\ 'test' & \u00e9\"")[1:]], capture_output=True, text=True, env=ENV)
        self.assertEqual(r.stdout.strip(), "it's a \\ 'test' & \u00e9")


@unittest.skipUnless(shutil.which("ansible-playbook"), "ansible not installed")
class ReportIsLoud(unittest.TestCase):
    def play(self, result):
        play = [{"hosts": "localhost", "gather_facts": False, "vars": {"ad_users_result": result},
                 "tasks": yaml.safe_load(read(AD))[1:]}]
        with tempfile.NamedTemporaryFile("w", suffix=".yml") as fh:
            yaml.safe_dump(play, fh)
            fh.flush()
            r = subprocess.run(["ansible-playbook", "-i", "localhost,", "-c", "local", fh.name], capture_output=True, text=True, env=ENV, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)                # never costs you the range
        return r.stdout

    def test_good_domain_is_quiet(self):
        out = self.play({"result": {"present": 25, "wanted": 25, "ous": 5, "planted": ["kerberoast svc-sql"], "problems": []}})
        self.assertIn("25 of 25 users in 5 department OUs", out)
        self.assertNotIn("fatal:", out)

    def test_bad_domain_shows_in_the_log(self):
        out = self.play({"result": {"present": 3, "wanted": 25, "ous": 5, "planted": [], "problems": ["user a.b: access denied"]}})
        self.assertIn("fatal:", out)
        self.assertIn("user a.b: access denied", out)
        out = self.play({"failed": True, "result": {}, "error": [{"output": "Active Directory didn't respond"}]})
        self.assertIn("Active Directory didn't respond", out)


if __name__ == "__main__":
    unittest.main()
