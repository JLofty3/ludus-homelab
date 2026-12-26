"""Runs the lab's PowerShell instead of only reading it.

The AD population script swallows per-object errors by design, so a bug in it does
not fail a build - it leaves an empty domain behind. v1.40.0 shipped exactly that.
These tests run it against tests/fake_ad.ps1, which mimics Windows PowerShell 5.1.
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


def populate(runs=1, not_ready=0, count=25, vulns=True, depts=DEPTS, then=()):
    script = yaml.safe_load(read(AD))[0]["ansible.windows.win_powershell"]["script"]
    with tempfile.TemporaryDirectory() as d:
        with open(d + "/s.ps1", "w") as fh:
            fh.write(script)
        with open(d + "/p.json", "w") as fh:
            json.dump({"Count": count, "Password": "Password123!", "GroupsJson": json.dumps(depts), "Vulns": vulns}, fh)
        for i, text in enumerate(then):
            with open(f"{d}/then{i}.ps1", "w") as fh:
                fh.write(text)
        r = subprocess.run(["pwsh", "-NoLogo", "-NoProfile", "-File", os.path.join(ROOT, "tests/fake_ad.ps1"),
                            d + "/s.ps1", d + "/p.json", str(runs), str(not_ready), ";".join(f"{d}/then{i}.ps1" for i in range(len(then)))], capture_output=True, text=True, env=ENV, timeout=120)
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


@unittest.skipUnless(shutil.which("pwsh"), "pwsh not installed")
class PopulateDomain(unittest.TestCase):
    def test_fills_the_domain(self):
        o = populate()
        people = [u for u in o["users"] if u["SamAccountName"] != "svc-sql"]
        self.assertIsNone(o["error"])
        self.assertEqual(o["result"]["problems"], [])
        self.assertEqual((len(people), o["ous"]), (25, sorted(DEPTS)))
        self.assertEqual({k: len(v) for k, v in o["groups"].items()}, {d: 5 for d in DEPTS})
        self.assertTrue(all(",OU=" in u["DistinguishedName"] for u in people))
        self.assertGreater(len({u["Surname"] for u in people}), 20)          # not 25 people called Smith
        self.assertEqual({u["Password"] for u in o["users"]}, {"Password123!"})

    def test_weaknesses_are_really_there(self):
        o = populate()
        svc = next(u for u in o["users"] if u["SamAccountName"] == "svc-sql")
        self.assertEqual(svc["SPN"], ["MSSQLSvc/sql.range.lab:1433"])
        self.assertEqual(len([u for u in o["users"] if u["NoPreAuth"]]), 1)
        self.assertEqual([r["Right"] for r in o["acl"][svc["DistinguishedName"]]], ["GenericAll"])
        clean = populate(vulns=False)
        self.assertEqual((clean["acl"], [u for u in clean["users"] if u["NoPreAuth"] or any(u["SPN"])]), ({}, []))

    def test_rebuild_adds_nobody_twice(self):
        o = populate(runs=2)
        self.assertEqual((len(o["users"]), o["result"]["made"], o["result"]["present"]), (26, 0, 25))

    def test_waits_for_a_directory_that_is_still_starting(self):
        self.assertEqual(populate(not_ready=5)["result"]["present"], 25)
        self.assertIn("didn't respond", populate(not_ready=99)["error"])

    def test_edges(self):
        self.assertEqual(populate(count=676)["result"]["present"], 676)       # every name pair, no clashes
        self.assertEqual(populate(depts=[])["result"]["present"], 25)
        self.assertEqual(populate(depts=["Ops"])["ous"], ["Ops"])


@unittest.skipUnless(shutil.which("pwsh"), "pwsh not installed")
class CheckLooksInside(unittest.TestCase):
    """The lab check's own scripts, run against the domain the real script made."""

    def test_domain_probe_agrees_with_the_population_script(self):
        seen = ops.last_json(populate(then=[ops.domain_probe()])["then"][0])
        self.assertEqual(seen, {"people": 25, "departments": 5, "spn": True, "nopreauth": True, "control": True})
        seen = ops.last_json(populate(vulns=False, then=[ops.domain_probe()])["then"][0])
        self.assertEqual(seen, {"people": 25, "departments": 5, "spn": False, "nopreauth": False, "control": False})

    def test_mission_answers_are_true(self):
        o = populate(then=[ops.owned_probe(), f"Set-ADUser {ops.AD_SERVICE} -Description OWNED", ops.owned_probe()])
        cfg = {"ludus": [{"vm_name": "x-dc01", "hostname": "DC01", "template": "win2022-server-x64-template", "vlan": 10, "ip_last_octet": 10,
                          "domain": {"fqdn": "range.lab", "role": "primary-dc"}, "roles": ["homelab.homelab_ad_users"]}]}
        m = {x["id"]: x for x in ops.missions_for(cfg)}
        by = {u["SamAccountName"]: u for u in o["users"]}
        self.assertTrue(ops.answer_ok(m["crowd"], len(o["groups"]["Finance"])))
        self.assertEqual([u for u, x in by.items() if any(x["SPN"])], m["odd-one"]["answers"])
        self.assertEqual([by[ops.AD_SERVICE]["Password"]], m["crack"]["answers"])
        self.assertEqual([u for u, x in by.items() if x["NoPreAuth"]], m["no-preauth"]["answers"])
        self.assertEqual(["S-" + a for a in m["permissions"]["answers"]], [r["Who"] for r in o["acl"][by[ops.AD_SERVICE]["DistinguishedName"]]])
        self.assertNotIn("OWNED", o["then"][0])
        self.assertEqual(o["then"][2], "OWNED")

    def test_windows_probe(self):
        o = populate(then=[ops.windows_probe(["Elastic Agent", "Sysmon*", "WazuhSvc", "Velociraptor"])])
        self.assertEqual(ops.last_json(o["then"][0]), {"domain": "range.lab", "trust": True, "services": {
            "Elastic Agent": "Running", "Sysmon*": "Running", "WazuhSvc": "Stopped", "Velociraptor": "missing"}})

    def test_encoded_command_survives(self):
        r = subprocess.run(["pwsh", *ops.powershell("Write-Output \"it's a \\ 'test' & \u00e9\"")[1:]], capture_output=True, text=True, env=ENV)
        self.assertEqual(r.stdout.strip(), "it's a \\ 'test' & \u00e9")


