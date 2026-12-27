#!/usr/bin/env python3
"""Pure-logic unit tests for the lab builder: no Ludus, Proxmox or network needed.

These cover the fiddly helpers that have bitten us before (VM ordering, the refresh
state machine, input validation). Run via tests/run.sh or `python3 -m pytest`/unittest.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
os.environ.setdefault("LAB_WEB_PLAIN_HTTP", "1")
sys.path.insert(0, os.path.join(ROOT, "lib"))
sys.path.insert(0, os.path.join(ROOT, "web"))

import labcore as core          # noqa: E402
import server                   # noqa: E402
from server import vm_order_key, check_lab_id, refresh_status, ApiError  # noqa: E402


class FmtDuration(unittest.TestCase):
    def test_minutes(self):
        self.assertEqual(core.fmt_duration(1), "1 min")
        self.assertEqual(core.fmt_duration(45), "45 min")
        self.assertEqual(core.fmt_duration(59), "59 min")

    def test_hours(self):
        self.assertEqual(core.fmt_duration(60), "1h")
        self.assertEqual(core.fmt_duration(120), "2h")
        self.assertEqual(core.fmt_duration(90), "1h 30m")
        self.assertEqual(core.fmt_duration(125), "2h 5m")

    def test_floor_is_one_minute(self):
        self.assertEqual(core.fmt_duration(0), "1 min")
        self.assertEqual(core.fmt_duration(-10), "1 min")


class SnapshotName(unittest.TestCase):
    def test_valid(self):
        for ok in ("snap1", "a", "good-name_1", "A" * 40):
            self.assertIsNone(core.valid_snapshot_name(ok), ok)

    def test_invalid(self):
        for bad in ("1starts-with-digit", "has space", "-leading-dash", "bad!", "", "A" * 41):
            self.assertIsNotNone(core.valid_snapshot_name(bad), bad)


class OsFamily(unittest.TestCase):
    def test_families(self):
        self.assertEqual(core.os_family("win2022-server-x64"), "windows")
        self.assertEqual(core.os_family("kali-x64"), "kali")
        self.assertEqual(core.os_family("rocky-9-x64"), "redhat")
        self.assertEqual(core.os_family("debian-12-x64"), "debian")
        self.assertEqual(core.os_family("ubuntu-24.04-x64"), "debian")

    def test_default_account(self):
        self.assertEqual(core.default_os_account("win11-x64"), "localuser")
        self.assertEqual(core.default_os_account("kali-x64"), "kali")
        self.assertEqual(core.default_os_account("debian-12-x64"), "debian")
        self.assertEqual(core.default_os_account("ubuntu-24.04-x64"), "localuser")
        self.assertEqual(core.default_os_account("rocky-9-x64"), "localuser")


class IsDc(unittest.TestCase):
    def test_roles(self):
        self.assertTrue(core.is_dc({"domain": {"role": "primary-dc"}}))
        self.assertTrue(core.is_dc({"domain": {"role": "alt-dc"}}))
        self.assertFalse(core.is_dc({"domain": {"role": "member"}}))
        self.assertFalse(core.is_dc({"domain": None}))
        self.assertFalse(core.is_dc({}))


class VmOrder(unittest.TestCase):
    def test_router_first(self):
        self.assertEqual(vm_order_key(True, "10.1.50.254", "r"), (0, 0, 0, "r"))

    def test_grouped_by_subnet(self):
        self.assertEqual(vm_order_key(False, "10.1.10.10", "dc"), (1, 10, 10, "dc"))
        self.assertEqual(vm_order_key(False, "10.1.99.5", "atk"), (1, 99, 5, "atk"))

    def test_no_ip_sinks_to_bottom(self):
        self.assertEqual(vm_order_key(False, "", "x"), (2, 0, 0, "x"))
        self.assertEqual(vm_order_key(False, None, "y"), (2, 0, 0, "y"))

    def test_full_sort(self):
        vms = [
            {"router": False, "ip": "10.1.99.5", "name": "attacker"},
            {"router": False, "ip": "", "name": "pending"},
            {"router": True, "ip": "10.1.50.254", "name": "router"},
            {"router": False, "ip": "10.1.10.11", "name": "ws01"},
            {"router": False, "ip": "10.1.10.10", "name": "dc01"},
        ]
        ordered = [m["name"] for m in sorted(vms, key=lambda m: vm_order_key(m["router"], m["ip"], m["name"]))]
        self.assertEqual(ordered, ["router", "dc01", "ws01", "attacker", "pending"])


class CheckLabId(unittest.TestCase):
    def test_valid(self):
        for ok in ("lab", "lab-1", "a.b_c", "A" * 64, "0"):
            self.assertEqual(check_lab_id(ok), ok)

    def test_invalid(self):
        for bad in ("", "_leading", "has space", "bad/slash", "x" * 65, None):
            with self.assertRaises(ApiError):
                check_lab_id(bad)


class BuildDrift(unittest.TestCase):
    def setUp(self):
        self._start = server._BUILD_SHA_AT_START
        self._read = server._read_git_sha

    def tearDown(self):
        server._BUILD_SHA_AT_START = self._start
        server._read_git_sha = self._read

    def test_stale_when_disk_moved(self):
        server._BUILD_SHA_AT_START = "aaaaaaaa1"
        server._read_git_sha = lambda: "bbbbbbbb2"
        self.assertTrue(server._build_is_stale())

    def test_not_stale_when_same(self):
        server._BUILD_SHA_AT_START = "aaaaaaaa1"
        server._read_git_sha = lambda: "aaaaaaaa1"
        self.assertFalse(server._build_is_stale())

    def test_not_stale_when_unknown(self):
        server._BUILD_SHA_AT_START = None
        server._read_git_sha = lambda: "bbbbbbbb2"
        self.assertFalse(server._build_is_stale())
        server._BUILD_SHA_AT_START = "aaaaaaaa1"
        server._read_git_sha = lambda: None
        self.assertFalse(server._build_is_stale())


class ActivityLog(unittest.TestCase):
    def setUp(self):
        import tempfile
        self._tmp = tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False)
        self._tmp.close()
        self._saved = server.ACTIVITY_FILE
        server.ACTIVITY_FILE = self._tmp.name

    def tearDown(self):
        server.ACTIVITY_FILE = self._saved
        os.unlink(self._tmp.name)

    def test_record_and_read_newest_first(self):
        server.record_activity("JL", "build", "lab", True, "Build started")
        server.record_activity("JL", "power_off", "lab", False, "boom")
        items = server.activity_log()
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["action"], "power_off")   # newest first
        self.assertFalse(items[0]["ok"])
        self.assertEqual(items[1]["action"], "build")
        self.assertTrue(items[1]["ok"])

    def test_limit(self):
        for i in range(10):
            server.record_activity("JL", f"a{i}", "lab", True)
        self.assertEqual(len(server.activity_log(limit=3)), 3)

    def test_never_raises_on_bad_path(self):
        server.ACTIVITY_FILE = "/this/does/not/exist/activity.jsonl"
        server.record_activity("JL", "build", "lab", True)   # must not raise
        self.assertEqual(server.activity_log(), [])


class ToolsAndDashboard(unittest.TestCase):
    def _cfg(self):
        return {"ludus": [
            {"vm_name": "r-dc01", "hostname": "DC01", "template": "win2022-server-x64", "vlan": 10,
             "ip_last_octet": 10, "domain": {"fqdn": "test.lab", "role": "primary-dc"}, "roles": []},
            {"vm_name": "r-ws01", "hostname": "WS01", "template": "win11-x64", "vlan": 10, "ip_last_octet": 11, "roles": []},
            {"vm_name": "r-caldera", "hostname": "CALDERA", "template": "debian-12-x64-server-template", "vlan": 50,
             "ip_last_octet": 15, "ansible_groups": [core.TOOLS_GROUP], "roles": ["homelab.homelab_caldera"]},
        ]}

    def test_tool_defs(self):
        defs = core.tool_defs(self._cfg())
        cald = next((d for d in defs if "CALDERA" in d["label"]), None)
        self.assertIsNotNone(cald)
        self.assertEqual(cald["url_template"], "http://{ip}:8888")
        self.assertEqual((cald["vlan"], cald["octet"]), (50, 15))
        self.assertEqual((cald["username"], cald["password"]), ("red", "admin"))

    def test_tool_logins_formats_ip(self):
        logins = core.tool_logins(self._cfg(), 7)
        cald = next((d for d in logins if "CALDERA" in d["label"]), None)
        self.assertEqual(cald["url"], "http://10.7.50.15:8888")
        self.assertEqual(cald["ip"], "10.7.50.15")

    def test_dashboard_addon_wires_windows_endpoints(self):
        cfg = self._cfg()
        core.apply_addons(cfg, ["dashboard"])
        by = {v["vm_name"]: v for v in cfg["ludus"]}
        # the Windows endpoints get the dashboard role...
        self.assertIn("homelab.homelab_dashboard", str(core.role_names(by["r-ws01"])))
        self.assertIn("homelab.homelab_dashboard", str(core.role_names(by["r-dc01"])))
        # ...the tool server does not...
        self.assertNotIn("homelab_dashboard", str(core.role_names(by["r-caldera"])))
        # ...and the caldera tool def is carried in the role vars.
        self.assertIn("http://{ip}:8888", json.dumps(cfg))
        self.assertIn("homelab_dashboard_tools", json.dumps(cfg))


class DomainPopulation(unittest.TestCase):
    def _cfg(self):
        return {"ludus": [
            {"vm_name": "r-dc01", "hostname": "DC01", "template": "win2022-server-x64", "vlan": 10,
             "ip_last_octet": 10, "domain": {"fqdn": "test.lab", "role": "primary-dc"}, "roles": []},
            {"vm_name": "r-ws01", "hostname": "WS01", "template": "win11-x64", "vlan": 10,
             "ip_last_octet": 11, "domain": {"fqdn": "test.lab", "role": "member"}, "roles": []},
            {"vm_name": "r-lin", "hostname": "LIN", "template": "debian-12-x64-server-template",
             "vlan": 10, "ip_last_octet": 12, "roles": []},
        ]}

    def test_primary_dc_gets_ad_users(self):
        cfg = self._cfg()
        core.populate_domains(cfg)
        by = {v["vm_name"]: v for v in cfg["ludus"]}
        self.assertIn("homelab.homelab_ad_users", str(core.role_names(by["r-dc01"])))
        # members and standalone boxes are left alone
        self.assertNotIn("homelab_ad_users", str(core.role_names(by["r-ws01"])))
        self.assertNotIn("homelab_ad_users", str(core.role_names(by["r-lin"])))

    def test_idempotent(self):
        cfg = self._cfg()
        core.populate_domains(cfg)
        core.populate_domains(cfg)
        dc = next(v for v in cfg["ludus"] if v["vm_name"] == "r-dc01")
        self.assertEqual([str(r) for r in core.role_names(dc)].count("homelab.homelab_ad_users"), 1)

    def test_no_domain_is_untouched(self):
        cfg = {"ludus": [{"vm_name": "s-01", "hostname": "S01", "template": "win11-x64",
                          "vlan": 10, "ip_last_octet": 10, "roles": []}]}
        core.populate_domains(cfg)
        self.assertNotIn("homelab_ad_users", json.dumps(cfg))

    def test_always_on_things_are_not_add_ons(self):
        # wallpaper and endpoint software are applied automatically now, never ticked
        for gone in ("wallpaper", "software"):
            self.assertNotIn(gone, core.ADDON_KEYS)
        cfg = {"ludus": [
            {"vm_name": "r-dc01", "hostname": "DC01", "template": "win2022-server-x64", "vlan": 10,
             "ip_last_octet": 10, "domain": {"fqdn": "t.lab", "role": "primary-dc"}, "roles": []},
            {"vm_name": "r-ws01", "hostname": "WS01", "template": "win11-x64", "vlan": 10, "ip_last_octet": 11, "roles": []}]}
        core.brand_windows(cfg)
        core.install_endpoint_software(cfg)
        by = {v["vm_name"]: [str(r).split(".")[-1] for r in core.role_names(v)] for v in cfg["ludus"]}
        self.assertIn("homelab_wallpaper", by["r-dc01"])            # wallpaper everywhere, DC included
        self.assertIn("homelab_wallpaper", by["r-ws01"])
        self.assertNotIn("homelab_choco_software", by["r-dc01"])    # software never on the DC
        self.assertIn("homelab_choco_software", by["r-ws01"])

    def test_no_role_uses_nonexistent_scheduled_task_module(self):
        import glob
        # win_scheduled_task lives in community.windows, NOT ansible.windows. A role that
        # writes ansible.windows.win_scheduled_task fails the whole build at parse time
        # ("couldn't resolve module/action"), which bit the (now mandatory) wallpaper role.
        for path in glob.glob(os.path.join(ROOT, "source/ansible/roles/*/tasks/*.yml")):
            with open(path) as fh:
                self.assertNotIn("ansible.windows.win_scheduled_task", fh.read(),
                                 f"{path}: win_scheduled_task is in community.windows, not ansible.windows")

    def test_mandatory_wallpaper_role_needs_no_galaxy_collection(self):
        # The wallpaper role runs on every Windows box, so it must not depend on a Galaxy
        # collection (community.*) being installed - it registers its logon task with
        # built-in PowerShell instead.
        with open(os.path.join(ROOT, "source/ansible/roles/homelab_wallpaper/tasks/main.yml")) as fh:
            code = "\n".join(ln for ln in fh if not ln.lstrip().startswith("#"))   # ignore comments
        self.assertNotIn("community.", code)

    def test_old_controls_are_gone(self):
        # the manual AD controls were removed in favour of automatic population
        self.assertNotIn("ad_users", core.ADDON_KEYS)
        self.assertNotIn("badblood", core.ADDON_KEYS)
        custom = core.known_lab("/custom")
        schema = custom["schema"]
        fields = schema({}) if callable(schema) else schema
        self.assertFalse(any(f.get("key") == "ad_users" for f in fields))


class Health(unittest.TestCase):
    def setUp(self):
        self._saved = (server._mem_avail_frac, server._disk_free_frac, server._load_ratio, server._read_net_counters)
        server._net_prev.clear(); server._net_prev.update({"ts": 0, "counters": {}})
        # healthy defaults; individual tests override
        server._mem_avail_frac = lambda: 0.5
        server._disk_free_frac = lambda path="/": 0.5
        server._load_ratio = lambda: 0.5
        server._read_net_counters = lambda: {"nic0": {"rx_err": 0, "rx_drop": 0, "tx_err": 0, "tx_drop": 0}}

    def tearDown(self):
        (server._mem_avail_frac, server._disk_free_frac, server._load_ratio, server._read_net_counters) = self._saved

    def _status_of(self, key):
        return {c["key"]: c["status"] for c in server.compute_health()["checks"]}.get(key)

    def test_all_ok(self):
        self.assertEqual(server.compute_health()["status"], "ok")

    def test_memory_thresholds(self):
        server._mem_avail_frac = lambda: 0.08
        self.assertEqual(self._status_of("mem"), "warn")
        server._mem_avail_frac = lambda: 0.02
        self.assertEqual(self._status_of("mem"), "critical")

    def test_disk_thresholds(self):
        server._disk_free_frac = lambda path="/": 0.05
        self.assertEqual(self._status_of("disk"), "warn")
        server._disk_free_frac = lambda path="/": 0.01
        self.assertEqual(self._status_of("disk"), "critical")

    def test_load_thresholds(self):
        server._load_ratio = lambda: 3.0
        self.assertEqual(self._status_of("load"), "warn")
        server._load_ratio = lambda: 5.0
        self.assertEqual(self._status_of("load"), "critical")

    def test_nic_error_delta(self):
        # first sample = baseline (ok), second sample with new errors = warn/critical
        server.compute_health()
        server._read_net_counters = lambda: {"nic0": {"rx_err": 3, "rx_drop": 0, "tx_err": 2, "tx_drop": 0}}
        self.assertEqual(self._status_of("nic"), "warn")
        server._read_net_counters = lambda: {"nic0": {"rx_err": 30, "rx_drop": 0, "tx_err": 5, "tx_drop": 0}}
        self.assertEqual(self._status_of("nic"), "critical")

    def test_worst_of(self):
        server._disk_free_frac = lambda path="/": 0.01   # critical
        self.assertEqual(server.compute_health()["status"], "critical")

    def test_missing_reader_is_graceful(self):
        server._mem_avail_frac = lambda: None   # skipped, no crash
        rep = server.compute_health()
        self.assertNotIn("mem", [c["key"] for c in rep["checks"]])


class RefreshStatus(unittest.TestCase):
    def setUp(self):
        self._saved = dict(server._refresh_state)

    def tearDown(self):
        server._refresh_state.clear()
        server._refresh_state.update(self._saved)

    def _set(self, **kw):
        server._refresh_state.clear()
        server._refresh_state.update({"running": False, "phase": "idle", "started_at": 0,
                                      "finished_at": 0, "error": None, "sources": [], "total": 0, "done": 0})
        server._refresh_state.update(kw)

    def test_idle(self):
        self._set()
        s = refresh_status()
        self.assertFalse(s["running"])
        self.assertEqual(s["message"], "")

    def test_syncing_counts(self):
        self._set(running=True, phase="syncing", total=3, done=1, started_at=1)
        self.assertEqual(refresh_status()["message"], "Syncing sources (1/3)\u2026")

    def test_phases(self):
        self._set(running=True, phase="listing", started_at=1)
        self.assertIn("sources", refresh_status()["message"].lower())
        self._set(running=True, phase="caching", started_at=1)
        self.assertIn("catalogue", refresh_status()["message"].lower())

    def test_done_and_error(self):
        self._set(running=False, finished_at=10, started_at=1)
        self.assertEqual(refresh_status()["message"], "Catalogue up to date.")
        self._set(running=False, finished_at=10, started_at=1, error="boom")
        self.assertEqual(refresh_status()["message"], "boom")

    def test_elapsed_is_computed(self):
        self._set(running=True, phase="syncing", total=1, done=0, started_at=1)
        self.assertGreaterEqual(refresh_status()["elapsed"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
