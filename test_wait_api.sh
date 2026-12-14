#!/usr/bin/env bash
set -euo pipefail
source <(sed -n '/^wait_api() {/,/^}/p' vercinggtorix.sh)
calls=0
ready=12
messages=()
api() { calls=$((calls+1)); (( calls >= ready )); }
sleep() { :; }
step() { messages+=("${4:-}"); }
wait_api
[[ $calls == 12 && ${messages[0]} == "attente API 10/900" ]]
calls=0
ready=901
messages=()
if wait_api; then exit 1; fi
[[ $calls == 900 && ${#messages[@]} == 90 && ${messages[89]} == "attente API 900/900" ]]
echo 'OK: démarrage retardé et expiration'
