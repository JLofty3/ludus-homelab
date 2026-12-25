#!/usr/bin/env bash
# Exercises tools/bake-template.sh against sample Packer templates and asserts the
# injected provisioner lands correctly. No Ludus/Packer needed - dry-run only.
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BAKE="$ROOT/tools/bake-template.sh"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
fails=0
ok()  { echo "  ok  $1"; }
bad() { echo "  FAIL $1"; fails=$((fails + 1)); }

# --- Windows: provisioner injected inside build{}, name renamed, braces balanced ---
mkdir -p "$WORK/win/base"
cat > "$WORK/win/base/win.pkr.hcl" <<'HCL'
source "proxmox-iso" "vm" {
  template_name = "win11-x64-enterprise-template"
}
build {
  sources = ["source.proxmox-iso.vm"]
  provisioner "ansible" { playbook_file = "./main.yml" }
}
HCL
if "$BAKE" --src "$WORK/win/base" --name win11-x64-enterprise-baked-template \
      --type windows --out "$WORK/win/out" >/dev/null 2>&1; then
  f="$WORK/win/out/win11-x64-enterprise-baked-template/win.pkr.hcl"
  python3 - "$f" <<'PY'
import sys
s = open(sys.argv[1]).read()
fails = 0
def c(name, cond):
    global fails
    print(("  ok  " if cond else "  FAIL ") + name)
    if not cond: fails += 1
c("win: template renamed", "win11-x64-enterprise-baked-template" in s and 'enterprise-template"' not in s)
c("win: braces balanced", s.count("{") == s.count("}"))
# powershell provisioner must sit inside the build{} block
bi = s.index("build {"); depth = 0; close = None
for i, ch in enumerate(s[bi:], bi):
    if ch == "{": depth += 1
    elif ch == "}":
        depth -= 1
        if depth == 0: close = i; break
ps = s.find('provisioner "powershell"')
c("win: powershell provisioner present", ps != -1)
c("win: provisioner inside build block", bi < ps < (close or -1))
c("win: choco install present", "choco.exe" in s and "install -y" in s)
sys.exit(1 if fails else 0)
PY
  [ $? -eq 0 ] || fails=$((fails + 1))
else
  bad "win: bake-template.sh exited non-zero"
fi

# --- Linux variant ---
mkdir -p "$WORK/lin/base"
cat > "$WORK/lin/base/d.pkr.hcl" <<'HCL'
source "proxmox-iso" "vm" { template_name = "debian12-x64-server-template" }
build {
  sources = ["source.proxmox-iso.vm"]
  provisioner "shell" { inline = ["echo base"] }
}
HCL
if "$BAKE" --src "$WORK/lin/base" --name debian12-x64-server-baked-template \
      --type linux --out "$WORK/lin/out" >/dev/null 2>&1; then
  f="$WORK/lin/out/debian12-x64-server-baked-template/d.pkr.hcl"
  grep -q "apt-get install" "$f" && ok "linux: apt install injected" || bad "linux: apt install missing"
  python3 -c "s=open('$f').read(); exit(0 if s.count('{')==s.count('}') else 1)" \
    && ok "linux: braces balanced" || bad "linux: braces unbalanced"
else
  bad "linux: bake-template.sh exited non-zero"
fi

# --- No build{} block -> must abort non-zero, not register a broken template ---
mkdir -p "$WORK/nb/base"
echo 'source "proxmox-iso" "vm" { template_name = "x-template" }' > "$WORK/nb/base/x.pkr.hcl"
if "$BAKE" --src "$WORK/nb/base" --name x-baked-template --out "$WORK/nb/out" >/dev/null 2>&1; then
  bad "no-build-block: should have aborted but exited 0"
else
  ok "no-build-block: aborted cleanly"
fi

# --- Guard rails: bad --name is rejected ---
if "$BAKE" --src "$WORK/win/base" --name not-ending-right --out "$WORK/x" >/dev/null 2>&1; then
  bad "validation: accepted a name without -template suffix"
else
  ok "validation: rejected name without -template suffix"
fi

[ "$fails" -eq 0 ] && echo "PASS" || echo "$fails CHECK(S) FAILED"
exit $((fails > 0 ? 1 : 0))
