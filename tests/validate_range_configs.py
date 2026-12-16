#!/usr/bin/env python3
"""Validate every blueprint and generated range config against the Ludus
invariants that, if broken, make `ludus range config set` reject the whole
range. Runs fully offline (no node needed).

It checks the raw blueprints and then the config produced for each blueprint
across its options, workstation counts and the security add-ons, asserting:

  * every VM declares exactly one OS block (windows / linux / macOS)
    - this is the "ludus.N: windows is required (oneOf)" error
  * no duplicate vm_name, and no duplicate (vlan, ip_last_octet)
  * ip_last_octet is in range (1-254)
  * every role dependency (depends_on) points at a VM that exists

Usage:  python3 tests/validate_range_configs.py
Exit code is non-zero if anything fails, so it can gate a commit/CI.
"""
import os
import sys
import glob

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "lib"))
import labcore as core  # noqa: E402

PASSWORD = "Sup3rSecret!"
ADDON_SINGLES = ["elastic", "wazuh", "velociraptor", "arkime", "caldera",
                 "atomic", "sysmon", "ghosts", "badblood", "dfir_tools"]
ADDON_COMBOS = [["caldera", "atomic"], ["elastic", "sysmon"],
                ["velociraptor", "arkime"], ["caldera", "atomic", "velociraptor", "elastic"]]
# Add-ons are only meaningful on the full attack-range blueprints.
ADDON_LABS = {"/ad-basic", "/detection-lab", "/soc-lab"}

errors = []
checks = 0


def blueprints():
    for path in sorted(glob.glob(os.path.join(ROOT, "source/blueprints/*/range-config.yml"))):
        name = os.path.basename(os.path.dirname(path))
        yield "/" + name, yaml.safe_load(open(path))


def check(label, cfg):
    global checks
    checks += 1
    names, pairs = set(), set()
    present = {str(v.get("vm_name", "")) for v in core.vms(cfg)}
    for i, v in enumerate(core.vms(cfg)):
        nm = str(v.get("vm_name", ""))
        have = [k for k in ("windows", "linux", "macOS") if k in v]
        if len(have) != 1:
            errors.append(f"{label} ludus.{i} {nm}: must have exactly one OS block, has {have or 'NONE'}")
        if nm in names:
            errors.append(f"{label}: duplicate vm_name {nm}")
        names.add(nm)
        vlan, octet = v.get("vlan"), v.get("ip_last_octet")
        if not isinstance(octet, int) or not (1 <= octet <= 254):
            errors.append(f"{label} {nm}: bad ip_last_octet {octet!r}")
        if isinstance(vlan, int) and isinstance(octet, int):
            if (vlan, octet) in pairs:
                errors.append(f"{label} {nm}: duplicate ip {vlan}.{octet}")
            pairs.add((vlan, octet))
        for r in (v.get("roles") or []):
            if isinstance(r, dict):
                for dep in (r.get("depends_on") or []):
                    tgt = str(dep.get("vm_name", ""))
                    if tgt and tgt not in present:
                        errors.append(f"{label} {nm}: depends_on points at missing VM {tgt}")


def default_options(suffix, base):
    """Fill required fields (passwords) so a build with 'defaults' validates."""
    out = {}
    for f in core.lab_schema(suffix, base):
        if f.get("validate") == "password" or f.get("type") == "password":
            out[f["key"]] = PASSWORD
    return out


def build(suffix, base, options, addons, tag):
    try:
        schema = core.lab_schema(suffix, base)
        opts = core.validate_options(schema, options)
        cfg, _ = core.build_lab_config(suffix, base, opts, addons=addons,
                                       dfir_template="win11-23h2-x64-enterprise-template")
        check(f"{suffix}[{tag}]", cfg)
    except Exception as e:  # a genuine build error is itself a failure
        errors.append(f"{suffix}[{tag}] raised {e.__class__.__name__}: {e}")


def main():
    for suffix, base in blueprints():
        check(f"{suffix}[raw]", base)
        defaults = default_options(suffix, base)
        build(suffix, base, defaults, (), "defaults")
        for f in core.lab_schema(suffix, base):
            opts = f.get("options")
            if f.get("type") in ("select", "choice", "radio") and opts:
                for opt in opts:
                    val = opt.get("value", opt) if isinstance(opt, dict) else opt
                    build(suffix, base, {**defaults, f["key"]: val}, (), f"{f['key']}={val}")
            if f.get("type") in ("number", "int", "range"):
                lo = f.get("min", 1)
                for n in (lo, lo + 1, f.get("max", lo + 1)):
                    build(suffix, base, {**defaults, f["key"]: n}, (), f"{f['key']}={n}")
        if suffix in ADDON_LABS:
            for a in ADDON_SINGLES:
                build(suffix, base, defaults, [a], f"+{a}")
            for combo in ADDON_COMBOS:
                build(suffix, base, defaults, combo, "+" + ",".join(combo))

    print(f"configs checked: {checks}")
    if errors:
        print(f"FAILED — {len(errors)} problem(s):")
        for e in errors:
            print("  -", e)
        return 1
    print("OK — all blueprints and generated configs satisfy the Ludus invariants")
    return 0


if __name__ == "__main__":
    sys.exit(main())
