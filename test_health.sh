#!/bin/bash
# health, health_line and rotate_relay_logs on a synthetic database, with a fake systemctl; no root, no service.
set -u
here="$(cd "$(dirname "$0")" && pwd)"
work="$(mktemp -d)"; trap 'rm -rf -- "$work"' EXIT
VPY=python3; [[ -x /tmp/tv/bin/python3 ]] && VPY=/tmp/tv/bin/python3
info(){ printf '%s\n' "$*"; }; warn(){ printf 'WARN %s\n' "$*" >&2; }
need_root(){ :; }; need_installed(){ :; }
confirm(){ return 0; }
ask(){ local a; read -r -p "$2 [$3] : " a; printf -v "$1" '%s' "${a:-$3}"; }
db_python(){ "$VPY" -I - "$@"; }
api(){ return 0; }
maint_get(){ [[ $1 == BACKUP_DIR ]] && printf '%s' "$work/backup"; }
HERE="$here"; OUTPUT_MODE=table
NAME=vercinggtorix; SERVICE=vercinggtorix.service; SVC_USER="$(id -un)"; CONF_DIR="$work/etc"; DATA_DIR="$work/data"
MAINT_NAME=vercinggtorix-maintenance; DB="$work/data/vercinggtorix.db"; SEC_DB="$work/data/security.sqlite3"
mkdir -p "$CONF_DIR" "$DATA_DIR" "$work/backup" "$work/bin"
# fake systemctl: service active, maintenance timer active, last pass succeeded
cat > "$work/bin/systemctl" <<'X'
#!/bin/bash
case "$1" in
  is-active) echo active;;
  show) if [[ ${4:-} == ActiveEnterTimestamp ]]; then echo 'Sat 2026-12-12 23:59:10 CET'; exit 0; fi; case "$2" in *.timer) printf 'ActiveState=active\nNextElapseUSecRealtime=Sun 2026-12-13 00:30:00 CET\n';; *) printf 'Result=success\nExecMainStatus=0\nExecMainExitTimestamp=Sat 2026-12-12 00:18:39 CET\n';; esac;;
esac
X
chmod +x "$work/bin/systemctl"; export PATH="$work/bin:$PATH"
for f in filter_param health_get health_set rotate_relay_logs health_db_facts health_line cmd_health; do
    eval "$(sed -n "/^$f() {/,/^}/p" "$here/vercinggtorix.sh")"
