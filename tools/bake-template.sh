#!/usr/bin/env bash
# Bake common software into a Ludus template so per-lab builds skip the installs.
#
# Run this ON THE LUDUS NODE. It clones an existing (base) template's Packer
# directory - so it inherits the correct ISO/Autounattend/connection config for
# your Ludus version - renames it, injects ONE extra provisioner that installs the
# common apps during the image build, validates the result, and registers it with
# `ludus templates add`. You then build it once; every lab that uses the baked
# template comes up without re-installing those apps.
#
# It is DRY-RUN by default: it shows exactly what it will do and writes the baked
# template dir, but only registers it with Ludus when you pass --apply. Review the
# generated .pkr.hcl before applying. See tools/bake-template.README.md.
#
# Usage:
#   tools/bake-template.sh --src /opt/ludus/packer/win11-22h2-x64-enterprise \
#       --name win11-22h2-x64-enterprise-baked-template [--type windows] \
#       [--packages "googlechrome firefox 7zip notepadplusplus vlc putty adobereader"] \
#       [--out ~/baked-templates] [--apply]
set -euo pipefail

SRC="" NAME="" TYPE="windows" OUT="${HOME}/baked-templates" APPLY=0
PACKAGES="googlechrome firefox 7zip notepadplusplus vlc putty adobereader"
APT_PACKAGES="curl wget vim git htop jq unzip"

die() { echo "error: $*" >&2; exit 1; }
say() { echo "[bake] $*"; }

while [ $# -gt 0 ]; do
  case "$1" in
    --src) SRC="${2:-}"; shift 2 ;;
    --name) NAME="${2:-}"; shift 2 ;;
    --type) TYPE="${2:-}"; shift 2 ;;
    --packages) PACKAGES="${2:-}"; shift 2 ;;
    --apt-packages) APT_PACKAGES="${2:-}"; shift 2 ;;
    --out) OUT="${2:-}"; shift 2 ;;
    --apply) APPLY=1; shift ;;
    -h|--help) grep -E '^#( |$)' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown argument: $1 (try --help)" ;;
  esac
done

[ -n "$SRC" ] || die "--src <base template packer dir> is required"
[ -n "$NAME" ] || die "--name <new template name> is required"
[ -d "$SRC" ] || die "--src dir not found: $SRC (built-in templates live in /opt/ludus/packer/<t>, user ones in /opt/ludus/users/<you>/packer/<t>)"
case "$NAME" in *-template) : ;; *) die "--name must end in '-template' (Ludus reads the template name from the first *-template string)";; esac
case "$TYPE" in windows|linux) : ;; *) die "--type must be 'windows' or 'linux'";; esac

PKR="$(find "$SRC" -maxdepth 1 -name '*.pkr.hcl' | head -n1)"
[ -n "$PKR" ] || die "no .pkr.hcl found in $SRC"

# The base template's name = first quoted string containing -template in the HCL.
BASE_NAME="$(grep -oE '"[^"]*-template"' "$PKR" | head -n1 | tr -d '"')"
[ -n "$BASE_NAME" ] || die "couldn't read the base template name from $PKR"
say "base template : $BASE_NAME"
say "baked template: $NAME"
[ "$BASE_NAME" != "$NAME" ] || die "--name must differ from the base template name"

DEST="$OUT/$NAME"
say "output dir    : $DEST"
rm -rf "$DEST"; mkdir -p "$DEST"
cp -a "$SRC"/. "$DEST"/
DEST_PKR="$DEST/$(basename "$PKR")"

# Rename the template everywhere it appears so the baked image is a distinct entry.
# Use a literal (non-regex) replace of the exact base name string.
python3 - "$DEST_PKR" "$BASE_NAME" "$NAME" <<'PY'
import sys
path, old, new = sys.argv[1], sys.argv[2], sys.argv[3]
s = open(path).read()
open(path, "w").write(s.replace(old, new))
PY

# Build the provisioner that installs the common software during the image build.
PROV_FILE="$(mktemp)"
trap 'rm -f "$PROV_FILE"' EXIT
if [ "$TYPE" = "windows" ]; then
  # Install Chocolatey, then the apps with its full path (PATH isn't refreshed
  # within a single Packer run). choco is idempotent, so this is safe to re-bake.
  {
    echo '  provisioner "powershell" {'
    echo '    inline = ['
    echo '      "Set-ExecutionPolicy Bypass -Scope Process -Force",'
    echo '      "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12",'
    echo '      "if (-not (Test-Path \"$env:ProgramData\\chocolatey\\bin\\choco.exe\")) { iex ((New-Object System.Net.WebClient).DownloadString(\"https://community.chocolatey.org/install.ps1\")) }",'
    echo "      \"& \\\"\$env:ProgramData\\\\chocolatey\\\\bin\\\\choco.exe\\\" install -y --no-progress $PACKAGES\""
    echo '    ]'
    echo '  }'
  } > "$PROV_FILE"
else
  {
    echo '  provisioner "shell" {'
    echo '    inline = ['
    echo '      "export DEBIAN_FRONTEND=noninteractive",'
    echo '      "sudo apt-get update",'
    echo "      \"sudo apt-get install -y $APT_PACKAGES\""
    echo '    ]'
    echo '  }'
  } > "$PROV_FILE"
fi

# Insert the provisioner just before the closing brace of the first build{} block,
# so it runs after the base provisioning. Brace-depth aware. Exits 2 if it can't
# find the build block (then we stop rather than register a broken template).
TMP_OUT="$(mktemp)"
if ! awk -v pf="$PROV_FILE" '
  BEGIN { while ((getline l < pf) > 0) prov = prov l ORS; close(pf); depth=0; inb=0; done=0 }
  {
    if (done) { print; next }
    if (!inb && $0 ~ /build[ \t]*{/) { inb=1 }
    if (!inb) { print; next }
    t=$0; o=gsub(/{/,"",t); t=$0; c=gsub(/}/,"",t)
    if (depth + o - c <= 0 && c > 0) { printf "%s", prov; print; done=1; inb=0; next }
    depth += o - c; print
  }
  END { if (!done) exit 2 }
' "$DEST_PKR" > "$TMP_OUT"; then
  die "couldn't find a build{} block to inject into. Bake it manually - see tools/bake-template.README.md for the exact provisioner block to paste."
fi
mv "$TMP_OUT" "$DEST_PKR"
say "injected the install provisioner into $(basename "$DEST_PKR")"

# Validate the HCL if packer is available (best-effort).
if command -v packer >/dev/null 2>&1; then
  packer fmt "$DEST" >/dev/null 2>&1 || true
  if packer validate "$DEST" >/dev/null 2>&1; then say "packer validate: OK"; else
    echo "[bake] WARNING: packer validate reported problems; review $DEST_PKR before applying." >&2
  fi
else
  say "packer not on PATH - skipping validate (review $DEST_PKR yourself)"
fi

if [ "$APPLY" -eq 0 ]; then
  cat <<EOF

[bake] DRY RUN complete. Baked template written to:
         $DEST
       Review $DEST_PKR, then register + build it:
         ludus templates add -d "$DEST"
         ludus templates build -n "$NAME"
       Or re-run this command with --apply to register it now.
EOF
  exit 0
fi

command -v ludus >/dev/null 2>&1 || die "ludus CLI not found on PATH"
say "registering with Ludus: ludus templates add -d $DEST"
ludus templates add -d "$DEST"
cat <<EOF

[bake] Registered '$NAME'. Build it (this takes a while, once):
         ludus templates build -n "$NAME"
       Then select it in the Custom lab, or set it as a template in a blueprint.
EOF
