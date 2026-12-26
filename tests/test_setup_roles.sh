#!/usr/bin/env bash
# Runs setup.sh's add-on role code against a stand-in `ludus`, including with the
# download site down (which once removed roles that were working), and checks that
# lab-update retries an unfinished setup. No Ludus or network needed.
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
fails=0
check() { if [[ "$2" == "$3" ]]; then echo "  ok  $1"; else echo "  FAIL $1: wanted [$3], got [$2]"; fails=$((fails + 1)); fi; }

mkdir -p "$WORK/bin" "$WORK/roles"
cat > "$WORK/bin/ludus" <<'FAKE'
#!/usr/bin/env bash
# One file per installed role in $ROLES. GALAXY=down / GITHUB=down / OLD=1 (no --no-deps).
echo "$*" >> "$ROLES/../calls"
case "$1 $2 $3" in
  "ansible role list")
    [[ "${LIST:-}" == broken ]] && { echo "server error"; exit 1; }
    ls "$ROLES" | python3 -c 'import json,sys; print(json.dumps([{"name": n.strip()} for n in sys.stdin]))' ;;
  "ansible role add")
    case "$4" in
      https://*) [[ "${GITHUB:-}" == down ]] && { echo "[ERROR] 503" >&2; exit 1; }; touch "$ROLES/${4##*,}" ;;
      *) [[ "${GALAXY:-}" == down ]] && { echo "- $4 was NOT installed successfully: 503" >&2; exit 1; }; touch "$ROLES/$4" ;;
    esac ;;
  "source add homelab")
    if [[ " $* " == *" --no-deps "* ]]; then [[ -n "${OLD:-}" ]] && { echo "unknown flag: --no-deps" >&2; exit 1; }; exit 0; fi
    # what ansible-galaxy does when forced: delete first, then try to download
    if [[ " $* " == *" --force "* ]]; then rm -f "$ROLES/badsectorlabs.ludus_elastic_container"
      [[ "${GALAXY:-}" == down ]] || touch "$ROLES/badsectorlabs.ludus_elastic_container"; fi ;;
esac
FAKE
chmod +x "$WORK/bin/ludus"
{ echo 'set -euo pipefail; ok() { echo "ok: $*"; }; warn() { echo "warn: $*"; }; lud() { ludus "$@"; }; SOURCE_ID=homelab'
  sed -n '/^GALAXY_ROLES=(/,/^)/p; /^# --- add-on roles/,/^# --- end add-on roles/p' "$ROOT/setup.sh"
  echo 'eval "$RUN"; echo "missing: ${MISSING_ROLES[*]:-none}"'; } > "$WORK/part.sh"
run() { ROLES="$WORK/roles" PATH="$WORK/bin:$PATH" bash "$WORK/part.sh" 2>&1; }   # needs RUN, plus any outage
fresh() { rm -f "$WORK/roles/"* "$WORK/calls"; }
count() { ls "$WORK/roles" | wc -l | tr -d ' '; }
all=$(sed -n '/^GALAXY_ROLES=(/,/^)/p' "$ROOT/setup.sh" | grep -c '|')

fresh; RUN=ensure_roles run > "$WORK/out"
check "normal install gets every role" "$(count)" "$all"
rm "$WORK/calls"; RUN=ensure_roles run > /dev/null
check "nothing is downloaded when all are there" "$(grep -c 'role add' "$WORK/calls")" 0
RUN=refresh_catalogue\;ensure_roles GALAXY=down run > "$WORK/out"
check "update during an outage keeps working roles" "$(count)" "$all"
check "...without having to fetch anything" "$(grep -c 'role add' "$WORK/calls")" 0
RUN=refresh_catalogue\;ensure_roles GALAXY=down OLD=1 run > "$WORK/out"
check "older Ludus: a role lost in the outage comes back from GitHub" "$(ls "$WORK/roles" | grep -c elastic_container)/$(tail -1 "$WORK/out")" "1/missing: none"
fresh; RUN=ensure_roles GALAXY=down run > "$WORK/out"
check "new install during an outage uses GitHub, under the Galaxy names" "$(count)/$(ls "$WORK/roles" | head -1)" "$all/aleemladha.ludus_wazuh_agent"
fresh; RUN=ensure_roles GALAXY=down GITHUB=down run > "$WORK/out"
check "both down: finishes and names what's missing" "$(tail -1 "$WORK/out" | wc -w | tr -d ' ')" "$((all + 1))"
RUN=ensure_roles LIST=broken run > "$WORK/out"
check "role list unavailable isn't mistaken for success" "$(tail -1 "$WORK/out")" "missing: role list unavailable"
check "every fallback is pinned to a full commit" "$(sed -n '/^GALAXY_ROLES=(/,/^)/p' "$ROOT/setup.sh" | grep -cE '\|[0-9a-f]{40}"')" "$all"

if [[ $EUID -eq 0 ]] && command -v git >/dev/null; then
  g() { git -c user.name=t -c user.email=t@t -c init.defaultBranch=main "$@"; }
  g init -q "$WORK/origin"; printf '#!/usr/bin/env bash\necho SETUP-RAN\n' > "$WORK/origin/setup.sh"; chmod +x "$WORK/origin/setup.sh"
  g -C "$WORK/origin" add -A; g -C "$WORK/origin" commit -qm one; g clone -q "$WORK/origin" "$WORK/clone"
  sed "s|__LAB_SRC_DIR__|$WORK/clone|" "$ROOT/lab-update" > "$WORK/lab-update"
  up() { LAB_SETUP_INCOMPLETE="$WORK/incomplete" bash "$WORK/lab-update" 2>&1 | grep -c SETUP-RAN; }
  check "up to date and complete: nothing to do" "$(up)" 0
  echo "some.role" > "$WORK/incomplete"
  check "up to date but unfinished: tries again" "$(up)" 1
  rm "$WORK/incomplete"; g -C "$WORK/origin" commit -q --allow-empty -m two
  check "new version: runs setup" "$(up)" 1
fi
[[ $fails -eq 0 ]] && echo PASS || { echo "$fails failed"; exit 1; }