done
eval "$(sed -n '/^BAYES_PY=/,/^)"$/p' "$here/vercinggtorix.sh")"
eval "$(sed -n '/^readonly HEALTH_NAME/,/^readonly DEFAULT_RELAY_LOG_MB/p' "$here/vercinggtorix.sh" | sed 's/^readonly //')"
FILTER_PARAMS_FILE="$work/etc/filter-params"; HEALTH_FILE="$work/data/health.json"; HEALTH_CONF="$work/etc/health.conf"
"$VPY" - "$DB" "$SEC_DB" "$here" <<'PY'
import sqlite3, sys, time
sys.path.insert(0, sys.argv[3])
from vercinggtorix_core import security
d = sqlite3.connect(sys.argv[1])
d.executescript("""
CREATE TABLE torrents(id INTEGER PRIMARY KEY,name,title);
CREATE TABLE vcggtx_fences(metric TEXT PRIMARY KEY,threshold,inner_fence,outer_fence,above,sample,computed_at);
""")
d.executemany("INSERT INTO torrents VALUES(?,?,'')", [(i, f"n{i}") for i in range(3000)])
d.execute("INSERT INTO vcggtx_fences VALUES('taille',1,1,1,0,3000,?)", (int(time.time()) - 7200,))
d.commit()
# Security database (0.33.7): 10 announcements waiting in the quarantine, counters, classifier.
security.create(sys.argv[2])
s = sqlite3.connect(sys.argv[2])
s.executemany("INSERT INTO vcggtx_quarantine(event_id,pubkey,info_hash,raw) VALUES(?,'p','h',x'00')", [(f"{i:064x}",) for i in range(10)])
s.execute("UPDATE vcggtx_counters SET value=761 WHERE key='alphabet'")
s.execute("INSERT INTO vcggtx_bayes VALUES('','bon',2),('','abus',3)")
s.commit()
PY
# 1. a healthy catalogue with a warning (quarantine 3.33 per 1000 > 1)
out="$(cmd_health)"; rc=$?
echo "$out" | grep -Eq "^SANTE.VERDICT +ALERTE +0 +1 +[0-9/]+ [0-9:]+$" || { echo "verdict attendu ALERTE"; echo "$out"; exit 1; }
echo "$out" | grep -q "3.33 ‰" || { echo "taux de quarantaine absent"; echo "$out"; exit 1; }
echo "$out" | grep -q "apprentissage 0/6" || { echo "bayésien absent ou mal décrit"; exit 1; }
echo "$out" | grep -q "alphabet 761" || { echo "compteurs absents"; exit 1; }
[[ $rc -eq 0 ]] || { echo "un avertissement ne doit pas faire échouer l'unité"; exit 1; }
[[ -s $HEALTH_FILE ]] || { echo "health.json absent"; exit 1; }
health_line | grep -Eq "^SANTE.VERDICT +ALERTE" || { echo "ligne de status absente"; exit 1; }
# 2. no threshold = failure, exit status 1
"$VPY" -c "import sqlite3,sys; d=sqlite3.connect(sys.argv[1]); d.execute('DELETE FROM vcggtx_fences'); d.commit()" "$DB"
out="$(cmd_health)"; rc=$?
echo "$out" | grep -Eq "^SANTE.VERDICT +ECHEC" && [[ $rc -eq 1 ]] || { echo "pas de seuil : ECHEC attendu"; echo "$out"; exit 1; }
# 3. rotation: a journal over the limit is archived compressed and emptied, a small one is left alone
health_set RELAY_LOG_MB 1
head -c 2000000 /dev/zero | tr '\0' 'a' > "$DATA_DIR/relay-observations.jsonl"
echo small > "$DATA_DIR/relay-passes.jsonl"
rotate_relay_logs >/dev/null
[[ ! -s $DATA_DIR/relay-observations.jsonl && -s $DATA_DIR/relay-observations.jsonl.1.gz ]] || { echo "rotation non faite"; exit 1; }
[[ $(cat "$DATA_DIR/relay-passes.jsonl") == small ]] || { echo "petit journal modifié"; exit 1; }
gzip -dc "$DATA_DIR/relay-observations.jsonl.1.gz" | wc -c | grep -q 2000000 || { echo "archive incomplète"; exit 1; }
# the setting is kept without duplicates
health_set RELAY_LOG_MB 5; health_set FREQUENCY hourly
[[ $(grep -c '^RELAY_LOG_MB=' "$HEALTH_CONF") -eq 1 && $(health_get RELAY_LOG_MB) == 5 && $(health_get FREQUENCY) == hourly ]] || { echo "réglages"; exit 1; }
# 4. API silent: a service that is still starting is not a failure; one that logged an error is
"$VPY" -c "import sqlite3,sys,time; d=sqlite3.connect(sys.argv[1]); d.execute(\"INSERT INTO vcggtx_fences VALUES('taille',1,1,1,0,3000,?)\",(int(time.time()),)); d.commit()" "$DB"
api(){ return 1; }
printf '#!/bin/bash\necho "Starting Lighthouse"\n' > "$work/bin/journalctl"; chmod +x "$work/bin/journalctl"
out="$(cmd_health)"
grep -Eq "^SANTE.CTRL +ALERTE +api +démarrage" <<<"$out" || { echo "démarrage en cours attendu"; echo "$out"; exit 1; }
printf '#!/bin/bash\necho "Starting Lighthouse"\necho "Failed to initialize database"\n' > "$work/bin/journalctl"
out="$(cmd_health)"
echo "$out" | grep -Eq "^SANTE.CTRL +ECHEC +api +muette" || { echo "panne attendue"; echo "$out"; exit 1; }
printf '#!/bin/bash\necho "Starting Lighthouse"\necho "HTTP server listening"\n' > "$work/bin/journalctl"
out="$(cmd_health)"
echo "$out" | grep -Eq "^SANTE.CTRL +ECHEC +api +muette" || { echo "à l'écoute mais muette : panne attendue"; echo "$out"; exit 1; }
echo ok
# 5. machine renderings of the same events: kv and json, one per line; codes of the catalogue only
OUTPUT_MODE=kv; out="$(cmd_health)"
grep -Eq '^SANTE\.VERDICT etat=ECHEC echecs=0 alertes=0$|^SANTE\.VERDICT etat=[A-Z]+ echecs=[0-9]+ alertes=[0-9]+ releve="[0-9/]+ [0-9:]+"$' <<<"$out" || { echo "kv"; echo "$out"; exit 1; }
! grep -v '^SANTE\.' <<<"$out" | grep -q . || { echo "kv : ligne hors catalogue"; exit 1; }
OUTPUT_MODE=json; out="$(cmd_health)"
"$VPY" -c "import json,sys; [json.loads(l)['code'] for l in sys.stdin]" <<<"$out" || { echo "json"; exit 1; }
echo ok
