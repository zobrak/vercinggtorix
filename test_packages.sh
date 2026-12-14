#!/usr/bin/env bash
# Removal of the former system packages: only what the list names, never a
# package another one depends on, nothing when the simulation names more.
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/bin"
cat > "$tmp/bin/dpkg-query" <<'SH'
#!/bin/sh
# dpkg-query -W -f=... PACKAGE
for last; do :; done
grep -qx "$last" "$FAKE/installed" && printf installed
SH
cat > "$tmp/bin/apt-get" <<'SH'
#!/bin/sh
if [ "$1" = -s ]; then
    shift 2
    for p; do
        echo "Remv $p [1.0]"
        # python3-textual is needed by another installed package.
        [ "$p" = python3-textual ] && echo "Remv autre-logiciel [2.0]"
        [ -n "${FAKE_EXTRA:-}" ] && echo "Remv $FAKE_EXTRA [3.0]"
    done
    exit 0
fi
shift
printf '%s\n' "$@" > "$FAKE/removed"
SH
chmod +x "$tmp/bin/dpkg-query" "$tmp/bin/apt-get"
export FAKE="$tmp" PATH="$tmp/bin:$PATH"
source <(sed -n '/^apt_cleanup() {/,/^}/p' vercinggtorix.sh)
OUTPUT_MODE=table; step(){ printf 'step %s\n' "$*"; }; plan(){ printf 'plan %s\n' "$*"; }; result(){ printf 'result %s\n' "$*"; }; ev_err(){ printf '%s\n' "$*" >&2; }
info() { printf '%s\n' "$*"; }
warn() { printf 'ATTENTION : %s\n' "$*"; }
confirm() { [[ $ANSWER == o ]]; }
APT_PY_PACKAGES="python3-textual python3-nh3 python3-html2text python3-qrcode python3-websocket python3-statsmodels"
APT_STATE="$tmp/state"
READY=yes
venv_ready() { [[ $READY == yes ]]; }
printf 'python3-textual\npython3-nh3\npython3-statsmodels\nvim\n' > "$tmp/installed"

# Without the environment nothing is proposed.
READY=no ANSWER=o; apt_cleanup >/dev/null; [[ ! -e $tmp/removed && ! -e $APT_STATE ]]
READY=yes
# The simulation names something else: nothing is removed.
FAKE_EXTRA=libc6 ANSWER=o apt_cleanup >/dev/null; [[ ! -e $tmp/removed ]]
unset FAKE_EXTRA
# Refused: nothing removed, the answer is kept and not asked again.
ANSWER=n apt_cleanup >/dev/null; [[ ! -e $tmp/removed && $(cat "$APT_STATE") == conserves ]]
ANSWER=o apt_cleanup >/dev/null; [[ ! -e $tmp/removed ]]
# Asked again on demand; accepted: only the installed packages of the list
# that nothing else needs.
out="$(ANSWER=o apt_cleanup force)"
[[ $(tr '\n' ' ' < "$tmp/removed") == "python3-nh3 python3-statsmodels " ]] || { echo "removed: $(cat "$tmp/removed")" >&2; exit 1; }
grep -q "Laissés en place" <<<"$out" && grep -q "python3-textual" <<<"$out"
[[ $(cat "$APT_STATE") == retires ]]
# Nothing of the list installed.
rm -f "$APT_STATE" "$tmp/removed"; printf 'vim\n' > "$tmp/installed"
ANSWER=o apt_cleanup >/dev/null; [[ ! -e $tmp/removed && $(cat "$APT_STATE") == aucun ]]
echo "OK: paquets système : liste seule, dépendances d'autrui gardées, simulation d'abord, réponse mémorisée"