@unittest.skipUnless(shutil.which("ansible-playbook"), "ansible not installed")
class ReportIsLoud(unittest.TestCase):
    def play(self, result):
        play = [{"hosts": "localhost", "gather_facts": False, "vars": {"ad_users_count": 25, "ad_users_result": result},
                 "tasks": yaml.safe_load(read(AD))[1:]}]
        with tempfile.NamedTemporaryFile("w", suffix=".yml") as fh:
            yaml.safe_dump(play, fh)
            fh.flush()
            r = subprocess.run(["ansible-playbook", "-i", "localhost,", "-c", "local", fh.name], capture_output=True, text=True, env=ENV, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)                # never costs you the range
        return r.stdout

    def test_good_domain_is_quiet(self):
        out = self.play({"result": {"present": 25, "ous": 5, "weak": ["kerberoastable svc-sql"], "problems": []}})
        self.assertIn("25 of 25 users in 5 department OUs", out)
        self.assertNotIn("fatal:", out)

    def test_bad_domain_shows_in_the_log(self):
        out = self.play({"result": {"present": 3, "ous": 5, "weak": [], "problems": ["user a.b: access denied"]}})
        self.assertIn("fatal:", out)
        self.assertIn("user a.b: access denied", out)
        out = self.play({"failed": True, "result": {}, "error": [{"output": "Active Directory didn't respond"}]})
        self.assertIn("0 of 25 users", out)
        self.assertIn("Active Directory didn't respond", out)


if __name__ == "__main__":
    unittest.main()
