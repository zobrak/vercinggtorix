#!/bin/bash
# Output events of the reports (security, filter, rejections): documented codes only, kv and json parse, table aligned.
set -u
here="$(cd "$(dirname "$0")" && pwd)"
work="$(mktemp -d)"; trap 'rm -rf -- "$work"' EXIT
VPY=python3; [[ -x /tmp/tv/bin/python3 ]] && VPY=/tmp/tv/bin/python3
HERE="$here"; OUTPUT_MODE=table; LIB_DIR="$work/nolib"; DB="$work/t.db"; SEC_DB="$work/security.sqlite3"; DATA_DIR="$work"
die(){ echo "die: $*" >&2; exit 1; }; need_root(){ :; }; need_installed(){ :; }
db_python(){ VCGGTX_EVENTS="$here/vercinggtorix_core" VCGGTX_MODE="$OUTPUT_MODE" "$VPY" - "$@"; }
for f in events_dir ev ev_render security_report stats_report cmd_rejects; do
    eval "$(sed -n "/^$f() {/,/^}/p" "$here/vercinggtorix.sh")"
done
eval "$(sed -n '/^BAYES_PY=/,/^)"$/p' "$here/vercinggtorix.sh")"
eval "$(sed -n '/^ev() /p' "$here/vercinggtorix.sh")"
"$VPY" - "$DB" "$SEC_DB" "$here" <<'PY'
import sqlite3, sys, time
sys.path.insert(0, sys.argv[3])
from vercinggtorix_core import security
d = sqlite3.connect(sys.argv[1])
d.executescript("""
CREATE TABLE torrents(id INTEGER PRIMARY KEY,name,title);
CREATE TABLE vcggtx_fences(metric TEXT PRIMARY KEY,threshold,inner_fence,outer_fence,above,sample,computed_at);
""")
d.executemany("INSERT INTO torrents VALUES(?,?,'')", [(i, f"n{i}") for i in range(100)])
d.execute("INSERT INTO vcggtx_fences VALUES('taille',900,1,900,2,100,?)", (int(time.time()),))
d.commit()
# Security database (0.33.7): quarantine with its motifs, a rejection, the classifier.
security.create(sys.argv[2])
s = sqlite3.connect(sys.argv[2])
for i in range(4):
    s.execute("INSERT INTO vcggtx_passages(id,event_id,level,outcome,policy) VALUES(?,?,'N3','quarantaine','p')", (i + 1, f"{i:064x}"))
    s.execute("INSERT INTO vcggtx_motifs(passage_id,rule,level,effect,reason) VALUES(?,'N3.ecritures-melangees','N3','quarantaine','Écritures mélangées dans un mot')", (i + 1,))
    s.execute("INSERT INTO vcggtx_quarantine(event_id,pubkey,info_hash,raw,passage_id) VALUES(?,'p','h',x'00',?)", (f"{i:064x}", i + 1))
s.execute("INSERT INTO vcggtx_passages(id,event_id,pubkey,verified,level,outcome,policy) VALUES(9,'ev1','au1',1,'N3','rejet','p')")
s.execute("INSERT INTO vcggtx_motifs(passage_id,rule,level,effect,reason) VALUES(9,'N3.terminal','N3','rejet','a, b')")
s.execute("INSERT INTO vcggtx_bayes VALUES('','bon',2),('','abus',3)")
s.commit()
PY
check_mode() {
    local mode="$1"; OUTPUT_MODE="$mode"
    local out; out="$({ security_report; stats_report; cmd_rejects; } 2>&1)" || { echo "$mode: échec"; echo "$out"; exit 1; }
    grep -q 'SECURITE.BILAN' <<<"$out" && grep -q 'FILTRE.SEUIL' <<<"$out" && grep -q 'FILTRE.REJET' <<<"$out" || { echo "$mode: codes absents"; echo "$out"; exit 1; }
    printf '%s\n' "$out"
}
out="$(check_mode table)" || { echo "$out"; exit 1; }
grep -Eq '^SECURITE.BILAN +100 +104 +100 +4 +0 +0 +oui$' <<<"$out" || { echo "table bilan"; echo "$out"; exit 1; }
grep -Eq '^CODE +METRIQUE +SEUIL' <<<"$out" || { echo "en-tête"; echo "$out"; exit 1; }
out="$(check_mode kv)" || { echo "$out"; exit 1; }
grep -Eq '^SECURITE.BILAN catalogue=100 controles=104 conformes=100 suspects=4 non_controles=0 file=0 complet=oui$' <<<"$out" || { echo "kv bilan"; echo "$out"; exit 1; }
out="$(check_mode json)" || { echo "$out"; exit 1; }
"$VPY" -c "
import json,sys
codes=set()
for l in sys.stdin:
    o=json.loads(l); codes.add(o['code'])
sys.path.insert(0, sys.argv[1]); import events
bad=[c for c in codes if not events.is_documented(c)]
assert not bad, bad
" "$here/vercinggtorix_core" <<<"$out" || { echo "json"; exit 1; }
# command line: invalid option and command give status 2, one ERR.USAGE event on the error stream, nothing on stdout
err="$(bash "$here/vercinggtorix.sh" --sortie xx 2>&1 >/dev/null)"; rc=$?
[[ $rc -eq 2 && $err == "ERR.USAGE commande=--sortie attendu=table|kv|json" ]] || { echo "option invalide : rc=$rc $err"; exit 1; }
bash "$here/vercinggtorix.sh" --sortie json frobnicate 2>&1 >/dev/null | tail -1 | grep -q '^{"code": "ERR.USAGE"' || { echo "json usage"; exit 1; }
echo ok
