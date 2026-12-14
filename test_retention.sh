#!/usr/bin/env bash
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
DB="$tmp/test.db"
db_python() { VCGGTX_EVENTS="$PWD/vercinggtorix_core" VCGGTX_MODE=table python3 - "$@"; }
python3 - "$DB" <<'PY'
import sqlite3,sys
with sqlite3.connect(sys.argv[1]) as db:
 db.executescript("""CREATE TABLE torrents(id PRIMARY KEY); CREATE TABLE vcggtx_publications(id PRIMARY KEY,last_at); CREATE TABLE torrent_uploads(torrent_id,nostr_event_id); CREATE TABLE vcggtx_announcements(event_id); CREATE TABLE vcggtx_retention(id,seconds);
 INSERT INTO torrents VALUES(1),(2),(3); INSERT INTO vcggtx_publications VALUES(1,1),(2,unixepoch()); INSERT INTO torrent_uploads VALUES(1,'old'),(2,'new'); INSERT INTO vcggtx_announcements VALUES('old'),('new'); INSERT INTO vcggtx_retention VALUES(1,0);""")
PY
source <(sed -n '/^retention_purge() {/,/^}/p' vercinggtorix.sh)
retention_purge
python3 - "$DB" <<'PY'
import sqlite3,sys
with sqlite3.connect(sys.argv[1]) as db:
 assert db.execute('select count(*) from torrents').fetchone()[0]==3
 db.execute('update vcggtx_retention set seconds=86400')
PY
retention_purge
python3 - "$DB" <<'PY'
import sqlite3,sys
with sqlite3.connect(sys.argv[1]) as db:
 assert db.execute('select id from torrents order by id').fetchall()==[(2,),(3,)]
 assert db.execute('select event_id from vcggtx_announcements').fetchall()==[('new',)]
PY
echo 'OK: rétention illimitée et purge des annonces expirées'
