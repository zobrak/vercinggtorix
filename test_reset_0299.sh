#!/usr/bin/env bash
# 0.29.9, key renewed in 0.31.0: a catalogue filled before the filtering rules is detected, and the
# alphabets recorded by the service are carried to the new database. Since 0.33.7 the new database is the
# one of the test migration (db_fresh_files): no sanction is taken.
set -euo pipefail
cd "$(dirname "$0")"
tmp="$(mktemp -d)"
trap 'rm -rf -- "${tmp:?}"' EXIT
NAME=vercinggtorix; DATA_DIR="$tmp"; DB="$tmp/test.db"
info() { :; }
step() { :; }
die() { printf 'die: %s\n' "$*" >&2; exit 1; }
db_python() { VCGGTX_EVENTS="$PWD/vercinggtorix_core" VCGGTX_MODE=table python3 -I - "$@"; }
# shellcheck disable=SC1090
source <(sed -n '/^db_before_filter() {/,/^}/p;/^service_alphabets() {/,/^}/p;/^db_fresh_files() {/,/^}/p' vercinggtorix.sh)

# No database: nothing to reset.
if db_before_filter; then echo "a missing database must not ask for a reset" >&2; exit 1; fi

python3 -I - "$DB" <<'PY'
import sqlite3, sys
db = sqlite3.connect(sys.argv[1])
db.executescript("""
CREATE TABLE torrents(id INTEGER PRIMARY KEY, info_hash TEXT UNIQUE, name TEXT);
CREATE TABLE vcggtx_facet_state(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE vcggtx_alphabets(name TEXT PRIMARY KEY NOT NULL) WITHOUT ROWID;
CREATE TABLE vcggtx_banned_authors(pubkey TEXT PRIMARY KEY);
CREATE TABLE relays(id INTEGER PRIMARY KEY, url TEXT);
CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE vcggtx_reject_policy(id INTEGER PRIMARY KEY, relay_daily INTEGER, unverified_days INTEGER, quarantine_days INTEGER);
INSERT INTO vcggtx_facet_state VALUES('alphabets_0295','1');
INSERT INTO vcggtx_alphabets VALUES('Latin'),('Cyrillique');
INSERT INTO vcggtx_banned_authors VALUES('b1');
INSERT INTO relays VALUES(1,'wss://one');
INSERT INTO settings VALUES('k','v');
INSERT INTO vcggtx_reject_policy VALUES(1,250,12,0);
INSERT INTO torrents VALUES(1,'h','n');
""")
db.commit()
PY

db_before_filter || { echo "a catalogue older than 0.31.0 must be reset" >&2; exit 1; }
alphabets="$(service_alphabets)"
[[ $alphabets == "Cyrillique,Latin" ]] || { echo "alphabets: $alphabets" >&2; exit 1; }
mkdir "$tmp/new"
db_fresh_files "$tmp/new" "$alphabets" > /dev/null
DB="$tmp/new/vercinggtorix.db"

python3 -I - "$DB" <<'PY'
import sqlite3, sys
db = sqlite3.connect(sys.argv[1])
tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
assert "torrents" not in tables, "the catalogue was kept"
assert "vcggtx_banned_authors" not in tables, "no sanction is taken by the test migration"
assert "relays" not in tables, "the relays go back to the defaults (0.33.4)"
assert db.execute("SELECT relay_daily,unverified_days FROM vcggtx_reject_policy").fetchone() == (250, 12), "settings must be kept"
assert sorted(r[0] for r in db.execute("SELECT name FROM vcggtx_alphabets")) == ["Cyrillique", "Latin"]
# The service marks the new chain itself at its next start.
db.execute("INSERT INTO vcggtx_facet_state VALUES('filter_03303','1')")
db.commit()
PY

if db_before_filter; then echo "a catalogue filled by 0.31.0 must be kept" >&2; exit 1; fi
echo "Remise à zéro 0.31.0 : détection, réglages et alphabets conservés OK"
