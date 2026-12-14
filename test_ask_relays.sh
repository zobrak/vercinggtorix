#!/usr/bin/env bash
# 0.33.4: the relays asked at installation: Enter keeps the list proposed, an entry replaces it, space or comma separates.
set -euo pipefail
cd "$(dirname "$0")"
DEFAULT_RELAYS="wss://a.example wss://b.example"
info() { :; }
valid_relay() { [[ $1 =~ ^wss?://[a-z0-9.-]+$ ]]; }
ask() { printf -v "$1" '%s' "${ANSWER:-$3}"; }
# shellcheck disable=SC1090
source <(sed -n '/^ask_relays() {/,/^}/p' vercinggtorix.sh)
ANSWER="" ask_relays ""
[[ $RELAYS == "$DEFAULT_RELAYS" ]] || { echo "Enter: $RELAYS" >&2; exit 1; }
ANSWER="wss://x.example, wss://y.example,wss://z.example" ask_relays ""
[[ $RELAYS == "wss://x.example wss://y.example wss://z.example" ]] || { echo "commas: $RELAYS" >&2; exit 1; }
ANSWER="wss://only.example" ask_relays "wss://old.example"
[[ $RELAYS == "wss://only.example" ]] || { echo "replace: $RELAYS" >&2; exit 1; }
echo "Saisie des relais : OK"
