#!/bin/bash
# The free calendar expression of `schedule`: valid ones are kept, invalid or dangerous ones refused (needs systemd-analyze).
set -u
here="$(cd "$(dirname "$0")" && pwd)"
command -v systemd-analyze >/dev/null || { echo "systemd-analyze absent : test ignoré"; exit 0; }
info(){ :; }
confirm(){ return 0; }
ask(){ local answer; read -r -p "$2 [$3] : " answer; printf -v "$1" '%s' "${answer:-$3}"; }
eval "$(sed -n '/^ask_calendar() {/,/^}/p' "$here/vercinggtorix.sh")"
for ok in "*-*-* 03:30:00" "Mon,Thu 02:00" "*-*-01 04:00" "*-*-* 00/6:00"; do
    ask_calendar "" <<<"$ok" >/dev/null || { echo "refusée à tort : $ok"; exit 1; }
    [[ $CALENDAR_CHOSEN == "$ok" ]] || { echo "expression changée : $ok"; exit 1; }
done
for bad in "bogus expr" 'x;rm -rf /' $'a\nb' "$(printf 'a%.0s' {1..101})" ""; do
    if ask_calendar "" <<<"$bad" >/dev/null 2>&1; then echo "acceptée à tort : $bad"; exit 1; fi
done
echo "ok"
