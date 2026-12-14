#!/usr/bin/env bash
# Proposals of the discovery: filtering of the pending list, acceptance, refusal (kept, never proposed again), drop of the line.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
extract() { local a b; a=$(grep -n "^$1() {" "$here/vercinggtorix.sh" | cut -d: -f1); b=$(awk -v a="$a" 'NR>a && /^}$/{print NR; exit}' "$here/vercinggtorix.sh"); sed -n "${a},${b}p" "$here/vercinggtorix.sh"; }
for f in relays_proposal_drop relays_pending_tsv relay_decide cmd_relays_do; do extract "$f"; done > "$tmp/f.sh"
PROPOSALS_FILE="$tmp/proposals.json"; REFUSED_FILE="$tmp/refused.tsv"; SVC_USER="$(id -gn)"
OUTPUT_MODE=table; step(){ printf 'step %s\n' "$*"; }; plan(){ printf 'plan %s\n' "$*"; }; result(){ printf 'result %s\n' "$*"; }; ev_err(){ printf '%s\n' "$*" >&2; }
info() { echo "$*"; }; warn() { echo "WARN $*" >&2; }; die() { echo "DIE $*" >&2; exit 1; }
need_root() { :; }; need_installed() { :; }
discovery_state_file() { [[ -e $1 ]] || : > "$1"; }
valid_relay() { [[ $1 =~ ^wss?://[a-z0-9.-]+$ ]]; }
conf_relays() { echo "wss://known.example"; }
relay_counts() { echo '{"wss://a.example":{"annonces":12}}'; }
relays_ui_run() { printf 'diffusion\twss://already.example\n'; }
LOG="$tmp/log"; : > "$LOG"
relays_ui_add() { echo "ui-add $1 $2" >> "$LOG"; }
relays_known_sync() { echo sync >> "$LOG"; }
relay_list_change() { echo "list-change $*" >> "$LOG"; }
relay_candidate_id() { echo 7; }
api() { echo "api $*" >> "$LOG"; }
restart_service() { echo restart >> "$LOG"; }
# shellcheck disable=SC1091
. "$tmp/f.sh"
now=$(date +%s)
cat > "$PROPOSALS_FILE" <<JSON
[{"group":"diffusion","url":"wss://a.example","why":"volume suffisant","since":$now},
 {"group":"diffusion","url":"wss://already.example","why":"déjà dans la liste","since":$now},
 {"group":"catalogue","url":"wss://known.example","why":"déjà au catalogue","since":$now},
 {"group":"catalogue","url":"wss://b.example","why":"autre","since":$now}]
JSON
out="$(relays_pending_tsv)"
[[ $(printf '%s\n' "$out" | wc -l) == 2 ]]
printf '%s\n' "$out" | grep -q $'^diffusion\twss://a.example\tvolume suffisant\t.*\t12$'
printf '%s\n' "$out" | grep -q $'^catalogue\twss://b.example\t'
! printf '%s\n' "$out" | grep -q already
relay_decide accept diffusion wss://a.example > /dev/null
grep -q 'ui-add diffusion wss://a.example' "$LOG"; grep -q '^sync$' "$LOG"
! grep -q 'a.example' "$PROPOSALS_FILE"
relay_decide accept catalogue wss://b.example > /dev/null
grep -q 'list-change add catalogue wss://b.example' "$LOG"
cat > "$PROPOSALS_FILE" <<JSON
[{"group":"catalogue","url":"wss://c.example","why":"x","since":$now}]
JSON
relay_decide refuse catalogue wss://c.example > /dev/null
grep -q $'^catalogue\twss://c.example$' "$REFUSED_FILE"; grep -q 'api DELETE /api/relays/7' "$LOG"; grep -q '^restart$' "$LOG"
! grep -q 'c.example' "$PROPOSALS_FILE"
! relay_decide accept inconnue wss://d.example 2>/dev/null
! relay_decide accept diffusion 'http://x' 2>/dev/null
cmd_relays_do list-add prives wss://e.example; grep -q 'list-change add prives wss://e.example' "$LOG"
cmd_relays_do forget-refused > /dev/null; [[ ! -s $REFUSED_FILE ]]
echo "OK: décisions sur les propositions de relais"
