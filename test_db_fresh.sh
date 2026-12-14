#!/usr/bin/env bash
# 0.33.7: test migration on new files. A catalogue
# of 0.33.6 is recognised; the new catalogue keeps only settings, identities and preferences; the new security
# database is the one of a first installation; the old file is not changed; an existing target is refused.
set -euo pipefail
cd "$(dirname "$0")"
tmp="$(mktemp -d)"
trap 'rm -rf -- "${tmp:?}"' EXIT
NAME=vercinggtorix; DATA_DIR="$tmp"; DB="$tmp/old.db"; SEC_DB="$tmp/old-security.sqlite3"
step() { :; }
db_python() { VCGGTX_EVENTS="$PWD/vercinggtorix_core" VCGGTX_MODE=kv python3 -I - "$@"; }
# shellcheck disable=SC1090
source <(sed -n '/^db_has_security_tables() {/,/^}/p;/^db_fresh_files() {/,/^}/p;/^db_fresh_check() {/,/^}/p' vercinggtorix.sh)
python3 -I - "$DB" <<'PY'
import sqlite3, sys
db = sqlite3.connect(sys.argv[1])
db.executescript("""
CREATE TABLE torrents(id INTEGER PRIMARY KEY, info_hash TEXT UNIQUE, name TEXT);
CREATE TABLE vcggtx_announcements(event_id TEXT PRIMARY KEY, pubkey TEXT, created_at INTEGER, category INTEGER);
CREATE TABLE vcggtx_facet_state(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE vcggtx_banned_authors(pubkey TEXT PRIMARY KEY);
CREATE TABLE vcggtx_security_titles(id INTEGER PRIMARY KEY, name TEXT, title TEXT, reason TEXT);
CREATE TABLE vcggtx_bayes(token TEXT, class TEXT, count INTEGER);
CREATE TABLE relays(id INTEGER PRIMARY KEY, url TEXT);
CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE identities(id INTEGER PRIMARY KEY, npub TEXT);
CREATE INDEX identity_npub ON identities(npub);
CREATE TABLE vcggtx_alphabets(name TEXT PRIMARY KEY) WITHOUT ROWID;
CREATE TABLE vcggtx_retention(id INTEGER PRIMARY KEY, seconds INTEGER);
INSERT INTO torrents VALUES(1,'h','n');
INSERT INTO vcggtx_announcements VALUES('e','p',1,2000);
INSERT INTO vcggtx_facet_state VALUES('fresh_03304','1'),('filter_03303','1'),('ready','1');
INSERT INTO vcggtx_banned_authors VALUES('b1');
INSERT INTO vcggtx_security_titles VALUES(1,'n','','Écritures mélangées dans un mot');
INSERT INTO vcggtx_bayes VALUES('','abus',3);
INSERT INTO relays VALUES(1,'wss://decouvert');
INSERT INTO settings VALUES('k','v');
INSERT INTO identities VALUES(1,'npub1x');
INSERT INTO vcggtx_alphabets VALUES('Latin'),('Grec');
INSERT INTO vcggtx_retention VALUES(1,86400);
""")
db.commit()
PY
chmod 0640 "$DB"
sum="$(sha256sum "$DB")"
db_has_security_tables
new="$tmp/test-1"; mkdir "$new"
out="$(db_fresh_files "$new" Latin)"
grep -q "OP.ETAPE operation=db-fresh etape=repris" <<<"$out"
[[ $sum == "$(sha256sum "$DB")" ]]   # the old file is only read
[[ $(stat -c %a "$new/vercinggtorix.db") == 640 && $(stat -c %a "$new/security.sqlite3") == 640 ]]
python3 -I - "$new/vercinggtorix.db" <<'PY'
import sqlite3, sys
db = sqlite3.connect(sys.argv[1])
names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
assert names == {"settings", "identities", "vcggtx_alphabets", "vcggtx_retention", "vcggtx_facet_state"}, names
assert db.execute("SELECT 1 FROM sqlite_master WHERE name='identity_npub'").fetchone()
assert db.execute("SELECT value FROM settings WHERE key='k'").fetchone() == ("v",)
assert sorted(r[0] for r in db.execute("SELECT name FROM vcggtx_alphabets")) == ["Grec", "Latin"]
assert sorted(r[0] for r in db.execute("SELECT key FROM vcggtx_facet_state")) == ["alphabets_0295", "fresh_03304"]
PY
# The new catalogue holds no security table: the service accepts it.
DB="$new/vercinggtorix.db"; ! db_has_security_tables
SEC_DB="$new/security.sqlite3"
grep -q "etape=modele etat=OK" <<<"$(db_fresh_check)"
# A sanction in the new security database: not the state of a first installation.
python3 -I -c "import sqlite3,sys; d=sqlite3.connect(sys.argv[1]); d.execute(\"INSERT INTO vcggtx_banned_authors VALUES('b')\"); d.commit()" "$SEC_DB"
if db_fresh_check >/dev/null 2>&1; then echo "a sanction passed the check" >&2; exit 1; fi
# An existing target is never overwritten.
DB="$tmp/old.db"
before="$(sha256sum "$new/vercinggtorix.db")"
if db_fresh_files "$new" Latin >/dev/null 2>&1; then echo "existing files overwritten" >&2; exit 1; fi
[[ $before == "$(sha256sum "$new/vercinggtorix.db")" ]]
echo "OK: migration de test sur bases vierges (repris, non repris, modèle initial, anciennes bases intactes)"
