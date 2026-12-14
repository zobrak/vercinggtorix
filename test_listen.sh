#!/usr/bin/env bash
# Listening address: free choice, validation, URL used by the script.
set -euo pipefail
cd "$(dirname "$0")"
for f in conf_get listen_host host_port api_url ask_host ask_port ask; do
    source <(sed -n "/^$f() {/,/^}/p" vercinggtorix.sh)
done
DEFAULT_HOST=127.0.0.1; DEFAULT_PORT=9999
messages=()
OUTPUT_MODE=table; step(){ printf 'step %s\n' "$*"; }; plan(){ printf 'plan %s\n' "$*"; }; result(){ printf 'result %s\n' "$*"; }; ev_err(){ messages+=("$*"); }
info() { messages+=("$*"); }
die() { echo "die: $*" >&2; exit 1; }
CONF="$(mktemp)"; trap 'rm -f "$CONF"' EXIT
conf() { printf 'server:\n%s  port: 9999\n  api_key: k\ndatabase:\n  host: other\n' "$1" > "$CONF"; }

conf ''
[[ $(listen_host) == 127.0.0.1 && $(api_url) == http://127.0.0.1:9999 ]]
conf $'  host: 192.0.2.42\n'
[[ $(listen_host) == 192.0.2.42 && $(api_url) == http://192.0.2.42:9999 ]]
conf $'  host: 0.0.0.0\n'
[[ $(api_url) == http://127.0.0.1:9999 ]]
conf $'  host: ::\n'
[[ $(api_url) == "http://[::1]:9999" ]]
conf $'  host: fd00::5\n'
[[ $(api_url) == "http://[fd00::5]:9999" ]]

# Enter keeps the default, without any message.
messages=(); ask_host "" <<< "" >/dev/null
[[ $HOST == 127.0.0.1 && ${#messages[@]} -eq 0 ]]
# A network address is accepted at once: one line of information, no question.
messages=(); ask_host "" <<< "192.0.2.42" >/dev/null
[[ $HOST == 192.0.2.42 && ${#messages[@]} -eq 1 && ${messages[0]} == ERR.ALERTE* ]]
messages=(); ask_host "" <<< "0.0.0.0" >/dev/null
[[ $HOST == 0.0.0.0 && ${#messages[@]} -eq 1 ]]
messages=(); ask_host "" <<< "::1" >/dev/null
[[ $HOST == ::1 && ${#messages[@]} -eq 0 ]]
# Only what is not an IP address is asked again.
messages=(); ask_host "" <<< $'serveur\n999.1.1.1\n192.168.1.5' >/dev/null
[[ $HOST == 192.168.1.5 && ${#messages[@]} -eq 3 && ${messages[0]} == ERR.USAGE* ]]
messages=(); ask_port "" <<< $'80\n8080' >/dev/null
[[ $PORT == 8080 && ${#messages[@]} -eq 1 ]]
echo 'OK: adresse d’écoute libre, validée, une ligne d’information hors boucle locale'
