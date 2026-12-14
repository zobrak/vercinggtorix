#!/usr/bin/env bash
# 0.33.4: a product that starts from nothing starts from the default relays: relays and discovery base emptied once,
# journals relay-* removed, configuration written with the defaults, a mark left in the database.
set -euo pipefail
cd "$(dirname "$0")"
tmp="$(mktemp -d)"
trap 'rm -rf -- "${tmp:?}"' EXIT
NAME=vercinggtorix; DATA_DIR="$tmp"; DB="$tmp/test.db"
DEFAULT_RELAYS="wss://a.example wss://b.example"
info() { :; }
die() { printf 'die: %s\n' "$*" >&2; exit 1; }
db_python() { python3 -I - "$@"; }
conf_get() { case "$1" in port) echo 9999 ;; api_key) echo KEY ;; esac; }
write_config() { WRITTEN_RELAYS="$RELAYS"; WRITTEN_KEY="$1"; }
mark_known_relays() { MARKED=yes; }
# shellcheck disable=SC1090
source <(sed -n '/^relays_fresh_needed() {/,/^}/p;/^relays_fresh_reset() {/,/^}/p' vercinggtorix.sh)
if relays_fresh_needed; then echo "no database: nothing to do" >&2; exit 1; fi
python3 -I - "$DB" <<'PY'
import sqlite3, sys
db = sqlite3.connect(sys.argv[1])
db.executescript("""
CREATE TABLE relays(id INTEGER PRIMARY KEY, url TEXT);
INSERT INTO relays VALUES(1,'wss://found.example');
CREATE TABLE vcggtx_disc_relays(url TEXT); CREATE TABLE vcggtx_disc_monitors(pubkey TEXT); CREATE TABLE vcggtx_disc_runs(k TEXT);
CREATE TABLE vcggtx_facet_state(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE vcggtx_banned_authors(pubkey TEXT);
INSERT INTO vcggtx_banned_authors VALUES('b');
""")
db.commit()
PY
touch "$tmp/relay-observations.jsonl" "$tmp/other.txt"
relays_fresh_needed || { echo "must be needed before the reset" >&2; exit 1; }
relays_fresh_reset
if relays_fresh_needed; then echo "must be done once" >&2; exit 1; fi
[[ -e $tmp/relay-observations.jsonl ]] && { echo "journal kept" >&2; exit 1; }
[[ -e $tmp/other.txt ]] || { echo "other file removed" >&2; exit 1; }
[[ $WRITTEN_RELAYS == "$DEFAULT_RELAYS" && $WRITTEN_KEY == KEY && ${MARKED:-} == yes ]] || { echo "configuration: $WRITTEN_RELAYS" >&2; exit 1; }
python3 -I - "$DB" <<'PY'
import sqlite3, sys
db = sqlite3.connect(sys.argv[1])
tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
assert not any(t.startswith("vcggtx_disc_") for t in tables), tables
assert db.execute("SELECT count(*) FROM relays").fetchone()[0] == 0
assert db.execute("SELECT count(*) FROM vcggtx_banned_authors").fetchone()[0] == 1, "moderation must stay"
PY
echo "Relais aux défauts (0.33.4) : OK"
