#!/usr/bin/env bash
# Refusal lines (0.29.10): counters only, removed after the chosen number of
# days without a new refusal (default 30, 0 = kept); the size counters of
# `status` read the same table.
set -euo pipefail
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf -- "${tmp:?}"' EXIT
DB="$tmp/test.db"
# Since 0.33.7 the refusals are in the security database; the policy stays in the catalogue.
SEC_DB="$tmp/security.sqlite3"
OUTPUT_MODE=table
db_python() { VCGGTX_EVENTS="$PWD/vercinggtorix_core" VCGGTX_MODE="$OUTPUT_MODE" python3 - "$@"; }
python3 - "$SEC_DB" <<'PY'
import sqlite3,sys
with sqlite3.connect(sys.argv[1]) as db:
 db.executescript("""CREATE TABLE vcggtx_refusals(scope TEXT NOT NULL,key TEXT NOT NULL,reason TEXT NOT NULL,count INTEGER NOT NULL,first_seen INTEGER NOT NULL,last_seen INTEGER NOT NULL,sample TEXT NOT NULL DEFAULT '',PRIMARY KEY(scope,key,reason)) WITHOUT ROWID;
 INSERT INTO vcggtx_refusals VALUES('relay','wss://old.example','Signature invalide',3,0,unixepoch()-40*86400,''),
  ('relay','wss://new.example','Signature invalide',2,0,unixepoch(),''),
  ('relay','wss://new.example','Message de plus de 1 Mio (abandonné sans être chargé)',4,0,unixepoch(),''),
  ('relay','wss://big.example','Message de plus de 1 Mio (abandonné sans être chargé)',7,0,unixepoch(),''),
  ('author','aa','Séquence de contrôle terminal',1,0,unixepoch()-400*86400,'Film\\x1b[2J');""")
PY
python3 -c "import sqlite3,sys; sqlite3.connect(sys.argv[1]).execute('CREATE TABLE IF NOT EXISTS settings(key,value)')" "$DB"
source <(sed -n '/^rejects_purge() {/,/^}/p;/^sizes_report() {/,/^}/p' vercinggtorix.sh)
report="$(sizes_report)"
grep -Eq "^MESSAGES.TROPGROS +wss://new.example +4$" <<<"$report" || { echo "dropped counter: $report" >&2; exit 1; }
grep -Eq "^MESSAGES.TROPGROS +wss://big.example +7$" <<<"$report" || { echo "per relay: $report" >&2; exit 1; }
python3 - "$DB" <<'PY'
import sqlite3,sys
sqlite3.connect(sys.argv[1]).close()
PY
rejects_purge >/dev/null
python3 - "$DB" "$SEC_DB" <<'PY'
import sqlite3,sys
with sqlite3.connect(sys.argv[2]) as db:
 rows=db.execute("select key from vcggtx_refusals order by key,reason").fetchall()
 assert rows==[('wss://big.example',),('wss://new.example',),('wss://new.example',)],rows
 db.execute("UPDATE vcggtx_refusals SET last_seen=0")
with sqlite3.connect(sys.argv[1]) as db:
 db.execute("CREATE TABLE vcggtx_reject_policy(id INTEGER PRIMARY KEY,relay_daily,unverified_days,quarantine_days)")
 db.execute("INSERT INTO vcggtx_reject_policy VALUES(1,1000,0,0)")
PY
rejects_purge >/dev/null
python3 - "$SEC_DB" <<'PY'
import sqlite3,sys
with sqlite3.connect(sys.argv[1]) as db:
 assert db.execute("select count(*) from vcggtx_refusals").fetchone()[0]==3
PY
echo 'OK: lignes de refus expirées supprimées, durée 0 = conservées, compteurs de taille affichés'
