#!/usr/bin/env bash
# Exploratory matrix of the script's usage errors: a bad command, sub-command, argument or
# --sortie value gives one ERR.USAGE event on the error stream, nothing on the standard
# output, status 2, whatever the rendering; --help of any level shows the usage, status 0.
set -euo pipefail
cd "$(dirname "$0")"
check() {
    local mode="$1"; shift
    local out err rc=0
    out="$(bash vercinggtorix.sh --sortie "$mode" "$@" 2>/tmp/cli_err.$$ </dev/null)" || rc=$?
    err="$(cat /tmp/cli_err.$$)"; rm -f /tmp/cli_err.$$
    [[ $rc == 2 && -z $out ]] || { echo "[$mode $*] status $rc, output [$out]" >&2; exit 1; }
    case "$mode" in
        json) [[ $err == '{"code": "ERR.USAGE"'* ]] ;;
        *) [[ $err == ERR.USAGE\ * ]] ;;
    esac || { echo "[$mode $*] error stream: $err" >&2; exit 1; }
    [[ $(wc -l <<< "$err") == 1 ]] || { echo "[$mode $*] more than one line" >&2; exit 1; }
}
for mode in table kv json; do
    for words in "frobnicate" "db frob" "security frob" "config frob" "relays frob" "health frob" \
                 "build x" "install x" "uninstall x" "status x" "schedule x" "db backup x" "db fences x" \
                 "security selftest x" "health schedule x" "config packages x"; do
        # shellcheck disable=SC2086
        check "$mode" $words
    done
done
for bad in "--sortie" "--sortie xml status"; do
    # shellcheck disable=SC2086
    out="$(bash vercinggtorix.sh $bad 2>&1 </dev/null)" && rc=0 || rc=$?
    [[ $rc == 2 && $out == ERR.USAGE\ commande=--sortie* ]] || { echo "[$bad] $rc $out" >&2; exit 1; }
done
for words in "--help" "-h" "db --help" "db backup --help" "security selftest --help" "relays check --help" "health schedule --help" "rejects --help"; do
    # shellcheck disable=SC2086
    out="$(bash vercinggtorix.sh $words 2>/dev/null </dev/null)" || { echo "[$words] status" >&2; exit 1; }
    [[ $out == Usage\ * ]] || { echo "[$words] no usage: $out" >&2; exit 1; }
done
echo "Erreurs d'usage : OK"
