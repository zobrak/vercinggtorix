#!/usr/bin/env bash
# 0.33.5: the commands of the script are grouped (db, security, relays, health, config); the names used before the
# regrouping are still accepted, without being listed in the help; the names of the timers and of the interface keep theirs.
set -euo pipefail
cd "$(dirname "$0")"
info() { :; }
VERSION=x; TUI_NAME=t; TUI=true
for f in build install uninstall config packages relays relays_do backup maintain fences audit selftest security_status security_maintain health health_schedule schedule status auto health_auto; do
    eval "cmd_$f() { echo \"$f \$*\"; }"
done
cmd_rejects() { echo "rejects $*"; }
discover_check() { echo "check $*"; }
# shellcheck disable=SC1090
source <(sed -n '/^help_row() {/,/^main() {/p' vercinggtorix.sh | sed '$d')
check() { local got; got="$(run_command $1 2>&1)"; [[ $got == "$2" ]] || { echo "« $1 » : [$got] au lieu de [$2]" >&2; exit 1; }; }
check "db backup" "backup "
check "backup" "backup "
check "db maintain" "maintain "
check "db fences" "fences "
check "db audit" "audit "
check "db rejects --csv" "rejects --csv"
check "rejects --csv" "rejects --csv"
check "relays" "relays "
check "relays check 8" "check 8"
check "discover-check 8" "check 8"
check "security status" "security_status "
check "security-status" "security_status "
check "security maintain" "security_maintain "
check "security-maintain" "security_maintain "
check "security selftest" "selftest "
check "selftest" "selftest "
check "health" "health "
check "health --quiet" "health --quiet"
check "health schedule" "health_schedule "
check "health-schedule" "health_schedule "
check "config" "config "
check "configure" "config "
check "config packages" "packages "
check "packages" "packages "
check "relays-do accept wss://x" "relays_do accept wss://x"
check "auto" "auto "
check "health-auto" "health_auto "
check "schedule" "schedule "
check "status" "status "
check "build" "build "
check "uninstall" "uninstall "
# The help is short, grouped, and does not list the old names.
help="$(usage)"
[[ $(wc -l <<< "$help") -le 34 ]] || { echo "help too long" >&2; exit 1; }
for old in configure discover-check security-status security-maintain health-schedule health-auto relays-do; do
    ! grep -q -- "$old" <<< "$help" || { echo "old name in the help: $old" >&2; exit 1; }
done
# The help follows the GNU usage form: the usage line first, the global option and the return codes documented.
grep -q '^Usage : vercinggtorix.sh \[--sortie MODE\] COMMANDE' <<< "$help" || { echo "usage line" >&2; exit 1; }
full="$(full_help)"
grep -q 'Code de retour : 0 succès, 1 échec, 2 usage, 3 prérequis manquant' <<< "$full" || { echo "return codes" >&2; exit 1; }
grep -q -- '--sortie MODE' <<< "$full" || { echo "option --sortie" >&2; exit 1; }
for c in build install uninstall config relays db security health schedule status; do
    [[ $(run_command "$c" --help | head -1) == "Usage : vercinggtorix.sh $c"* ]] || { echo "usage line of $c" >&2; exit 1; }
done
# A group without sub-command, or --help, shows its detail.
grep -q "  backup  " <<< "$(run_command db)" || { echo "db help" >&2; exit 1; }
grep -q "selftest" <<< "$(run_command security --help)" || { echo "security help" >&2; exit 1; }
# An unknown command is refused.
if (run_command nothing >/dev/null 2>&1); then echo "unknown command accepted" >&2; exit 1; fi
echo "Commandes groupées : OK"
