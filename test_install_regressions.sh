#!/usr/bin/env bash
# 0.33.5: non-regression of the defects found by installing, updating and uninstalling in an isolated namespace:
# installed version stamped, reset mark of the relays on a new installation, `relays` without settings file,
# no raw output of sha256sum / curl / userdel, one step per element on uninstall. Only functions are extracted;
# every path is a temporary one (the real /root is replaced in the extracted text), nothing system-wide is touched.
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
HERE="$PWD"
present() { grep -q -- "$1" vercinggtorix.sh || { echo "ECHEC : motif absent du script : $1"; exit 1; }; }
fn() { sed -n "/^$1() {\$/,/^}\$/p" vercinggtorix.sh; }

# --- 1. version stamped into the installed core ---------------------------------------------------------------
source <(fn core_config_text; fn core_installed_ok)
VERSION=9.8.7
LIB_DIR="$tmp/lib"; CORE_DIRS=(vercinggtorix_core)
cp -a vercinggtorix_core "$LIB_DIR.src" 2>/dev/null || { mkdir -p "$tmp/src"; cp -a vercinggtorix_core "$tmp/src/"; }
mkdir -p "$LIB_DIR"; cp -a vercinggtorix_core "$LIB_DIR/"
HERE="$PWD"
core_config_text vercinggtorix_core/config.py | grep -Fqx 'VERSION = "9.8.7"'
if core_installed_ok; then echo "ECHEC : la copie non estampillée est jugée conforme"; exit 1; fi
core_config_text vercinggtorix_core/config.py > "$LIB_DIR/vercinggtorix_core/config.py"
core_installed_ok || { echo "ECHEC : la copie estampillée est jugée non conforme"; exit 1; }
present 'core_config_text "\$HERE/\$core_dir/config.py" > '

# --- 2. reset mark of the relays on a new installation -------------------------------------------------------
source <(fn relays_fresh_needed; fn relays_fresh_mark)
DB="$tmp/x.db"
db_python() { local db="$1"; shift; python3 -I - "$db" "$@"; }
python3 -I -c 'import sqlite3,sys; sqlite3.connect(sys.argv[1]).execute("CREATE TABLE relays(url TEXT)").connection.commit()' "$DB"
relays_fresh_needed || { echo "ECHEC : une base sans marque doit demander la remise"; exit 1; }
relays_fresh_mark
if relays_fresh_needed; then echo "ECHEC : la marque posée à l'installation neuve n'est pas vue"; exit 1; fi
present 'relays_fresh_mark ||'

# --- 3. `relays` lists without settings file -----------------------------------------------------------------
{ echo 'NAME=vercinggtorix; UI_USER_FILE="$tmp/none"; OUTPUT_MODE=table'; echo 'events_dir() { echo "$HERE/vercinggtorix_core"; }'; sed -n '/^ui_relay_lists() {$/,/^# Shows the relays: state/p' vercinggtorix.sh | sed '$d' | sed "s#/root#$tmp/root#g"; } > "$tmp/lists.sh"
mkdir -p "$tmp/root"
(source "$tmp/lists.sh"; out=$(ui_relay_lists); grep -q 'RELAIS.LISTE' <<<"$out"; grep -q 'défaut' <<<"$out") \
    || { echo "ECHEC : sans fichier de réglages les défauts doivent s'afficher"; exit 1; }
mkdir -p "$tmp/root/.config/vercinggtorix"; printf '{broken' > "$tmp/root/.config/vercinggtorix/publication.json"
if (source "$tmp/lists.sh"; ui_relay_lists >/dev/null 2>&1); then echo "ECHEC : un fichier illisible doit rester une erreur"; exit 1; fi
printf '{"relays": {"diffusion": ["wss://x.example"]}}' > "$tmp/root/.config/vercinggtorix/publication.json"
(source "$tmp/lists.sh"; out=$(ui_relay_lists); grep -q 'réglée.*wss://x.example' <<<"$out") || { echo "ECHEC : liste réglée non affichée"; exit 1; }

# --- 4. no raw output ---------------------------------------------------------------------------------------
present 'sha256sum --strict --quiet --check SHA256SUMS'
present 'curl --fail --silent --show-error'
present 'userdel "\$SVC_USER" 2>/dev/null'

# --- 5. uninstall: one step per element, nothing removed when everything is declined ----------------------------
COL_OP=17 COL_STEP=21 COL_STATE=8 COLOR_ON=0
source <(fn paint_state; fn step)
OUTPUT_MODE=table
{ fn cmd_uninstall | sed "s#/root#$tmp/root#g"; } > "$tmp/uninstall.sh"
run_uninstall() {
    local answer="$1"
    (
        source "$tmp/uninstall.sh"
        need_root() { :; }; plugin_dir() { echo ""; }; plan() { :; }; result() { :; }; systemctl() { :; }
        disable_schedule() { rm -f "$MAINT_TIMER"; }; remove_plugin() { :; }; release_group() { :; }; remove_empty_group() { :; }
        userdel() { :; }; id() { return 1; }
        confirm() { [[ $answer == o ]]; }
        SERVICE=s.service; BIN="$tmp/s/bin"; UNIT="$tmp/s/unit"; MAINT_TIMER="$tmp/s/maint"; LIB_DIR="$tmp/s/lib"
        HEALTH_TIMER="$tmp/s/ht"; HEALTH_SERVICE="$tmp/s/hs"; HEALTH_NAME=h; TUI="$tmp/s/tui"; SUDOERS="$tmp/s/sudo"
        DOC_DIR="$tmp/s/doc"; VENV="$tmp/s/venv"; CONF_DIR="$tmp/s/conf"; DATA_DIR="$tmp/s/data"; SVC_USER=svc; UI_USER_FILE="$tmp/s/none"
        NAME=vercinggtorix; CORE_DIRS=(vercinggtorix_core)
        cmd_uninstall
    )
}
make_install() { rm -rf "$tmp/s"; mkdir -p "$tmp/s/lib" "$tmp/s/conf" "$tmp/s/data" "$tmp/s/doc" "$tmp/s/venv"; touch "$tmp/s"/{bin,unit,maint,ht,hs,tui,sudo}; }
make_install
declined=$(run_uninstall n)
for item in service minuterie-entretien minuterie-sante interface configuration base; do
    grep -Eq "^uninstall +$item +CONSERVE" <<<"$declined" || { echo "ECHEC : étape CONSERVE absente : $item"; exit 1; }
done
[[ -e $tmp/s/bin && -d $tmp/s/data && -d $tmp/s/conf && -e $tmp/s/tui ]] || { echo "ECHEC : refus mais éléments retirés"; exit 1; }
accepted=$(run_uninstall o)
for item in service minuterie-entretien minuterie-sante interface configuration base; do
    grep -Eq "^uninstall +$item +OK" <<<"$accepted" || { echo "ECHEC : étape OK absente : $item"; exit 1; }
done
[[ ! -e $tmp/s/bin && ! -e $tmp/s/data && ! -e $tmp/s/conf && ! -e $tmp/s/tui ]] || { echo "ECHEC : accepté mais éléments restants"; exit 1; }
absent=$(run_uninstall o)
! grep -Eq "^uninstall +(service|interface|configuration|base) " <<<"$absent" || { echo "ECHEC : étapes pour des éléments absents"; exit 1; }
echo "OK : version inscrite, marque des relais, relays sans réglages, sorties silencieuses, étapes d'uninstall"
