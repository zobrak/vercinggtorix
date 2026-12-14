#!/usr/bin/env bash
# vercinggtorix.sh - build, install, configure and remove VercinGGtoriX, a
# local catalogue of Nostr NIP-35 torrent announcements for qBittorrent.
#
# Copyright (C) 2026 VercinGGtoriX contributors
# SPDX-License-Identifier: GPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
#
# The indexing service is Lighthouse (MIT License,
# https://github.com/bertho-zero/lighthouse) built with vercinggtorix.patch;
# its binary is named vcggtx.
#
# Principles:
#   - every choice is asked; pressing Enter keeps the value shown in [brackets];
#   - nothing is changed on the system before an explicit confirmation;
#   - nothing is installed with apt: missing packages are only reported;
#   - every removal names its target with ${var:?}, so that an empty variable
#     stops the script instead of widening the removal.

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VERSION="$(head -n 1 "$HERE/VERSION.md" 2>/dev/null || echo unknown)"
readonly HERE VERSION

# Upstream source, pinned to the commit the patch was written against.
readonly SRC_URL="https://github.com/bertho-zero/lighthouse"
readonly SRC_COMMIT="4440a6811a3b5575f2a27f0e00851c1fc26c954c"

# Installation layout. Everything carries the name of the project, except
# the binary, which carries its short name.
readonly BIN_NAME="vcggtx"
readonly BIN="/usr/local/bin/$BIN_NAME"
readonly NAME="vercinggtorix"
readonly CONF_DIR="/etc/$NAME"
readonly CONF="$CONF_DIR/config.yaml"
# Relays of the list of the script already added to this installation: a
# relay removed afterwards is not added again by an update.
readonly MERGED="$CONF_DIR/relays.merged"
readonly DATA_DIR="/var/lib/$NAME"
# conf_database KEY [FILE] - a value of the database: block of the configuration (path, security_path).
conf_database() {
    local file="${2:-$CONF}"
    [[ -r $file ]] || return 0
    sed -n "/^database:/,/^[^ ]/s/^  $1: *//p" "$file" | head -n 1
}
# Catalogue and security databases: the paths of the configuration, as the
# service reads them; by default the catalogue in DATA_DIR and the security
# database beside it. "db fresh" points both to new test files.
DB="$(conf_database path)"
DB="${DB:-$DATA_DIR/$NAME.db}"
SEC_DB="$(conf_database security_path)"
SEC_DB="${SEC_DB:-$(dirname "$DB")/security.sqlite3}"
readonly SERVICE="$NAME.service"
readonly UNIT="/etc/systemd/system/$SERVICE"
readonly SVC_USER="$NAME"

# Binary installed by version 0.1.0, replaced by "install".
readonly OLD_BIN="/usr/local/bin/lighthouse"
# Names used up to version 0.5.0, migrated by "install".
readonly OLD_NAME="lighthouse"
readonly OLD_CONF_DIR="/etc/$OLD_NAME"
readonly OLD_DATA_DIR="/var/lib/$OLD_NAME"
readonly OLD_UNIT="/etc/systemd/system/$OLD_NAME.service"
# Database maintenance: settings, default backup directory, copy of this
# script run by the systemd timer, name of the timer and of its service.
readonly MAINT_CONF="$CONF_DIR/maintenance.conf"
readonly DEFAULT_BACKUP_DIR="/var/backups/$NAME"
readonly LIB_DIR="/usr/local/lib/vercinggtorix"
readonly DOC_DIR="/usr/local/share/doc/vercinggtorix"
# DOC_FILES : the documentation of docs/ (Diátaxis pages, output events, man pages), shipped, checked and installed with the rest.
readonly -a DOC_FILES=(docs/ARCHITECTURE.md docs/TUTORIEL.md docs/GUIDES.md docs/REFERENCE.md docs/EXPLICATION.md docs/EVENTS.md docs/vercinggtorix.1 docs/vercinggtorix.sh.8)
readonly MAINT_NAME="$NAME-maintenance"
readonly MAINT_SERVICE="/etc/systemd/system/$MAINT_NAME.service"
readonly MAINT_TIMER="/etc/systemd/system/$MAINT_NAME.timer"
# Terminal interface (Python, Textual)
readonly TUI_NAME="vercinggtorix"
readonly TUI="/usr/local/bin/$TUI_NAME"
# Python packages beside the interface: the core (no Textual), the platform layer and the command-line menus.
readonly CORE_DIRS=(vercinggtorix_core vercinggtorix_platform vercinggtorix_cli)
# Python libraries of the interface: their own environment, pinned versions
# checked against the hashes of requirements.txt. Nothing is added to the
# Python of the system.
readonly VENV="$LIB_DIR/venv"
readonly VPY="$VENV/bin/python3"
readonly REQS_NAME="requirements.txt"
readonly VENV_MODULES="textual, nh3, html2text, markdown_it, qrcode, websocket"
# System packages former versions of this script offered to install.
readonly APT_PY_PACKAGES="python3-textual python3-nh3 python3-html2text python3-qrcode python3-websocket python3-statsmodels"
readonly APT_STATE="$CONF_DIR/system-packages"
# The interface never runs as root: ordinary user it belongs to, and sudo
# rule that allows its fixed root operations (one command per operation).
readonly UI_USER_FILE="$CONF_DIR/ui-user"
readonly SUDOERS="/etc/sudoers.d/$NAME"
readonly UI_DEFAULT_USER="vcgui"
# Administration key of the local API: the key is in a root-only file, the
# service only knows its SHA-256 (configuration file). The key of the
# configuration file ("api_key") is the read key: search and statistics only.
readonly ADMIN_KEY_FILE="$CONF_DIR/admin-key"
# Number of timestamped backups the interface keeps (maintenance.conf).
readonly DEFAULT_KEEP_BACKUPS=3
readonly ADMIN_OPS="backup compact repair facets sanitize clear-exclusions reset history moderate lift reintegrate unlearn derogation alphabets relays settings"

# Defaults offered by the questions.
readonly DEFAULT_PORT="9999"
readonly DEFAULT_HOST="127.0.0.1"
# Default NIP-35 relays. Additional relays can be configured with relays.
readonly DEFAULT_RELAYS="wss://nostr.data.haus wss://relay.ditto.pub wss://relay.dreamith.to"

# --- helpers ----------------------------------------------------------------

info() { printf '%s\n' "$*"; }
# OUTPUT_MODE : rendering of the output events (table | kv | json), chosen with « --sortie MODE » before the command.
OUTPUT_MODE=table
# ev CODE champ=valeur... - one output event (code documented in docs/EVENTS.md), tab separated for ev_render.
ev() { local IFS=$'\t'; printf '%s\n' "$*"; }
# events_dir - the directory of events.py, readable by the service account (the installed copy when there is one).
events_dir() { if [[ -d $LIB_DIR/vercinggtorix_core ]]; then printf '%s' "$LIB_DIR/vercinggtorix_core"; else printf '%s' "$HERE/vercinggtorix_core"; fi; }
# ev_render - renders the events read on the standard input in OUTPUT_MODE.
ev_render() { python3 -I "$(events_dir)/events.py" render --mode "$OUTPUT_MODE"; }
# ev_emit FD CODE champ=valeur... - one event written on the descriptor FD (kv line, or JSON object when
# OUTPUT_MODE=json); a value holding a space, a quote, « = » or a backslash is quoted like a JSON string.
ev_emit() {
    local fd="$1" code="$2" pair key value out
    shift 2
    if [[ $OUTPUT_MODE == json ]]; then out="{\"code\": \"$code\""; else out="$code"; fi
    for pair in "$@"; do
        key="${pair%%=*}"; value="${pair#*=}"
        value="${value//\\/\\\\}"; value="${value//\"/\\\"}"; value="${value//$'\n'/\\n}"; value="${value//$'\t'/\\t}"
        if [[ $OUTPUT_MODE == json ]]; then out+=", \"$key\": \"$value\""
        elif [[ -z $value || $value == *[[:space:]\"=\\]* ]]; then out+=" $key=\"$value\""
        else out+=" $key=$value"; fi
    done
    [[ $OUTPUT_MODE == json ]] && out+="}"
    printf '%s\n' "$out" >&"$fd"
}
ev_err() { ev_emit 2 "$@"; }
# Column widths of the streamed lines (longest operation, longest step name, longest state).
COL_OP=17 COL_STEP=21 COL_STATE=8
COLOR_ON=0
[[ -t 1 && -z ${NO_COLOR:-} && ${TERM:-} != dumb ]] && COLOR_ON=1
# paint_state STATE - the state padded to COL_STATE, coloured on a terminal (green OK, yellow IGNORE, red failures);
# NO_COLOR (no-color.org) disables the colours.
paint_state() {
    local pad code=""
    printf -v pad '%*s' $(( COL_STATE - ${#1} > 0 ? COL_STATE - ${#1} : 0 )) ''
    if (( COLOR_ON )); then
        case "$1" in
            OK|ACTIF|active) code=32 ;;
            IGNORE|ABANDON|CONSERVE|INACTIF) code=33 ;;
            ECHEC|ERREUR|ALERTE|failed) code=31 ;;
        esac
    fi
    if [[ -n $code ]]; then printf '\033[%sm%s\033[0m%s' "$code" "$1" "$pad"; else printf '%s%s' "$1" "$pad"; fi
}
# step OPERATION STEP STATE [DETAIL] - one step of an operation (code OP.ETAPE), streamed as it happens: one aligned
# line in table mode. STATE: OK, ECHEC, IGNORE, ABANDON.
step() {
    if [[ $OUTPUT_MODE == table ]]; then
        printf '%-*s %-*s %s %s\n' "$COL_OP" "$1" "$COL_STEP" "$2" "$(paint_state "$3")" "${4:-}" | sed 's/ *$//'
    else
        ev_emit 1 OP.ETAPE operation="$1" etape="$2" etat="$3" detail="${4:-}"
    fi
}
# plan OPERATION ACTION TARGET - one planned action shown before a confirmation (code OP.PLAN).
plan() {
    if [[ $OUTPUT_MODE == table ]]; then
        printf '%-*s %-*s %s\n' "$COL_OP" "$1" "$COL_STEP" "$2" "${3:-}" | sed 's/ *$//'
    else
        ev_emit 1 OP.PLAN operation="$1" action="$2" cible="${3:-}"
    fi
}
# result OPERATION STATE [DETAIL] - the end of an operation (code OP.BILAN).
result() {
    if [[ $OUTPUT_MODE == table ]]; then
        printf '%-*s %-*s %s %s\n' "$COL_OP" "$1" "$COL_STEP" BILAN "$(paint_state "$2")" "${3:-}" | sed 's/ *$//'
    else
        ev_emit 1 OP.BILAN operation="$1" etat="$2" detail="${3:-}"
    fi
}
warn() { ev_err ERR.ALERTE operation="${FUNCNAME[1]:-main}" detail="$*"; }
die()  { ev_err ERR.ECHEC operation="${FUNCNAME[1]:-main}" cause="$*"; exit 1; }
# die_usage COMMAND EXPECTED - invalid command or argument, status 2.
die_usage() { ev_err ERR.USAGE commande="$1" attendu="$2"; exit 2; }
# die_need WHAT - missing right, installation or service, status 3.
die_need() { ev_err ERR.PREREQUIS manque="$1"; exit 3; }
# die_refused RULE - refused by a safety rule, status 4.
die_refused() { ev_err ERR.REFUS regle="$1"; exit 4; }

# ask VAR "question" "default" - Enter keeps the default.
ASSUME_YES=0
ask() {
    local answer
    if (( ${ASSUME_YES:-0} )); then printf -v "$1" '%s' "$3"; return 0; fi
    read -r -p "$2 [$3] : " answer || die "entrée interrompue"
    printf -v "$1" '%s' "${answer:-$3}"
}

# confirm "question" "o|n" - returns 0 for yes. Enter keeps the default.
confirm() {
    local answer
    if (( ${ASSUME_YES:-0} )); then [[ $2 == o ]]; return; fi
    while true; do
        read -r -p "$1 (o/n) [$2] : " answer || die "entrée interrompue"
        case "${answer:-$2}" in
            o|O|oui) return 0 ;;
            n|N|non) return 1 ;;
            *) ev_err ERR.USAGE commande=réponse attendu="o|n" ;;
        esac
    done
}

# Stops unless run as root (system-changing actions).
need_root() {
    [[ $EUID -eq 0 ]] || die_need root
}

# needs_migration - tells whether an installation under the names used up
# to version 0.5.0 is present.
needs_migration() { [[ -e $OLD_UNIT || ( -e $OLD_CONF_DIR/config.yaml && ! -e $CONF ) ]]; }

# Stops when an installation of an older name still needs migrating.
need_installed() {
    needs_migration && die_need migration
    [[ -e $CONF ]] || die_need installation
    [[ -x $BIN ]] || die_need binaire
}

# missing_cmds cmd... - prints the commands that are not available.
missing_cmds() {
    local cmd
    for cmd in "$@"; do
        command -v "$cmd" >/dev/null 2>&1 || printf '%s ' "$cmd"
    done
}

new_key() { head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n'; }

valid_relay() { [[ $1 =~ ^wss?://[A-Za-z0-9._:/-]+$ ]]; }

# conf_get KEY [FILE] - reads a scalar of the "server:" section.
conf_get() {
    local file="${2:-$CONF}"
    [[ -r $file ]] || return 0
    sed -n "/^server:/,/^[^ ]/s/^  $1: *//p" "$file" | head -n 1
}

# conf_relays [FILE] - prints the relay URLs of a config file, space separated.
conf_relays() {
    local file="${1:-$CONF}"
    [[ -r $file ]] || return 0
    sed -n 's/^    - url: *"\(.*\)"$/\1/p' "$file" | tr '\n' ' ' | sed 's/ $//'
}

# admin_key_hash - creates the administration key if needed (root only,
# 0600) and prints its SHA-256.
admin_key_hash() {
    if [[ ! -s $ADMIN_KEY_FILE ]]; then
        install -d -m 0750 -o root -g "$SVC_USER" "$CONF_DIR"
        (umask 077; new_key > "$ADMIN_KEY_FILE.new")
        chown root:root "$ADMIN_KEY_FILE.new"
        mv -f "$ADMIN_KEY_FILE.new" "$ADMIN_KEY_FILE"
    fi
    [[ $(stat -c '%U %a' "$ADMIN_KEY_FILE") == "root 600" ]] \
        || die "$ADMIN_KEY_FILE doit appartenir à root, mode 600."
    printf '%s' "$(cat "$ADMIN_KEY_FILE")" | sha256sum | cut -d' ' -f1
}

# listen_host - prints the listening address of the configuration
# (127.0.0.1 when the file gives none).
listen_host() {
    local host
    host="$(conf_get host)"
    printf '%s\n' "${host:-$DEFAULT_HOST}"
}

# host_port HOST PORT - prints HOST:PORT, an IPv6 address between brackets.
host_port() {
    if [[ $1 == *:* ]]; then printf '[%s]:%s\n' "$1" "$2"; else printf '%s:%s\n' "$1" "$2"; fi
}

# api_url - prints the URL on which this machine reaches the service: the
# listening address, or the loopback address when it listens everywhere.
api_url() {
    local host
    host="$(listen_host)"
    case "$host" in
        0.0.0.0) host=127.0.0.1 ;;
        ::) host=::1 ;;
    esac
    printf 'http://%s\n' "$(host_port "$host" "$(conf_get port)")"
}

# api METHOD PATH [JSON] - calls the local API with the administration key
# (read key for a service older than 0.29.4).
# The key is passed through the environment, never on a command line.
api() {
    local key
    if [[ -n $(conf_get admin_key_sha256) && -r $ADMIN_KEY_FILE ]]; then
        key="$(cat "$ADMIN_KEY_FILE")"
    else
        key="$(conf_get api_key)"
    fi
    VCGGTX_URL="$(api_url)" VCGGTX_KEY="$key" \
    python3 - "$@" <<'PY'
import os, sys, urllib.request
method, path = sys.argv[1], sys.argv[2]
body = sys.argv[3].encode() if len(sys.argv) > 3 else None
request = urllib.request.Request(
    os.environ["VCGGTX_URL"] + path, data=body, method=method,
    headers={"X-API-Key": os.environ["VCGGTX_KEY"], "Content-Type": "application/json"})
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
try:
    with opener.open(request, timeout=15) as response:
        sys.stdout.write(response.read().decode())
except Exception as error:  # reported to the caller through the exit status
    sys.exit(f"API {method} {path} : {error}")
PY
}

# wait_api - waits until the service answers (900 attempts at most).
wait_api() {
    local attempt
    for ((attempt=1; attempt<=900; attempt++)); do
        api GET /api/setup/status >/dev/null 2>&1 && return 0
        if (( attempt % 10 == 0 )); then step moteur initialisation OK "attente API $attempt/900"; fi
        sleep 1
    done
    return 1
}

# Restarts the service and waits until its API answers.
restart_service() {
    systemctl restart "$SERVICE"
    wait_api || die "le service ne répond pas : journalctl -u $SERVICE -n 50"
}

# --- build ------------------------------------------------------------------

# core_files - the Python modules of the packages in CORE_DIRS, as found beside this script (without bytecode).
core_files() {
    (cd "$HERE" && find "${CORE_DIRS[@]}" -type f -name '*.py' ! -path '*/__pycache__/*' 2>/dev/null | LC_ALL=C sort)
}

# Validate the release before building or installing any file.
verify_release() {
    local mode="${1:-deploy}" file
    local files=(VERSION.md vercinggtorix.sh vercinggtorix vercinggtorix.py vercinggtorix.service requirements.txt SOURCE.sha256 README.md CHANGELOG.md LIMITES.md LICENSE CREDITS.md THIRD_PARTY_NOTICES.md BUILD.md LICENSES/Lighthouse-MIT.txt "${DOC_FILES[@]}")
    [[ $VERSION =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "VERSION.md invalide."
    if [[ $mode == source ]]; then
        files+=(vercinggtorix.patch collect_licenses.py check_docs.py check_code.py)
    else
        files+=("$BIN_NAME" "$BIN_NAME.build")
    fi
    local core_dir core_file
    for core_dir in "${CORE_DIRS[@]}"; do files+=("$core_dir/__init__.py"); done
    while IFS= read -r core_file; do files+=("$core_file"); done < <(core_files)
    [[ -f $HERE/SHA256SUMS ]] || die "manifeste SHA256SUMS absent."
    (cd "$HERE" && sha256sum --strict --quiet --check SHA256SUMS) \
        || die "archive incohérente : réextraire le paquet complet."
    for file in "${files[@]}"; do
        grep -Eq "^[a-f0-9]{64}  $file$" "$HERE/SHA256SUMS" || die "fichier non couvert : $file"
    done
    if [[ $mode == source ]]; then
        cmp -s "$HERE/SOURCE.sha256" <(cd "$HERE" && sha256sum vercinggtorix.patch) \
            || die "empreinte du correctif incohérente."
    fi
}

# Prints the build receipt: version, source commit and source checksum.
build_receipt() {
    printf 'version=%s\ncommit=%s\n' "$VERSION" "$SRC_COMMIT"
    cat "$HERE/SOURCE.sha256"
    (cd "$HERE" && sha256sum "$BIN_NAME")
}

# Succeeds when the compiled binary matches this source (receipt present and equal).
binary_current() {
    [[ -x $HERE/$BIN_NAME && -f $HERE/$BIN_NAME.build && -f $HERE/SOURCE.sha256 ]] || return 1
    cmp -s "$HERE/$BIN_NAME.build" <(build_receipt)
}

# Package only deployment artifacts. No Go sources, patch or tests.
package_release() {
    local stage="$1" arch="$2"
    local archive="$HERE/vercinggtorix-$VERSION-linux-${arch}.tar.gz"
    local files=(VERSION.md vercinggtorix.sh vercinggtorix vercinggtorix.py vercinggtorix.service requirements.txt SOURCE.sha256 "$BIN_NAME" "$BIN_NAME.build" test_description.py vcgtest.py README.md CHANGELOG.md LIMITES.md LICENSE CREDITS.md THIRD_PARTY_NOTICES.md BUILD.md "${DOC_FILES[@]}")
    mkdir -p "$stage/docs"
    binary_current || die "binaire incohérent : paquet non créé."
    local file
    for file in "${files[@]}"; do
        cp -p "$HERE/$file" "$stage/$file"
    done
    cp -a "$HERE/LICENSES" "$stage/LICENSES"
    core_files | (cd "$HERE" && xargs -d '\n' cp --parents -t "$stage")
    if [[ -d $HERE/.build-notices ]]; then
        cp -a "$HERE/.build-notices" "$stage/LICENSES/generated"
    fi
    (cd "$stage" && find . -type f ! -name SHA256SUMS -printf '%P\0' | sort -z | xargs -0 sha256sum > SHA256SUMS)
    tar -C "$stage" -czf "$archive.new" .
    mv -f "$archive.new" "$archive"
    (cd "$HERE" && sha256sum "$(basename "$archive")" > "$(basename "$archive").sha256")
    step build paquet OK "$archive"
    step build sha256 OK "$(cut -d' ' -f1 "$archive.sha256")"
}

# verify_copy SRC DST - dies unless both files are byte-identical.
verify_copy() {
    cmp -s "$1" "$2" || die "copie non conforme : $2"
}

# Dies unless the binary is present, current and verifiable.
ensure_binary() {
    binary_current || die "binaire absent, obsolète ou non vérifiable. Compiler sur la machine de build, puis transférer vcggtx et vcggtx.build avec tous les fichiers de cette version."
    step verification binaire OK "$VERSION"
}

# build : compiles the binary (normal user, no root).
cmd_build() {
    # A deployment package holds the compiled binary and no patch: nothing to build there.
    if [[ -f $HERE/$BIN_NAME.build ]] && ! grep -Eq "  vercinggtorix\.patch$" "$HERE/SHA256SUMS" 2>/dev/null; then
        die "ce dossier contient le paquet de déploiement, déjà compilé : lancer ./vercinggtorix.sh install (build ne sert que dans l'archive source)."
    fi
    verify_release source
    local missing
    missing="$(missing_cmds git go gcc tar sha256sum python3)"
    if [[ -n $missing ]]; then
        step build dependances ECHEC "${missing% }"
        die_need "commandes:${missing% } (Debian 13 : apt install git golang-go gcc libc6-dev)"
    fi
    [[ -f $HERE/vercinggtorix.patch ]] || die_need "fichier:$HERE/vercinggtorix.patch"

    plan build source "$SRC_URL"
    plan build commit "$SRC_COMMIT"
    plan build go "$(go version)"
    plan build sortie "$HERE/$BIN_NAME"
    confirm "Lancer la compilation ?" o || { result build ABANDON; return 0; }

    local tmp
    tmp="$(mktemp -d)"
    [[ -n $tmp && -d $tmp ]] || die "dossier temporaire indisponible."
    # shellcheck disable=SC2064  # expand now: tmp is local
    trap "rm -rf -- '${tmp:?}'" EXIT

    git clone --quiet "$SRC_URL" "$tmp/src"
    git -C "$tmp/src" checkout --quiet "$SRC_COMMIT"
    [[ "$(git -C "$tmp/src" rev-parse HEAD)" == "$SRC_COMMIT" ]] \
        || die "le commit obtenu n'est pas celui attendu."
    git -C "$tmp/src" apply --check "$HERE/vercinggtorix.patch" \
        || die "le correctif ne s'applique pas proprement."
    git -C "$tmp/src" apply "$HERE/vercinggtorix.patch"

    # go-nostr v0.37.5 uses gobwas/ws, which does not honor HTTP_PROXY.
    # Work on a private copy of the verified Go module, never the module cache.
    local module_dir
    module_dir="$(cd "$tmp/src" && go mod download -json github.com/nbd-wtf/go-nostr@v0.37.5 | python3 -c 'import json,sys; print(json.load(sys.stdin)["Dir"])')"
    cp -a "$module_dir" "$tmp/nostr-proxy"
    chmod -R u+w "$tmp/nostr-proxy"
    python3 - "$tmp/nostr-proxy/connection.go" <<'PYTOR'
from pathlib import Path
import sys
p=Path(sys.argv[1]); s=p.read_text()
needle='conn, _, hs, err := dialer.Dial(ctx, url)'
assert s.count(needle)==1
s=s.replace(needle,'dialer.NetDial = vcggtxDial\n\t'+needle)
# v0.37.5 reads a whole message in memory without any limit.
for src in ('c.flateReader', 'c.reader'):
    needle='if _, err := io.Copy(buf, %s); err != nil {' % src
    assert s.count(needle)==1
    s=s.replace(needle,'if err := vcggtxCopy(buf, %s, c.url); err != nil {' % src)
needle='type Connection struct {\n'
assert s.count(needle)==1
s=s.replace(needle,needle+'\turl               string\n')
needle='return &Connection{\n'
assert s.count(needle)==1
s=s.replace(needle,needle+'\t\turl:               url,\n')
p.write_text(s)
PYTOR
    cat > "$tmp/nostr-proxy/vcggtx_proxy.go" <<'GOTOR'
package nostr

import (
    "context"
    "crypto/rand"
    "encoding/hex"
    "errors"
    "io"
    "strconv"
    "time"
    "fmt"
    "net"
    "net/http"
    "os"
    "strings"
    "testing"
)

var proxyFile = "/etc/vercinggtorix/tor-proxy"

// vcggtxSetting reads the Tor setting. Only the explicit value "off" allows
// a direct connection; a missing or unreadable file allows nothing.
func vcggtxSetting(inTest bool) (endpoint string, direct bool, err error) {
    raw, err := os.ReadFile(proxyFile)
    if err != nil {
        if os.IsNotExist(err) && inTest { return "", true, nil }
        return "", false, fmt.Errorf("Tor setting unreadable (%s): no connection", proxyFile)
    }
    value := strings.TrimSpace(string(raw))
    if value == "off" { return "", true, nil }
    if h, _, err := net.SplitHostPort(value); err != nil || net.ParseIP(h)==nil { return "", false, fmt.Errorf("invalid SOCKS5 configuration") }
    return value, false, nil
}

func vcggtxDial(ctx context.Context, network, addr string) (net.Conn, error) {
    // Test binaries run on build machines, which have no setting.
    endpoint, direct, err := vcggtxSetting(testing.Testing())
    if err != nil { return nil, err }
    if direct { return (&net.Dialer{}).DialContext(ctx, network, addr) }
    return vcggtxSOCKS(ctx, endpoint, addr)
}

// vcggtxSOCKSReason names a SOCKS5 reply code (RFC 1928, section 6).
func vcggtxSOCKSReason(code byte) string {
    switch code {
    case 1: return "general failure"
    case 2: return "connection not allowed"
    case 3: return "network unreachable"
    case 4: return "host unreachable"
    case 5: return "connection refused"
    case 6: return "TTL expired"
    case 7: return "command not supported"
    case 8: return "address type not supported"
    }
    return "unknown"
}

func vcggtxSOCKS(ctx context.Context, endpoint, addr string) (net.Conn, error) {
    host, portString, err := net.SplitHostPort(addr)
    if err != nil { return nil, err }
    port, err := strconv.Atoi(portString)
    if err != nil || port < 1 || port > 65535 || len(host) > 255 || len(host) == 0 { return nil, fmt.Errorf("invalid destination") }
    c, err := (&net.Dialer{}).DialContext(ctx, "tcp", endpoint)
    if err != nil { return nil, fmt.Errorf("SOCKS5 TCP: %w", err) }
    ok := false
    defer func(){ if !ok { c.Close() } }()
    deadline := time.Now().Add(60*time.Second)
    if d, exists := ctx.Deadline(); exists && d.Before(deadline) { deadline = d }
    if err = c.SetDeadline(deadline); err != nil { return nil, err }
    stop := context.AfterFunc(ctx, func(){ c.Close() })
    defer stop()
    exchange := func(request []byte, n int) ([]byte,error) {
        if _, e := c.Write(request); e != nil { return nil,e }
        reply := make([]byte,n)
        _, e := io.ReadFull(c,reply)
        return reply,e
    }
    // No answer is not a refusal: say which one happened.
    silent := func(step string, e error) error {
        if ctx.Err()!=nil || errors.Is(e,os.ErrDeadlineExceeded) { return fmt.Errorf("SOCKS5 %s timed out: no answer from the proxy in time",step) }
        return fmt.Errorf("SOCKS5 %s interrupted: %w",step,e)
    }
    reply, err := exchange([]byte{5,1,2},2)
    if err != nil { return nil,silent("negotiation",err) }
    if reply[0]!=5 || reply[1]!=2 { return nil,fmt.Errorf("SOCKS5 authentication method refused") }
    random := make([]byte,32)
    if _,err = rand.Read(random); err != nil { return nil,err }
    user, password := "<torS0X>0",hex.EncodeToString(random)
    auth := append([]byte{1,byte(len(user))},[]byte(user)...)
    auth = append(auth,byte(len(password))); auth = append(auth,[]byte(password)...)
    reply,err = exchange(auth,2)
    if err != nil { return nil,silent("authentication",err) }
    if reply[0]!=1 || reply[1]!=0 { return nil,fmt.Errorf("SOCKS5 authentication refused") }
    req := append([]byte{5,1,0,3,byte(len(host))},[]byte(host)...)
    req = append(req,byte(port>>8),byte(port))
    reply,err = exchange(req,4)
    if err != nil { return nil,silent("CONNECT",err) }
    if reply[0]!=5 || reply[2]!=0 { return nil,fmt.Errorf("invalid SOCKS5 reply") }
    if reply[1]!=0 { return nil,fmt.Errorf("SOCKS5 CONNECT refused by the proxy (code %d: %s)",reply[1],vcggtxSOCKSReason(reply[1])) }
    n := 0
    switch reply[3] {
    case 1: n=4
    case 4: n=16
    case 3:
        var size [1]byte
        if _,err=io.ReadFull(c,size[:]); err!=nil { return nil,err }
        n=int(size[0])
    default: return nil,fmt.Errorf("invalid SOCKS5 reply")
    }
    if _,err=io.CopyN(io.Discard,c,int64(n+2)); err!=nil { return nil,err }
    if !stop() || ctx.Err()!=nil { return nil,context.Canceled }
    if err=c.SetDeadline(time.Time{}); err!=nil { return nil,err }
    ok=true
    return c,nil
}

// MessageLimit gives the largest message accepted from a relay, in bytes
// (NIP-11 max_message_length). OnOversize is told, for each message
// dropped: its relay, the size read (capped: reading stopped before the
// end) and the start of the message, at most the limit, where the service
// may look for an identifier. Both are set by the service.
var (
    MessageLimit func() int64
    OnOversize   func(url string, size int64, capped bool, head []byte)
)

// vcggtxCopy reads one message without ever holding more than the limit:
// a larger message is read to its end and dropped, and the connection is
// closed when it exceeds 64 times the limit. Technical bound, not a measure:
// it caps the effort spent on one message (CWE-409, « Improper Handling of
// Highly Compressed Data (Data Amplification) », and CWE-770) whatever the
// catalogue holds; a legitimate message is under the limit, 99.9 % under 50 KB.
func vcggtxCopy(dst io.Writer, src io.Reader, url string) error {
    var limit int64
    if MessageLimit != nil { limit = MessageLimit() }
    if limit <= 0 { _, err := io.Copy(dst, src); return err }
    n, err := io.Copy(dst, io.LimitReader(src, limit+1))
    if err != nil { return err }
    if n <= limit { return nil }
    var head []byte
    if b, ok := dst.(interface{ Bytes() []byte }); ok { head = append(head, b.Bytes()...) }
    if b, ok := dst.(interface{ Reset() }); ok { b.Reset() }
    rest, err := io.Copy(io.Discard, io.LimitReader(src, 64*limit))
    if OnOversize != nil { OnOversize(url, n+rest, err == nil && rest >= 64*limit, head) }
    if err != nil { return err }
    if rest >= 64*limit { return fmt.Errorf("message far above the limit of %d bytes", limit) }
    return nil
}

func init() {
    // Always installed: the setting is read at each connection, so a change
    // applies without waiting for a restart and its absence blocks HTTP too.
    t := http.DefaultTransport.(*http.Transport).Clone()
    t.Proxy = nil
    t.DialContext = vcggtxDial
    http.DefaultTransport = t
}
GOTOR
    cat > "$tmp/nostr-proxy/vcggtx_proxy_test.go" <<'GOTEST'
package nostr

import (
    "bytes"
    "context"
    "io"
    "net"
    "os"
    "strings"
    "testing"
    "time"
)
func TestVcggtxSettingFailsClosed(t *testing.T) {
    old:=proxyFile; defer func(){proxyFile=old}()
    dir:=t.TempDir()
    proxyFile=dir+"/absent"
    if _,direct,err:=vcggtxSetting(false); err==nil || direct {t.Fatal("missing setting must refuse every connection")}
    proxyFile=dir+"/tor-proxy"
    write:=func(v string){ if e:=os.WriteFile(proxyFile,[]byte(v),0o600);e!=nil{t.Fatal(e)} }
    write("off\n")
    if _,direct,err:=vcggtxSetting(false); err!=nil || !direct {t.Fatal("explicit off must allow a direct connection")}
    write("127.0.0.1:9050\n")
    if endpoint,direct,err:=vcggtxSetting(false); err!=nil || direct || endpoint!="127.0.0.1:9050" {t.Fatal("endpoint not read")}
    write("")
    if _,direct,err:=vcggtxSetting(false); err==nil || direct {t.Fatal("empty setting must refuse")}
    write("localhost:9050")
    if _,direct,err:=vcggtxSetting(false); err==nil || direct {t.Fatal("host name must be refused")}
}
func TestVcggtxSOCKS(t *testing.T) {
    l,err:=net.Listen("tcp","127.0.0.1:0")
    if err!=nil { t.Fatal(err) }; defer l.Close()
    credentials:=make(chan string,2)
    serverErrors:=make(chan string,2)
    go func(){
        for i:=0;i<2;i++ {
            c,e:=l.Accept()
            if e!=nil { serverErrors<-e.Error(); return }
            func(){
                defer c.Close()
                c.SetDeadline(time.Now().Add(5*time.Second))
                read:=func(n int) []byte { b:=make([]byte,n); if _,e:=io.ReadFull(c,b);e!=nil{return nil};return b }
                if !bytes.Equal(read(3),[]byte{5,1,2}) {serverErrors<-"unexpected method";return}
                c.Write([]byte{5,2})
                h:=read(2);if len(h)!=2 || h[0]!=1 {serverErrors<-"invalid auth";return}
                if string(read(int(h[1])))!="<torS0X>0" {serverErrors<-"invalid username";return}
                n:=read(1);if len(n)!=1 || n[0]!=64 {serverErrors<-"invalid password length";return}
                credentials<-string(read(int(n[0])))
                c.Write([]byte{1,0})
                if !bytes.Equal(read(5),[]byte{5,1,0,3,13}) || string(read(13))!="relay.example" || !bytes.Equal(read(2),[]byte{1,187}) {serverErrors<-"destination not remotely resolved";return}
                c.Write([]byte{5,0,0,1,0,0,0,0,0,0})
            }()
        }
    }()
    for i:=0;i<2;i++ {
        ctx,cancel:=context.WithTimeout(context.Background(),5*time.Second)
        c,e:=vcggtxSOCKS(ctx,l.Addr().String(),"relay.example:443")
        cancel()
        if e!=nil {select {case msg:=<-serverErrors:t.Fatal(msg);default:t.Fatal(e)}}
        c.Close()
    }
    first,second:=<-credentials,<-credentials
    if first==second {t.Fatal("isolation parameter reused")}
    denied,err:=net.Listen("tcp","127.0.0.1:0")
    if err!=nil {t.Fatal(err)};defer denied.Close()
    go func(){c,e:=denied.Accept();if e==nil {defer c.Close();io.ReadFull(c,make([]byte,3));c.Write([]byte{5,0})}}()
    ctx,cancel:=context.WithTimeout(context.Background(),5*time.Second);defer cancel()
    c,e:=vcggtxSOCKS(ctx,denied.Addr().String(),"relay.example:443")
    if e==nil {c.Close();t.Fatal("unauthenticated fallback accepted")}
}
// A refusal by the proxy and a silence of the proxy are two different errors.
func TestVcggtxCopy(t *testing.T) {
    old:=MessageLimit; defer func(){MessageLimit=old; OnOversize=nil}()
    MessageLimit=func() int64 { return 100 }
    told:=""; size:=int64(0); capped:=false; head:=""
    OnOversize=func(u string, n int64, c bool, h []byte){ told=u; size=n; capped=c; head=string(h) }
    var b bytes.Buffer
    if e:=vcggtxCopy(&b,strings.NewReader(strings.Repeat("a",100)),"wss://r"); e!=nil || b.Len()!=100 || told!="" {t.Fatalf("at the limit: %v %d %q",e,b.Len(),told)}
    b.Reset()
    if e:=vcggtxCopy(&b,strings.NewReader(strings.Repeat("a",101)),"wss://r"); e!=nil || b.Len()!=0 || told!="wss://r" || size!=101 || capped || len(head)!=101 {t.Fatalf("above: %v %d %q %d %v %d",e,b.Len(),told,size,capped,len(head))}
    if e:=vcggtxCopy(&b,strings.NewReader(strings.Repeat("a",7000)),"wss://r"); e==nil || b.Len()!=0 || !capped || size!=6501 {t.Fatalf("bomb: %v %d %v %d",e,b.Len(),capped,size)}
    MessageLimit=nil
    if e:=vcggtxCopy(&b,strings.NewReader(strings.Repeat("a",7000)),"wss://r"); e!=nil || b.Len()!=7000 {t.Fatalf("no limit: %v",e)}
}

func TestVcggtxSOCKSFailures(t *testing.T) {
    serve:=func(reply []byte) string {
        l,err:=net.Listen("tcp","127.0.0.1:0")
        if err!=nil { t.Fatal(err) }
        t.Cleanup(func(){l.Close()})
        go func(){
            c,e:=l.Accept();if e!=nil {return}
            defer c.Close()
            read:=func(n int){io.ReadFull(c,make([]byte,n))}
            read(3);c.Write([]byte{5,2})
            h:=make([]byte,2);io.ReadFull(c,h);read(int(h[1]))
            n:=make([]byte,1);io.ReadFull(c,n);read(int(n[0]));c.Write([]byte{1,0})
            read(5+13+2)
            if reply!=nil {c.Write(reply)} else {time.Sleep(2*time.Second)}
        }()
        return l.Addr().String()
    }
    ctx,cancel:=context.WithTimeout(context.Background(),5*time.Second);defer cancel()
    _,e:=vcggtxSOCKS(ctx,serve([]byte{5,5,0,1,0,0,0,0,0,0}),"relay.example:443")
    if e==nil || !strings.Contains(e.Error(),"refused by the proxy (code 5: connection refused)") {t.Fatalf("refusal: %v",e)}
    short,stop:=context.WithTimeout(context.Background(),300*time.Millisecond);defer stop()
    _,e=vcggtxSOCKS(short,serve(nil),"relay.example:443")
    if e==nil || !strings.Contains(e.Error(),"timed out") {t.Fatalf("silence: %v",e)}
}
GOTEST
    local docs_out
    docs_out="$(python3 "$HERE/check_docs.py")" || { printf '%s\n' "$docs_out" >&2; step build documentation ECHEC; die "documentation incohérente avec le code"; }
    step build documentation OK
    local code_out
    code_out="$(python3 "$HERE/check_code.py")" || { printf '%s\n' "$code_out" >&2; step build code ECHEC; die "code Python non conforme"; }
    step build code OK
    (cd "$tmp/src" && go test "$tmp/nostr-proxy/vcggtx_proxy.go" "$tmp/nostr-proxy/vcggtx_proxy_test.go") >&2
    (cd "$tmp/src" && go mod edit -replace=github.com/nbd-wtf/go-nostr="$tmp/nostr-proxy")

    # The web interface is not built: only a placeholder is embedded.
    mkdir -p "$tmp/src/internal/api/static"
    : > "$tmp/src/internal/api/static/.keep"

    (cd "$tmp/src" && CGO_ENABLED=1 go test -tags fts5 ./internal/... ./cmd/...) >&2 || { step build tests ECHEC; die "tests Go en échec"; }
    step build tests OK
    (cd "$tmp/src" && CGO_ENABLED=1 go build -trimpath -tags fts5 \
        -ldflags "-X main.version=$VERSION" -o "$tmp/$BIN_NAME" ./cmd/lighthouse)
    step build compilation OK
    (cd "$tmp/src" && CGO_ENABLED=1 go list -deps -json -tags fts5 ./cmd/lighthouse) \
        | python3 "$HERE/collect_licenses.py" "$tmp/notices" "$(go env GOROOT)"
    if [[ -d $HERE/.build-notices ]]; then
        rm -rf -- "$HERE/.build-notices"
    fi
    mv "$tmp/notices" "$HERE/.build-notices"
    install -m 0755 "$tmp/$BIN_NAME" "$HERE/$BIN_NAME.new"
    mv -f "$HERE/$BIN_NAME.new" "$HERE/$BIN_NAME"
    build_receipt > "$HERE/$BIN_NAME.build.new"
    mv -f "$HERE/$BIN_NAME.build.new" "$HERE/$BIN_NAME.build"

    package_release "$tmp/package" "$(go env GOARCH)"
    rm -rf -- "${tmp:?}"
    trap - EXIT
    result build OK "$HERE/$BIN_NAME"
}

# --- configuration file -----------------------------------------------------

# ask_host CURRENT - asks for the listening address (any IP address of the
# machine, 0.0.0.0 or :: for all of them). The choice is the user's: an
# address that is not local only gets one line of information.
ask_host() {
    local current="$1" checked
    while true; do
        ask HOST "Adresse d'écoute" "${current:-$DEFAULT_HOST}"
        if checked="$(python3 -I -c '
import ipaddress, sys
address = ipaddress.ip_address(sys.argv[1])
print(address, "local" if address.is_loopback else "network")' "$HOST" 2>/dev/null)"; then
            HOST="${checked% *}"
            if [[ ${checked#* } == network ]]; then
                ev_err ERR.ALERTE operation=ask_host detail="hors boucle locale : API en HTTP non chiffré, clé de lecture en clair sur le réseau"
            fi
            break
        fi
        ev_err ERR.USAGE commande=adresse attendu="IPv4 ou IPv6 (0.0.0.0 ou :: pour toutes)"
    done
}

# ask_port CURRENT - asks for a TCP port until a valid one is given.
ask_port() {
    local current="$1"
    while true; do
        ask PORT "Port d'écoute" "${current:-$DEFAULT_PORT}"
        [[ $PORT =~ ^[0-9]+$ ]] && ((PORT >= 1024 && PORT <= 65535)) && break
        ev_err ERR.USAGE commande=port attendu="1024 à 65535 (le service, sans privilège, ne peut pas ouvrir un port inférieur)"
    done
}

# ask_relays CURRENT - asks for the relay list; Enter keeps the proposal.
ask_relays() {
    local current="$1" relay ok
    while true; do
        ask RELAYS "Relais Nostr (espaces ou virgules ; une saisie remplace la liste)" "${current:-$DEFAULT_RELAYS}"
        RELAYS="$(printf '%s' "$RELAYS" | tr ',' ' ' | tr -s ' ' | sed 's/^ //;s/ $//')"
        ok=1
        for relay in $RELAYS; do
            valid_relay "$relay" || { ev_err ERR.USAGE commande=relais attendu="wss://hôte : $relay"; ok=0; }
        done
        [[ $ok -eq 1 && -n $RELAYS ]] && break
    done
}

# write_config KEY - writes the configuration file from HOST, PORT and
# RELAYS (0640 root:vercinggtorix). Without HOST, the address already in
# the file is kept.
write_config() {
    local key="$1" item admin_hash host="${HOST:-}"
    if [[ -z $host ]]; then host="$(listen_host)"; fi
    install -d -m 0750 -o root -g "$SVC_USER" "$CONF_DIR"
    admin_hash="$(admin_key_hash)"
    (
        umask 027
        {
            printf '# VercinGGtoriX configuration (read by vcggtx), written by vercinggtorix.sh %s.\n' "$VERSION"
            printf '# Change it with: ./vercinggtorix.sh config\n'
            printf 'server:\n'
            printf '  # Listening address, chosen at installation or with "config".\n'
            printf '  # The API is plain HTTP: outside the loopback address, the key\n'
            printf '  # below travels unencrypted.\n'
            printf '  host: %s\n' "$host"
            printf '  port: %s\n' "$PORT"
            printf '  # Read key: search and statistics only.\n'
            printf '  api_key: %s\n' "$key"
            printf '  # SHA-256 of the administration key kept in %s (root only).\n' "$ADMIN_KEY_FILE"
            printf '  admin_key_sha256: %s\n' "$admin_hash"
            printf 'database:\n'
            printf '  path: %s\n' "$DB"
            printf '  # Security database: sanctions, decisions, traces, quarantine, learning.\n'
            printf '  security_path: %s\n' "$SEC_DB"
            printf 'enrichment:\n'
            printf '  # No request to third-party metadata services (TMDB, OMDB).\n'
            printf '  enabled: false\n'
            printf 'nostr:\n'
            printf '  relays:\n'
            for item in $RELAYS; do
                printf '    - url: "%s"\n      name: "%s"\n      preset: public\n      enabled: true\n' \
                    "$item" "${item#*://}"
            done
        } > "$CONF.new"
    )
    chown root:"$SVC_USER" "$CONF.new"
    mv "$CONF.new" "$CONF"
}

# sync_relays - makes the relay table of the database match RELAYS.
# The service copies the relays of the configuration file into its database
# only once, at first start; later changes must go through the API.
sync_relays() {
    VCGGTX_WANTED="$RELAYS" VCGGTX_CURRENT="$(api GET /api/relays/)" python3 - <<'PY' | while read -r action arg; do
import json, os
wanted = os.environ["VCGGTX_WANTED"].split()
current = json.loads(os.environ["VCGGTX_CURRENT"] or "[]") or []
urls = {relay["url"]: relay for relay in current}
for url, relay in urls.items():
    if relay.get("preset") == "candidate":
        # A relay the discovery reads as a candidate is left alone, unless it now belongs to the catalogue:
        # it is then recorded again as a relay of the catalogue.
        if url in wanted:
            print("DELETE", relay["id"])
            print("POST", url)
        continue
    if url not in wanted:
        print("DELETE", relay["id"])
for url in wanted:
    if url not in urls:
        print("POST", url)
PY
        case "$action" in
            DELETE) api DELETE "/api/relays/$arg" >/dev/null ;;
            POST)   api POST /api/relays/ \
                        "{\"url\":\"$arg\",\"name\":\"${arg#*://}\",\"preset\":\"public\",\"enabled\":true}" >/dev/null ;;
        esac
    done
}

# apply_relays - writes RELAYS to the configuration and the database, then
# restarts the service so that it uses exactly that list.
apply_relays() {
    PORT="$(conf_get port)"
    write_config "$(conf_get api_key)"
    restart_service
    sync_relays
    restart_service
    step service redémarrage OK "reconnexion aux relais"
    wait_relays
}

# new_known_relays - prints the relays of the list of the script that this
# installation has never been given.
new_known_relays() {
    local relay configured new=""
    configured="$(conf_relays)"
    for relay in $DEFAULT_RELAYS; do
        [[ " $configured " == *" $relay "* ]] && continue
        grep -qxF -- "$relay" "$MERGED" 2>/dev/null && continue
        new="${new:+$new }$relay"
    done
    printf '%s' "$new"
}

# mark_known_relays - records that every relay of the list of the script
# has been given to this installation.
mark_known_relays() {
    # shellcheck disable=SC2086  # one line per relay
    printf '%s\n' $DEFAULT_RELAYS > "$MERGED"
    chmod 0644 "$MERGED"
}

# --- database maintenance ---------------------------------------------------

# maint_get KEY - reads a setting of the maintenance.
maint_get() {
    [[ -r $MAINT_CONF ]] || return 0
    sed -n "s/^$1=//p" "$MAINT_CONF" | head -n 1
}

# yes_no VALUE - prints a stored yes/no setting in French.
yes_no() { if [[ $1 == yes ]]; then printf 'oui'; else printf 'non'; fi; }

# db_python ARG... - runs the Python program given on standard input as the
# service user, so that no file of the database ever changes owner.
db_python() {
    runuser -u "$SVC_USER" -- env VCGGTX_EVENTS="$(events_dir)" VCGGTX_MODE="$OUTPUT_MODE" python3 -I - "$@"
}

# db_is_legacy - true when the database was written before 0.29.5 (the
# description and the tags of each announcement in their own columns).
db_is_legacy() {
    [[ -f $DB ]] || return 1
    db_python "$DB" <<'PYOLD'
import sqlite3, sys
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
old = db.execute("SELECT 1 FROM pragma_table_info('vcggtx_announcements') WHERE name='description'").fetchone()
db.close()
sys.exit(0 if old else 1)
PYOLD
}

# db_before_filter - true when the catalogue was filled before the filtering
# rules of 0.31.0: what it holds was never checked by the present rules.
# Rule: renew the key filter_NNNNN (here and in internal/database/facets.go)
# in every version that makes the stored catalogue non-conforming.
db_before_filter() {
    [[ -f $DB ]] || return 1
    db_python "$DB" <<'PYFILTER'
import sqlite3, sys
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
try:
    done = db.execute("SELECT 1 FROM vcggtx_facet_state WHERE key='filter_03303'").fetchone()
except sqlite3.Error:
    done = None
db.close()
sys.exit(1 if done else 0)
PYFILTER
}

# service_alphabets - alphabets recorded by the service (0.29.5 and later),
# as a comma-separated list; fails when the service never recorded any.
service_alphabets() {
    db_python "$DB" <<'PYSVCALPHA'
import sqlite3, sys
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
try:
    if not db.execute("SELECT 1 FROM vcggtx_facet_state WHERE key='alphabets_0295'").fetchone():
        sys.exit(1)
    print(",".join(name for (name,) in db.execute("SELECT name FROM vcggtx_alphabets ORDER BY name")))
except sqlite3.Error:
    sys.exit(1)
PYSVCALPHA
}

# root_settings_cleanup - since 0.29.3 the interface runs as the interface
# user, whose settings were copied from those of root; the original was kept
# in /root and is no longer read, although it may hold secrets (session key,
# API keys). Proposes to remove it, only when the interface user has its own
# settings.
root_settings_cleanup() {
    local user="" home="" old="/root/.config/$NAME"
    [[ -d $old && ! -L $old ]] || return 0
    if [[ -s $UI_USER_FILE ]]; then IFS= read -r user < "$UI_USER_FILE"; fi
    [[ $user =~ ^[a-z_][a-z0-9_-]{0,31}$ && $user != root ]] || return 0
    home="$(getent passwd "$user" | cut -d: -f6)"
    [[ -n $home && $home != /root && -f $home/.config/$NAME/publication.json ]] || return 0
    plan ancienne-copie RISQUE-SECRETS "$old : copie non lue (l'interface utilise $home/.config/$NAME), peut contenir des secrets"
    if confirm "Supprimer $old ? (irréversible ; les réglages de « $user » ne sont pas touchés)" o; then
        rm -rf -- "${old:?}"
        step ancienne-copie suppression OK "$old"
    else
        step ancienne-copie suppression IGNORE "$old"
    fi
}

# ui_alphabets - alphabets selected in the interface, as a comma-separated
# list: publication.json of the interface user, or of root for an installation
# older than 0.29.3. Latin when nothing was chosen yet.
ui_alphabets() {
    local user="" home="" file
    if [[ -s $UI_USER_FILE ]]; then IFS= read -r user < "$UI_USER_FILE"; fi
    if [[ $user =~ ^[a-z_][a-z0-9_-]{0,31}$ ]]; then home="$(getent passwd "$user" | cut -d: -f6)"; fi
    for home in "$home" /root; do
        file="$home/.config/$NAME/publication.json"
        if [[ -z $home || ! -f $file || -L $file ]]; then continue; fi
        python3 -I - "$file" <<'PYALPHA' && return 0
import json, sys
CHOICES = ("Latin","Cyrillique","Grec","Arabe","Hébreu","Han","Japonais","Coréen","Devanagari","Thaï","Autres")
try:
    with open(sys.argv[1], encoding="utf-8") as source:
        cfg = json.loads(source.read(1 << 20))
    names = cfg.get("alphabets", ["Latin"] if cfg.get("latin_only", True) else list(CHOICES))
    if not isinstance(names, list) or any(n not in CHOICES for n in names):
        raise ValueError
except Exception:
    sys.exit(1)
print(",".join(n for n in CHOICES if n in names))
PYALPHA
    done
    printf 'Latin\n'
}

# relays_fresh_needed - true when the relays of this installation were not yet put back on the
# defaults (0.33.4: a fresh product starts from the defaults, with no discovered relay).
relays_fresh_needed() {
    [[ -f $DB ]] || return 1
    db_python "$DB" <<'PYFRESHQ'
import sqlite3, sys
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
try:
    done = db.execute("SELECT 1 FROM vcggtx_facet_state WHERE key='fresh_03304'").fetchone()
except sqlite3.Error:
    done = None
db.close()
sys.exit(1 if done else 0)
PYFRESHQ
}

# relays_fresh_mark - leaves the mark of the reset on a new installation: it starts from the defaults
# already, so no later update puts its relays back on them.
relays_fresh_mark() {
    db_python "$DB" <<'PYMARK'
import sqlite3, sys
db = sqlite3.connect(sys.argv[1], timeout=60)
db.execute("CREATE TABLE IF NOT EXISTS vcggtx_facet_state(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
db.execute("INSERT OR REPLACE INTO vcggtx_facet_state VALUES('fresh_03304','1')")
db.commit()
PYMARK
}

# relays_fresh_reset - service stopped. Relays back to the defaults of the script (configuration and
# database), discovery base and its journals emptied, a mark left so that it is done once.
relays_fresh_reset() {
    db_python "$DB" <<'PYFRESH'
import sqlite3, sys
db = sqlite3.connect(sys.argv[1], timeout=60)
db.execute("BEGIN IMMEDIATE")
names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
for name in sorted(n for n in names if n.startswith("vcggtx_disc_")):
    db.execute(f"DROP TABLE {name}")
if "relays" in names:
    db.execute("DELETE FROM relays")
db.execute("CREATE TABLE IF NOT EXISTS vcggtx_facet_state(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
db.execute("INSERT OR REPLACE INTO vcggtx_facet_state VALUES('fresh_03304','1')")
db.commit()
PYFRESH
    find "${DATA_DIR:?}" -maxdepth 1 -type f -name 'relay-*' -delete
    PORT="$(conf_get port)"
    RELAYS="$DEFAULT_RELAYS"
    write_config "$(conf_get api_key)"
    mark_known_relays
}

# db_has_security_tables - true when the catalogue still holds the security tables of 0.33.6 and before:
# the service refuses it (ErrLegacyCatalogue) and the test migration starts from new files (db fresh).
db_has_security_tables() {
    [[ -f $DB ]] || return 1
    db_python "$DB" <<'PYSECT'
import sqlite3, sys
# Same list as securityTables (internal/database/securitydb.go).
SECURITY = {"vcggtx_banned_authors", "vcggtx_banned_hashes", "vcggtx_excluded_events", "vcggtx_moderation",
            "vcggtx_moderation_members", "vcggtx_refusals", "vcggtx_counters", "vcggtx_oversize", "vcggtx_bayes",
            "vcggtx_bayes_check", "vcggtx_security_titles", "vcggtx_security_exceptions", "vcggtx_reject_exceptions"}
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
names = {r[0] for r in db.execute("SELECT name FROM main.sqlite_master WHERE type='table'")}
db.close()
sys.exit(0 if names & SECURITY else 1)
PYSECT
}

# db_fresh_files DIR ALPHABETS - with the service stopped, copy settings, identities and
# preferences of the installation (alphabets, retention, policy of the rejections, marks of the relays and
# alphabets already set), and a new security database with the schema of this version and the initial state
# of its model. Neither the catalogue, nor the quarantine, the sanctions, the laissez-passer, the statistics
# or the learning are taken. The old files are only read, never changed. Both new files get the owner and
# the mode of the old catalogue. ALPHABETS serves only when the old file has no table of alphabets.
db_fresh_files() {
    db_python "$DB" "$1" "${2-Latin}" <<'PYFRESHDB'
import os, sqlite3, sys
sys.path.insert(0, os.environ["VCGGTX_EVENTS"])
sys.path.insert(0, os.path.dirname(os.environ["VCGGTX_EVENTS"]))
import events
from vercinggtorix_core import security
old_path, folder, alphabets = sys.argv[1:4]
catalogue, secure = os.path.join(folder, "vercinggtorix.db"), os.path.join(folder, "security.sqlite3")
# The configured relays are those of the configuration file, written again with the new paths; the table
# of the old catalogue also holds discovered relays, not taken (as since 0.33.4).
KEPT = ("settings", "identities", "vcggtx_alphabets", "vcggtx_retention", "vcggtx_reject_policy")
MARKS = ("fresh_03304", "alphabets_0295")
def fail(cause):
    events.emit([("ERR.ECHEC", {"operation": "db-fresh", "cause": cause})], os.environ["VCGGTX_MODE"])
    sys.exit(1)
for path in (catalogue, secure):
    if os.path.lexists(path):
        fail(f"{path} existe déjà : rien n'a été modifié")
mode = os.stat(old_path).st_mode & 0o777
old = sqlite3.connect(f"file:{old_path}?mode=ro", uri=True, timeout=60)
schema = dict(old.execute("SELECT name,sql FROM main.sqlite_master WHERE type='table'"))
kept = {t: old.execute(f"SELECT COUNT(*) FROM main.{t}").fetchone()[0] for t in KEPT if t in schema}
left = sorted(t for t in schema if t not in kept and not t.startswith("sqlite_"))
indexes = [sql for (sql,) in old.execute("SELECT sql FROM main.sqlite_master WHERE type='index' AND sql IS NOT NULL AND tbl_name IN (%s)" % ",".join("?" * len(kept)), tuple(kept))]
marks = old.execute("SELECT key,value FROM main.vcggtx_facet_state WHERE key IN (%s)" % ",".join("?" * len(MARKS)), MARKS).fetchall() if "vcggtx_facet_state" in schema else []
old.close()
made = []
try:
    for path in (catalogue, secure):
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, mode))
        made.append(path)
    from pathlib import Path
    db = sqlite3.connect(Path(catalogue).resolve().as_uri(), uri=True, isolation_level=None)
    db.execute("ATTACH DATABASE ? AS old", (Path(old_path).resolve().as_uri() + "?mode=ro",))
    db.execute("BEGIN")
    for table in kept:
        db.execute(schema[table])
        db.execute(f"INSERT INTO main.{table} SELECT * FROM old.{table}")
    for sql in indexes:
        db.execute(sql)
    db.execute("CREATE TABLE IF NOT EXISTS vcggtx_alphabets(name TEXT PRIMARY KEY NOT NULL) WITHOUT ROWID")
    if "vcggtx_alphabets" not in kept:
        db.executemany("INSERT OR IGNORE INTO vcggtx_alphabets VALUES(?)", ((n,) for n in alphabets.split(",") if n))
    db.execute("CREATE TABLE IF NOT EXISTS vcggtx_facet_state(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
    db.executemany("INSERT OR REPLACE INTO vcggtx_facet_state VALUES(?,?)", marks)
    # The alphabets are set: the service must not add Latin by itself.
    db.execute("INSERT OR IGNORE INTO vcggtx_facet_state VALUES('alphabets_0295','1')")
    db.execute("COMMIT")
    db.execute("DETACH DATABASE old")
    copied = {t: db.execute(f"SELECT COUNT(*) FROM main.{t}").fetchone()[0] for t in kept}
    if copied != kept or db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise RuntimeError("copie des réglages incomplète")
    db.close()
    security.create(secure)
    for path in (catalogue, secure):
        fd = os.open(path, os.O_RDONLY)
        os.fsync(fd)
        os.close(fd)
except Exception as exc:
    for path in made:
        for suffix in ("", "-wal", "-shm", "-journal"):
            try: os.unlink(path + suffix)
            except FileNotFoundError: pass
    fail(f"nouvelles bases non créées ({exc}) ; anciennes bases inchangées")
events.emit([
    ("OP.ETAPE", {"operation": "db-fresh", "etape": "repris", "etat": "OK", "detail": ", ".join(f"{t} {n}" for t, n in kept.items()) or "rien"}),
    ("OP.ETAPE", {"operation": "db-fresh", "etape": "non-repris", "etat": "OK", "detail": f"{len(left)} tables de l'ancienne base (catalogue, quarantaine, sanctions, statistiques, apprentissage…)"}),
], os.environ["VCGGTX_MODE"])
PYFRESHDB
}

# db_fresh_check - verifies, before the service starts, that the security database is the one of a first
# installation of this version: initial state of the model, no example, no sanction, no decision, no
# laissez-passer, no learning, empty quarantine. Read only.
db_fresh_check() {
    db_python "$SEC_DB" <<'PYFRESHCHK'
import os, sqlite3, sys
sys.path.insert(0, os.environ["VCGGTX_EVENTS"])
sys.path.insert(0, os.path.dirname(os.environ["VCGGTX_EVENTS"]))
import events
from vercinggtorix_core.security import INITIAL_MODEL_STATE
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
EMPTY = ("vcggtx_bayes", "vcggtx_bayes_check", "vcggtx_learning", "vcggtx_banned_authors", "vcggtx_banned_hashes",
         "vcggtx_excluded_events", "vcggtx_moderation", "vcggtx_decisions", "vcggtx_derogations", "vcggtx_quarantine",
         "vcggtx_passages", "vcggtx_refusals")
problems = [t for t in EMPTY if db.execute(f"SELECT EXISTS(SELECT 1 FROM {t})").fetchone()[0]]
# The schema seeds its counters at zero.
if db.execute("SELECT EXISTS(SELECT 1 FROM vcggtx_counters WHERE value<>0)").fetchone()[0]:
    problems.append("vcggtx_counters")
state = db.execute("SELECT value FROM vcggtx_security_meta WHERE key='model_initial'").fetchone()
db.close()
if state is None or state[0] != INITIAL_MODEL_STATE:
    problems.append("état initial du modèle")
if problems:
    events.emit([("ERR.ECHEC", {"operation": "db-fresh", "cause": "base de sécurité non vierge : " + ", ".join(problems)})], os.environ["VCGGTX_MODE"])
    sys.exit(1)
events.emit([("OP.ETAPE", {"operation": "db-fresh", "etape": "modele", "etat": "OK", "detail": f"première installation : {INITIAL_MODEL_STATE}"})], os.environ["VCGGTX_MODE"])
PYFRESHCHK
}

# db_fresh_run - service stopped, root. Creates the new test files in a dated directory of DATA_DIR, verifies the
# security database, then points the configuration to them. The old files stay where they are, unchanged.
db_fresh_run() {
    local folder old_db="$DB" old_sec="$SEC_DB" alphabets="${1-Latin}"
    folder="$DATA_DIR/test-$(date -u +%Y%m%d-%H%M%S)"
    install -d -m 0750 -o "$SVC_USER" -g "$SVC_USER" "$folder"
    db_fresh_files "$folder" "$alphabets" || return 1
    DB="$folder/$NAME.db"
    SEC_DB="$folder/security.sqlite3"
    if ! db_fresh_check; then
        DB="$old_db"; SEC_DB="$old_sec"
        return 1
    fi
    PORT="$(conf_get port)"
    RELAYS="$(conf_relays)"
    write_config "$(conf_get api_key)"
    step db-fresh configuration OK "$DB ; $SEC_DB"
    step db-fresh anciennes-bases OK "conservées, plus lues : $old_db${old_sec:+ ; $old_sec}"
}

# db fresh : test migration on new, empty databases, with confirmation.
cmd_db_fresh() {
    need_root
    need_installed
    plan db-fresh nouvelles-bases "$DATA_DIR/test-AAAAMMJJ-HHMMSS/ ($NAME.db, security.sqlite3)"
    plan db-fresh repris "réglages, identités, relais configurés (fichier de configuration), alphabets, rétention, politique des rejets"
    plan db-fresh NON-REPRIS "catalogue, quarantaine, sanctions, laissez-passer, statistiques, seuils, apprentissage"
    plan db-fresh modele "filtre bayésien à l'état de première installation (vérifié avant le démarrage)"
    plan db-fresh conserves "anciennes bases inchangées : $DB ; clés, brouillons, préférences de l'interface intacts"
    plan db-fresh service "arrêté puis redémarré ; relecture des relais avec les règles de cette version"
    confirm "Créer les nouvelles bases de test ?" n || { result db-fresh ABANDON; return 0; }
    systemctl stop "$SERVICE"
    db_fresh_run "$(service_alphabets || ui_alphabets)" || { systemctl start "$SERVICE" || true; die "migration de test annulée ; configuration et anciennes bases inchangées."; }
    restart_service
    result db-fresh OK "$DB"
}

# check_db - checks the integrity of the database; the service may run.
check_db() {
    db_python "$DB" <<'PY'
import os, sys
sys.path.insert(0, os.environ["VCGGTX_EVENTS"])
import events
def fail(operation, cause):
    events.emit([("ERR.ECHEC", {"operation": operation, "cause": cause})], os.environ["VCGGTX_MODE"])
    sys.exit(1)
import sqlite3
connection = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
result = [row[0] for row in connection.execute("PRAGMA integrity_check")]
if result != ["ok"]:
    fail("integrite", "base-endommagee:" + ";".join(result[:5]))
PY
    step integrite base OK
}

# backup_dir_ready DIR - makes sure DIR can receive backups without changing
# anything that already exists: a new directory is created for root only
# (0700); an existing one must belong to root and is left as it is.
backup_dir_ready() {
    local dir="$1"
    if [[ -L $dir ]]; then die "$dir est un lien symbolique : indiquer le dossier réel."; fi
    if [[ -e $dir ]]; then
        [[ -d $dir ]] || die "$dir n'est pas un dossier."
        [[ $(stat -c %U "$dir") == root ]] \
            || die "$dir n'appartient pas à root : choisir un autre dossier (droits et propriétaire d'un dossier existant ne sont jamais modifiés)."
    else
        install -d -m 0700 -o root -g root "$dir" || die "impossible de créer $dir."
    fi
}

# backup_db DIR - copies the database to DIR/vercinggtorix.db while the service
# runs. The database is checked first, and the previous backup is only
# replaced by a complete and sound copy. The service account reads the
# database and writes the copy in its own directory; root then moves it to
# DIR (root only, 0600): the account that talks to the network cannot alter
# the backups.
backup_db() {
    local dir="$1" staging="$DATA_DIR/.backup-$NAME.db"
    backup_dir_ready "$dir"
    if (( $(df --output=avail -B1 "$dir" | tail -n 1) < $(stat -c %s "$DB") * 11 / 10 )); then
        die "espace libre insuffisant dans $dir pour la sauvegarde."
    fi
    rm -f -- "${staging:?}" "${staging:?}.new"
    backup_stage "$staging" || { rm -f -- "${staging:?}" "${staging:?}.new"; return 1; }
    if install -m 0600 -o root -g root "$staging" "$dir/$NAME.db.new" \
        && mv -f "$dir/$NAME.db.new" "$dir/$NAME.db"; then
        rm -f -- "${staging:?}"
    else
        rm -f -- "${staging:?}" "${dir:?}/${NAME:?}.db.new"
        die "sauvegarde non écrite dans $dir (précédente conservée)."
    fi
    # The security database (sanctions, decisions, quarantine, learning) goes with the catalogue.
    if [[ -f $SEC_DB ]]; then
        staging="$DATA_DIR/.backup-security.sqlite3"
        rm -f -- "${staging:?}" "${staging:?}.new"
        backup_stage "$staging" "$SEC_DB" || { rm -f -- "${staging:?}" "${staging:?}.new"; return 1; }
        if install -m 0600 -o root -g root "$staging" "$dir/security.sqlite3.new" \
            && mv -f "$dir/security.sqlite3.new" "$dir/security.sqlite3"; then
            rm -f -- "${staging:?}"
        else
            rm -f -- "${staging:?}" "${dir:?}/security.sqlite3.new"
            die "sauvegarde de la base de sécurité non écrite dans $dir (précédente conservée)."
        fi
        step backup securite OK "$dir/security.sqlite3"
    fi
    result backup OK "$dir/$NAME.db · $(( $(stat -c %s "$dir/$NAME.db") / 1048576 )) Mio · root 0600"
}

# backup_stage FILE [SOURCE] - checked copy of a database (the catalogue by default), written by the
# service account.
backup_stage() {
    db_python "${2:-$DB}" "$1" <<'PY'
import os, sys
sys.path.insert(0, os.environ["VCGGTX_EVENTS"])
import events
def fail(operation, cause):
    events.emit([("ERR.ECHEC", {"operation": operation, "cause": cause})], os.environ["VCGGTX_MODE"])
    sys.exit(1)
import shutil, sqlite3
source, target = sys.argv[1], sys.argv[2]
temporary = target + ".new"
try:
    if shutil.disk_usage(os.path.dirname(target)).free < os.path.getsize(source) * 1.1:
        fail("sauvegarde", "espace-insuffisant")
    connection = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    result = [row[0] for row in connection.execute("PRAGMA integrity_check")]
    if result != ["ok"]:
        fail("sauvegarde", "base-endommagee:" + ";".join(result[:5]))
    if os.path.exists(temporary):
        os.remove(temporary)
    copy = sqlite3.connect(temporary)
    os.chmod(temporary, 0o600)
    connection.backup(copy)
    if [row[0] for row in copy.execute("PRAGMA quick_check")] != ["ok"]:
        fail("sauvegarde", "copie-incorrecte")
    copy.close()
    os.replace(temporary, target)
except (OSError, sqlite3.Error) as error:
    fail("sauvegarde", f"impossible:{error}")
PY
}

# backup_dirs_migrate - backup directories created by earlier versions
# belong to the service account: hand them over to root. Only a directory
# that holds nothing but backups of this program is touched.
backup_dirs_migrate() {
    local dir entry foreign seen=""
    for dir in "$(maint_get BACKUP_DIR)" "$DEFAULT_BACKUP_DIR"; do
        [[ $dir == /* && -d $dir && ! -L $dir ]] || continue
        # The configured directory is often the default one: handle it once.
        if [[ $dir == "$seen" ]]; then continue; fi
        seen="$dir"
        [[ $(stat -c %U "$dir") == "$SVC_USER" ]] || continue
        foreign=""
        for entry in "$dir"/* "$dir"/.[!.]*; do
            [[ -e $entry || -L $entry ]] || continue
            if [[ -L $entry || ! -f $entry || ! ${entry##*/} =~ ^($NAME|(catalogue|moderation)-[0-9]{8}-[0-9]{6}-[0-9]+)\.db(\.new)?$ ]]; then
                foreign="$entry"; break
            fi
        done
        if [[ -n $foreign ]]; then
            warn "$dir contient autre chose que des sauvegardes ($foreign) : laissé tel quel ; choisir un autre dossier (./vercinggtorix.sh schedule)."
            continue
        fi
        for entry in "$dir"/*.db "$dir"/*.db.new; do
            if [[ -f $entry && ! -L $entry ]]; then chown root:root "$entry"; chmod 0600 "$entry"; fi
        done
        chown root:root "$dir"
        chmod 0700 "$dir"
        step sauvegardes droits OK "$dir réservé à root"
    done
}

# maint_set KEY VALUE - writes one setting of maintenance.conf.
maint_set() {
    local tmp="$MAINT_CONF.new"
    { if [[ -r $MAINT_CONF ]]; then grep -v "^$1=" "$MAINT_CONF" || true; fi; printf '%s=%s\n' "$1" "$2"; } > "$tmp"
    chmod 0644 "$tmp"
    mv -f "$tmp" "$MAINT_CONF"
}

# backup_keep_config - asks how many timestamped backups the interface keeps.
backup_keep_config() {
    local keep current
    current="$(maint_get KEEP_BACKUPS)"
    [[ $current =~ ^[0-9]+$ ]] || current="$DEFAULT_KEEP_BACKUPS"
    while true; do
        ask keep "Sauvegardes horodatées conservées dans $DEFAULT_BACKUP_DIR (0 = toutes)" "$current"
        [[ $keep =~ ^[0-9]{1,3}$ ]] && break
        ev_err ERR.USAGE commande=backup-keep attendu=entier
    done
    maint_set KEEP_BACKUPS "$keep"
}

# compact_db - stops the service, compacts the database and the search
# index, then starts the service again whatever happened.
compact_db() {
    local status=0 sizes
    systemctl stop "$SERVICE"
    sizes="$(db_python "$DB" <<'PY'
import os, sys
sys.path.insert(0, os.environ["VCGGTX_EVENTS"])
import events
def fail(operation, cause):
    events.emit([("ERR.ECHEC", {"operation": operation, "cause": cause})], os.environ["VCGGTX_MODE"])
    sys.exit(1)
import shutil, sqlite3
path = sys.argv[1]
before = os.path.getsize(path)
try:
    if shutil.disk_usage(os.path.dirname(path)).free < before * 1.1:
        fail("compactage", "espace-insuffisant")
    connection = sqlite3.connect(path)
    connection.execute("INSERT INTO torrents_fts(torrents_fts) VALUES('optimize')")
    connection.commit()
    connection.execute("VACUUM")
    connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    connection.close()
except (OSError, sqlite3.Error) as error:
    fail("compactage", f"impossible:{error}")
print(f"{before // 1048576} Mio -> {os.path.getsize(path) // 1048576} Mio")
PY
)" || status=$?
    systemctl start "$SERVICE"
    wait_api || { step compactage service ECHEC "journalctl -u $SERVICE -n 50"; return 1; }
    if [[ $status -eq 0 ]]; then step compactage base OK "$sizes"; fi
    return "$status"
}

# backup : copies the database while the service runs.
cmd_backup() {
    need_root
    need_installed
    local dir
    ask dir "Dossier de sauvegarde" \
        "$(maint_get BACKUP_DIR || true)"
    [[ $dir == /* ]] || die "indiquer un chemin absolu."
    plan backup copie "$dir/$NAME.db"
    confirm "Sauvegarder (remplace la précédente) ?" n || { result backup ABANDON; return 0; }
    backup_db "$dir"
}

# Prints the security counters read from the database (read only).
security_report() {
    [[ -f $SEC_DB ]] || return 3
    db_python "$DB" "$SEC_DB" <<'PYSEC'
import os,sqlite3,sys
from pathlib import Path
# Verdict at the entry (0.33.7): every stored announcement was judged before it was stored; nothing waits for
# a judgement. The quarantine and the motifs are in the security database.
with sqlite3.connect(Path(sys.argv[1]).resolve().as_uri()+"?mode=ro",uri=True,timeout=10) as db:
    db.execute("ATTACH DATABASE ? AS sec",(Path(sys.argv[2]).resolve().as_uri()+"?mode=ro",))
    db.execute("BEGIN")
    if not db.execute("SELECT 1 FROM sec.sqlite_master WHERE name='vcggtx_quarantine'").fetchone():
        sys.exit(3)
    total=db.execute("SELECT count(*) FROM torrents").fetchone()[0] if db.execute("SELECT 1 FROM main.sqlite_master WHERE name='torrents'").fetchone() else 0
    held=db.execute("SELECT count(*) FROM sec.vcggtx_quarantine WHERE state='attente'").fetchone()[0]
    groups=db.execute("""SELECT m.reason,count(DISTINCT q.event_id) FROM sec.vcggtx_quarantine q JOIN sec.vcggtx_motifs m ON m.passage_id=q.passage_id
        WHERE q.state='attente' AND m.effect IN ('quarantaine','indice') GROUP BY m.reason ORDER BY 2 DESC""").fetchall()
    sys.path.insert(0, os.environ["VCGGTX_EVENTS"])
    import events
    out = [("SECURITE.BILAN", {"catalogue": total, "controles": total + held, "conformes": total, "suspects": held,
                               "non_controles": 0, "file": 0, "complet": "oui"})]
    for reason, count in groups:
        out.append(("SECURITE.MOTIF", {"motif": "".join(c if c.isprintable() else repr(c)[1:-1] for c in reason), "nombre": count}))
    events.emit(out, os.environ["VCGGTX_MODE"])
PYSEC
}

# unprivileged CMD… - runs a check without root rights when root launches it.
unprivileged() {
    if [[ $EUID -eq 0 ]]; then
        runuser -u nobody -- "$@"
    else
        "$@"
    fi
}

# cmd_selftest - automatic check of the filters, nothing to do by hand. The
# service binary gives its attack corpus to the real filtering chain on a
# temporary database; the interface cleans its own corpus. Neither the real
# database nor the network is touched, and nothing is left behind.
cmd_selftest() {
    local bin="$BIN" tui="$TUI" failed=0 engine=ECHEC output=ECHEC rc work
    # The files of this package first: they are the ones about to be installed.
    if [[ -x $HERE/$BIN_NAME ]]; then bin="$HERE/$BIN_NAME"; fi
    if [[ -f $HERE/$TUI_NAME ]]; then tui="$HERE/$TUI_NAME"; fi
    # Copies in a temporary directory that an unprivileged account can read
    # (the package may be under /root); removed at the end.
    work="$(mktemp -d)"
    if [[ ! -x $bin ]]; then
        step selftest moteur ECHEC "binaire absent : $bin"
        failed=1
    elif ! grep -aq 'vcggtx-selftest-' "$bin"; then
        # A binary older than 0.29.9 would start a second service instead.
        step selftest moteur ECHEC "binaire antérieur à la 0.29.9"
        failed=1
    else
        cp -- "$bin" "$work/$BIN_NAME"
        chmod -R a+rX "$work"
        if unprivileged env VCGGTX_OUTPUT="$OUTPUT_MODE" "$work/$BIN_NAME" selftest; then engine=OK; else failed=1; fi
    fi
    # The interface test reads the interface and its packages (vcgtest.py): those of this package, else the
    # installed ones. Python runs isolated (-I): it imports only from the copies, which the test puts first.
    local core="$HERE" core_dir
    if [[ ! -f $HERE/vercinggtorix_core/__init__.py ]]; then core="$LIB_DIR"; fi
    if [[ ! -f $tui || ! -f $HERE/test_description.py || ! -f $HERE/vcgtest.py || ! -f $core/vercinggtorix_core/__init__.py ]]; then
        step selftest interface ECHEC "interface, paquets ou corpus absents"
        failed=1
    else
        cp -- "$HERE/test_description.py" "$HERE/vcgtest.py" "$work/"
        cp -- "$tui" "$work/$TUI_NAME"
        for core_dir in "${CORE_DIRS[@]}"; do
            [[ -d $core/$core_dir ]] && cp -R -- "$core/$core_dir" "$work/$core_dir"
        done
        find "$work" -name __pycache__ -prune -exec rm -rf -- {} +
        chmod -R a+rX "$work"
        rc=0
        local py=python3
        if [[ -x $VPY ]]; then py="$VPY"; fi
        unprivileged "$py" -I -B "$work/test_description.py" "$work/$TUI_NAME" --strict || rc=$?
        case "$rc" in
            0) output=OK ;;
            3) output="ECHEC"; failed=1 ;;
            *) failed=1 ;;
        esac
    fi
    rm -rf -- "${work:?}"
    step selftest moteur "${engine%% *}"
    step selftest interface "${output%% *}"
    if [[ $failed -ne 0 ]]; then
        result selftest ECHEC
        return 1
    fi
    result selftest OK
}

# cmd_audit - read only. Gives every announcement kept in the database to
# the present rules again and reports, rule by rule, what they would refuse.
cmd_audit() {
    need_root
    [[ -x $BIN ]] || die "service non installé."
    [[ -f $DB ]] || die "base absente : $DB"
    step audit lecture OK "$DB ; lecture seule"
    runuser -u "$SVC_USER" -- "$BIN" audit "$DB"
}

# security status : current report, nothing modified.
cmd_security_status() {
    need_root
    need_installed
    local service=actif api_state=disponible status=0
    security_report || die_need moteur-securite
    systemctl is-active --quiet "$SERVICE" || service=inactif
    api GET /api/setup/status >/dev/null 2>&1 || { api_state=indisponible; status=1; }
    ev SECURITE.SERVICE service="$service" api="$api_state" | ev_render
    return "$status"
}

# security maintain : shows and reschedules the security check.
cmd_security_maintain() {
    need_root
    need_installed
    cmd_security_status || true
    confirm "Arrêter le service et contrôler tous les titres avant redémarrage ?" n || return 0
    local started=$SECONDS attempt progress
    systemctl stop "$SERVICE"
    step security-maintain arret OK
    if ! db_python "$DB" <<'PYSEC'
import sqlite3,sys
with sqlite3.connect(sys.argv[1],timeout=30) as db:
    db.execute("INSERT OR IGNORE INTO vcggtx_facet_dirty SELECT id FROM torrents")
    import os; sys.path.insert(0, os.environ["VCGGTX_EVENTS"]); import events; events.emit([("OP.ETAPE", {"operation": "contrôle", "etape": "entrées programmées", "etat": "OK", "detail": str(db.execute("SELECT count(*) FROM vcggtx_facet_dirty").fetchone()[0])})], os.environ["VCGGTX_MODE"])
PYSEC
    then systemctl start "$SERVICE"; die "Échec de programmation du contrôle."; fi
    systemctl start "$SERVICE"
    for ((attempt=1; attempt<=900; attempt++)); do
        if api GET /api/setup/status >/dev/null 2>&1; then
            step security-maintain demarrage OK
            cmd_security_status
            step security-maintain duree OK "$((SECONDS-started)) s"
            return 0
        fi
        if (( attempt % 5 == 0 )); then
            if progress=$(db_python "$DB" <<'PYSEC'
import sqlite3,sys
with sqlite3.connect(f"file:{sys.argv[1]}?mode=ro",uri=True,timeout=5) as db:
    db.execute("BEGIN")
    total=db.execute("SELECT count(*) FROM torrents").fetchone()[0]
    pending=db.execute("SELECT count(*) FROM vcggtx_facet_dirty").fetchone()[0]
    done=max(0,total-pending)
    import os; sys.path.insert(0, os.environ["VCGGTX_EVENTS"]); import events; events.emit([("OP.ETAPE", {"operation": "contrôle", "etape": "progression", "etat": "OK", "detail": f"{done:,} / {total:,} ({done*100/max(1,total):.1f} %) ; file {pending:,}".replace(","," ")})], os.environ["VCGGTX_MODE"])
PYSEC
            ); then info "$progress"; else warn "progression indisponible"; fi
        fi
        sleep 1
    done
    security_report || true
    die "Délai dépassé : API indisponible. Consulter journalctl -u $SERVICE -n 50."
}

# db maintain : checks integrity and offers to compact the database.
cmd_maintain() {
    need_root
    need_installed
    check_db
    plan maintain arret-service "recherche indisponible pendant le compactage"
    plan maintain espace-libre "taille de la base"
    plan maintain reparcours "historique des relais au redémarrage"
    plan maintain sauvegarde-prealable "db backup conseillée"
    confirm "Compacter la base ?" n || { result maintain ABANDON; return 0; }
    compact_db
}

# cmd_auto - what the systemd timer runs: no question is asked.
retention_config() {
    need_root
    need_installed
    db_python "$DB" <<'PYRET'
import sqlite3,sys
with sqlite3.connect(f"file:{sys.argv[1]}?mode=ro",uri=True) as db:
    seconds=db.execute("SELECT seconds FROM vcggtx_retention WHERE id=1").fetchone()[0]
    import os; sys.path.insert(0, os.environ["VCGGTX_EVENTS"]); import events; events.emit([("OP.ETAPE", {"operation": "rétention", "etape": "actuelle", "etat": "OK", "detail": "illimitée" if not seconds else f"{seconds//86400} jours"})], os.environ["VCGGTX_MODE"])
PYRET
    local raw seconds
    ask raw "Durée (0 = illimitée, 7d, 6m, 1y ; mois=30 jours, an=365 jours ; garder = inchangé)" "garder"
    [[ $raw == garder ]] && return 0
    if [[ $raw == 0 ]]; then seconds=0
    elif [[ $raw =~ ^([1-9][0-9]{0,3})([dmy])$ ]]; then
        local number=${BASH_REMATCH[1]} unit=${BASH_REMATCH[2]} factor=1
        case "$unit" in m) factor=30;; y) factor=365;; esac
        seconds=$((number*factor*86400))
    else warn "Durée invalide."; return 1; fi
    db_python "$DB" "$seconds" <<'PYRET'
import sqlite3,sys
with sqlite3.connect(f"file:{sys.argv[1]}?mode=ro",uri=True) as db:
    n=int(sys.argv[2])
    count=db.execute("SELECT count(*) FROM torrents t JOIN vcggtx_publications p ON p.id=t.id WHERE ?>0 AND p.last_at>0 AND p.last_at<unixepoch()-?",(n,n)).fetchone()[0]
    import os; sys.path.insert(0, os.environ["VCGGTX_EVENTS"]); import events; events.emit([("OP.ETAPE", {"operation": "rétention", "etape": "expirées", "etat": "OK", "detail": f"{count} ; aucune suppression maintenant"})], os.environ["VCGGTX_MODE"])
PYRET
    confirm "Enregistrer cette politique (purge après sauvegarde lors de l’entretien quotidien) ?" n || return 0
    db_python "$DB" "$seconds" <<'PYRET'
import sqlite3,sys
with sqlite3.connect(sys.argv[1],timeout=30) as db:
    db.execute("UPDATE vcggtx_retention SET seconds=? WHERE id=1",(int(sys.argv[2]),))
import os; sys.path.insert(0, os.environ["VCGGTX_EVENTS"]); import events; events.emit([("OP.ETAPE", {"operation": "rétention", "etape": "enregistrée", "etat": "OK", "detail": "purge après sauvegarde lors de l'entretien quotidien"})], os.environ["VCGGTX_MODE"])
PYRET
}

# Applies the retention policy to old announcements.
retention_purge() {
    db_python "$DB" <<'PYRET'
import sqlite3,sys
with sqlite3.connect(sys.argv[1],timeout=30) as db:
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("BEGIN IMMEDIATE")
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='vcggtx_retention'").fetchone():sys.exit(0)
    seconds=db.execute("SELECT seconds FROM vcggtx_retention WHERE id=1").fetchone()[0]
    if not seconds:
        import os; sys.path.insert(0, os.environ["VCGGTX_EVENTS"]); import events; events.emit([("OP.ETAPE", {"operation": "rétention", "etape": "purge", "etat": "IGNORE", "detail": "illimitée ; aucune purge"})], os.environ["VCGGTX_MODE"]);sys.exit(0)
    db.execute("CREATE TEMP TABLE expired(id INTEGER PRIMARY KEY)")
    db.execute("INSERT INTO expired SELECT t.id FROM torrents t JOIN vcggtx_publications p ON p.id=t.id WHERE p.last_at>0 AND p.last_at<unixepoch()-?",(seconds,))
    count=db.execute("SELECT count(*) FROM expired").fetchone()[0]
    db.execute("DELETE FROM vcggtx_announcements WHERE event_id IN (SELECT nostr_event_id FROM torrent_uploads WHERE torrent_id IN (SELECT id FROM expired))")
    db.execute("DELETE FROM torrent_uploads WHERE torrent_id IN (SELECT id FROM expired)")
    db.execute("DELETE FROM torrents WHERE id IN (SELECT id FROM expired)")
    import os; sys.path.insert(0, os.environ["VCGGTX_EVENTS"]); import events; events.emit([("OP.ETAPE", {"operation": "rétention", "etape": "purge", "etat": "OK", "detail": f"{count} torrents expirés supprimés"})], os.environ["VCGGTX_MODE"])
PYRET
}

# reject_policy_config - limits of the rejection tables. Banned events and
# authors only keep what blocks them; events with a wrong identifier or
# signature keep their identifier, day and reason; quarantined events
# (verified, refused by a security rule) are kept whole to be studied.
reject_policy_config() {
    need_root
    need_installed
    local current relay unverified quarantine
    current="$(db_python "$DB" <<'PYREJ'
import sqlite3,sys
def fence(db, metric, fallback):
    try: row=db.execute("SELECT threshold FROM vcggtx_fences WHERE metric=?",(metric,)).fetchone()
    except sqlite3.OperationalError: row=None
    return int(-(-row[0]//1)) if row and row[0]>0 else fallback
with sqlite3.connect(f"file:{sys.argv[1]}?mode=ro",uri=True) as db:
    try: row=db.execute("SELECT relay_daily,unverified_days,quarantine_days FROM vcggtx_reject_policy WHERE id=1").fetchone()
    except sqlite3.OperationalError: row=None
    print(*(row or (fence(db,"refus_jour",1000),fence(db,"refus_duree",30),0)))
PYREJ
)" || { warn "politique de rejets illisible."; return 1; }
    read -r relay unverified quarantine <<< "$current"
    ask relay "Refus comptés par relais et par jour (0 = sans limite)" "$relay"
    ask unverified "Jours de conservation d'une ligne de refus (0 = sans limite)" "$unverified"
    if ! [[ $relay =~ ^[0-9]{1,7}$ && $unverified =~ ^[0-9]{1,5}$ && $quarantine =~ ^[0-9]{1,5}$ ]]; then
        ev_err ERR.USAGE commande=rejects attendu="deux entiers"
        return 1
    fi
    db_python "$DB" "$relay" "$unverified" "$quarantine" <<'PYREJ'
import sqlite3,sys
with sqlite3.connect(sys.argv[1],timeout=30) as db:
    db.execute("CREATE TABLE IF NOT EXISTS vcggtx_reject_policy(id INTEGER PRIMARY KEY CHECK(id=1),relay_daily INTEGER NOT NULL CHECK(relay_daily>=0),unverified_days INTEGER NOT NULL CHECK(unverified_days>=0),quarantine_days INTEGER NOT NULL CHECK(quarantine_days>=0))")
    db.execute("INSERT OR REPLACE INTO vcggtx_reject_policy VALUES(1,?,?,?)",tuple(int(v) for v in sys.argv[2:5]))
import os; sys.path.insert(0, os.environ["VCGGTX_EVENTS"]); import events; events.emit([("OP.ETAPE", {"operation": "rejets", "etape": "politique", "etat": "OK", "detail": "purge lors de l'entretien automatique"})], os.environ["VCGGTX_MODE"])
PYREJ
}

# rejects_purge - applies the rejection policy; run by the maintenance timer.
rejects_purge() {
    db_python "$DB" "$SEC_DB" <<'PYREJ'
import os,sqlite3,sys
def fence(db, metric, fallback):
    try: row=db.execute("SELECT threshold FROM vcggtx_fences WHERE metric=?",(metric,)).fetchone()
    except sqlite3.OperationalError: row=None
    return int(-(-row[0]//1)) if row and row[0]>0 else fallback
with sqlite3.connect(sys.argv[1],timeout=30) as db:
    db.execute("BEGIN IMMEDIATE")
    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    # The refusals and the journal of dropped messages are in the security database.
    if os.path.isfile(sys.argv[2]):
        db.execute("ATTACH DATABASE ? AS sec",(sys.argv[2],))
        tables|={r[0] for r in db.execute("SELECT name FROM sec.sqlite_master WHERE type='table'")}
    if "vcggtx_refusals" not in tables:sys.exit(0)
    row=db.execute("SELECT unverified_days FROM vcggtx_reject_policy WHERE id=1").fetchone() if "vcggtx_reject_policy" in tables else None
    days=int((row or (fence(db,"refus_duree",30),))[0])
    lines=0
    if days:
        lines=db.execute("DELETE FROM vcggtx_refusals WHERE last_seen<unixepoch()-?*86400",(days,)).rowcount
    import os; sys.path.insert(0, os.environ["VCGGTX_EVENTS"]); import events; events.emit([("OP.ETAPE", {"operation": "refus", "etape": "purge", "etat": "OK", "detail": f"{lines} lignes expirées supprimées"})], os.environ["VCGGTX_MODE"])
    # The journal of dropped messages follows the same life span.
    if days and "vcggtx_oversize" in tables:
        dropped=db.execute("DELETE FROM vcggtx_oversize WHERE at<unixepoch()-?*86400",(days,)).rowcount
        import os; sys.path.insert(0, os.environ["VCGGTX_EVENTS"]); import events; events.emit([("OP.ETAPE", {"operation": "abandons", "etape": "purge", "etat": "OK", "detail": f"{dropped} lignes expirées supprimées"})], os.environ["VCGGTX_MODE"])
PYREJ
}

# --- statistical filter (0.30) ------------------------------------------------


# FENCE_PY - the adjusted boxplot (Hubert and Vandervieren, 2008), for the
# measure of the thresholds.
FENCE_PY="$(cat <<'PYLIB'
import math

# The medcouple compares every value under the median with every value
# above it: it is computed on at most this many values, taken at regular
# intervals of the sorted series. Under this number of announcements the
# measure has not its full sample: nothing is computed.
SAMPLE = 2000


def quantile(v, q):
    """Quantile of a sorted series, linear interpolation."""
    position = (len(v) - 1) * q
    low = math.floor(position)
    high = min(low + 1, len(v) - 1)
    return v[low] + (v[high] - v[low]) * (position - low)


def medcouple(v):
    """Medcouple of a sorted series (Brys, Hubert and Struyf, 2004), by its
    definition: the median of h(a, b) = ((a - m) - (m - b)) / (a - b) over
    every a >= m >= b, m being the median. For a and b both equal to the
    median, the kernel is the sign rule of the same paper."""
    n = len(v)
    m = (v[(n - 1) // 2] + v[n // 2]) / 2
    high = [x for x in reversed(v) if x >= m]      # decreasing
    low = [x for x in v if x <= m]                 # increasing
    ties = sum(1 for x in high if x == m)
    first_tie = len(high) - ties                   # ties end the decreasing part
    kernel = []
    for i, a in enumerate(high):
        for j, b in enumerate(low):
            if a == b:                             # both are the median
                rank = (i - first_tie) + (j - (len(low) - ties))
                kernel.append(-1.0 if rank < ties - 1 else (0.0 if rank == ties - 1 else 1.0))
            else:
                kernel.append(((a - m) - (m - b)) / (a - b))
    kernel.sort()
    return (kernel[(len(kernel) - 1) // 2] + kernel[len(kernel) // 2]) / 2


def fences(values):
    """Upper fences of the adjusted boxplot (Hubert and Vandervieren, 2008):
    Q3 + 1.5 k IQR and Q3 + 3 k IQR, k = exp(3 MC) for MC >= 0, else
    exp(4 MC). The threshold is the outer fence, nothing else."""
    v = sorted(float(x) for x in values)
    q1, q3 = quantile(v, 0.25), quantile(v, 0.75)
    spread = q3 - q1
    if spread == 0:
        # No dispersion: the fence would be the third quartile itself, and
        # every deviation from a constant would count as exceptional. There
        # is no norm to leave: the quantity cannot be measured.
        return None
    sample = v if len(v) <= SAMPLE else [v[round(i * (len(v) - 1) / (SAMPLE - 1))] for i in range(SAMPLE)]
    mc = medcouple(sample)
    k = math.exp(3 * mc) if mc >= 0 else math.exp(4 * mc)
    inner, outer = q3 + 1.5 * k * spread, q3 + 3 * k * spread
    return inner, outer, sum(1 for x in v if x > outer), len(v), mc
PYLIB
)"

# filter_param NAME DEFAULT - an adjustable value of the filter (« key=value » lines of
# $FILTER_PARAMS_FILE); the default when absent or not a positive integer.
readonly FILTER_PARAMS_FILE="$CONF_DIR/filter-params"
filter_param() {
    local value=""
    if [[ -r $FILTER_PARAMS_FILE ]]; then value="$(sed -n "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*//p" "$FILTER_PARAMS_FILE" | head -n 1 | tr -d '[:space:]')"; fi
    if [[ $value =~ ^[1-9][0-9]{0,8}$ ]]; then printf '%s' "$value"; else printf '%s' "$2"; fi
}

# fence_py - inject the configured minimum sample into the shared Python code.
fence_py() { printf '%s' "${FENCE_PY/SAMPLE = 2000/SAMPLE = $(filter_param min_sample 2000)}"; }

# fences_update [BINARY] - computes the thresholds of the statistical filter
# from the catalogue as it is and records them (table vcggtx_fences). The
# service only compares. BINARY: the vcggtx to measure with (default: the
# installed one). The catalogue is read only; nothing but the thresholds is
# written. Never fatal: a failure leaves the previous thresholds in place.
fences_update() {
    local bin="${1:-$BIN}" dump
    [[ -f $DB ]] || return 0
    dump="$(runuser -u "$SVC_USER" -- mktemp)" || { warn "seuils statistiques : fichier temporaire impossible."; return 0; }
    # The service user itself opens the file: a redirection made by root on a file
    # of another user in /tmp is refused by fs.protected_regular (Debian default).
    if ! runuser -u "$SVC_USER" -- sh -c 'exec "$1" stats "$2" > "$3"' sh "$bin" "$DB" "$dump"; then
        rm -f -- "${dump:?}"
        warn "seuils statistiques : mesure du catalogue impossible, seuils inchangés."
        return 0
    fi
    { printf '%s\n' "$(fence_py)"; cat <<'PYFENCE'; } | db_python "$DB" "$dump" || warn "seuils statistiques : calcul échoué, seuils inchangés."
import json, math, os, sqlite3, sys, time
sys.path.insert(0, os.environ["VCGGTX_EVENTS"])
import events
OUT = []

STRUCTURE = ("taille", "description", "titre", "bloc", "mots_cles", "tag_repete", "avance_date", "nip09_attente", "refus_jour", "refus_duree")
SIGNALS = ("auteur_jour", "doublons", "trackers_partages")
def main(database, dump):
    with open(dump) as f:
        data = json.load(f)
    count = int(data.get("annonces", 0))
    if count < SAMPLE:
        events.emit([("FILTRE.INSUFFISANT", {"mesure": "seuils", "annonces": count, "requis": SAMPLE})], os.environ["VCGGTX_MODE"])
        return
    rows, now = [], int(time.time())
    for key in STRUCTURE:
        values = data.get("grandeurs", {}).get(key) or []
        if len(values) < SAMPLE:
            OUT.append(("FILTRE.SEUIL", {"metrique": key, "seuil": "provisoire", "echantillon": len(values), "requis": SAMPLE}))
            continue
        measured = fences(values)
        if measured is None:
            rows.append((key, 0, 0, 0, 0, len(values), now))
            OUT.append(("FILTRE.SEUIL", {"metrique": key, "seuil": "non mesurable", "echantillon": len(values), "requis": SAMPLE}))
            continue
        inner, outer, above, n, mc = measured
        rows.append((key, outer, inner, outer, above, n, now))
        OUT.append(("FILTRE.SEUIL", {"metrique": key, "seuil": f"{outer:.0f}", "au_dessus": above, "echantillon": n, "medcouple": f"{mc:+.2f}"}))
    for key in SIGNALS:
        values = [float(v) for v, c in (data.get("signaux", {}).get(key) or {}).items() for _ in range(int(c))]
        if len(values) < SAMPLE:
            continue
        measured = fences(values)
        if measured is None:
            rows.append((key, 0, 0, 0, 0, len(values), now))
            OUT.append(("FILTRE.SEUIL", {"metrique": key, "seuil": "non mesurable", "echantillon": len(values)}))
            continue
        inner, outer, above, n, mc = measured
        rows.append((key, outer, inner, outer, above, n, now))
        OUT.append(("FILTRE.SEUIL", {"metrique": key, "seuil": f"{outer:.0f}", "au_dessus": above, "echantillon": n, "medcouple": f"{mc:+.2f}"}))
    with sqlite3.connect(database, timeout=60) as db:
        db.execute("BEGIN IMMEDIATE")
        # No cumulation level since 0.33.7 (« Aucun seuil universel de cumul ou de confiance n'est fixé »).
        db.execute("DROP TABLE IF EXISTS vcggtx_fences")
        db.execute("CREATE TABLE vcggtx_fences(metric TEXT PRIMARY KEY NOT NULL,threshold REAL NOT NULL,inner_fence REAL NOT NULL,outer_fence REAL NOT NULL,above INTEGER NOT NULL DEFAULT 0,sample INTEGER NOT NULL,computed_at INTEGER NOT NULL) WITHOUT ROWID")
        db.executemany("INSERT INTO vcggtx_fences VALUES(?,?,?,?,?,?,?)", rows)
    OUT.append(("FILTRE.RECALCUL", {"seuils": len(rows), "annonces": count}))
    events.emit(OUT, os.environ["VCGGTX_MODE"])


main(sys.argv[1], sys.argv[2])
PYFENCE
    rm -f -- "${dump:?}"
}

# fences_ensure - the thresholds of the statistical filter are measured on the
# catalogue as it is: measured now when they are absent or when the number of
# announcements differs from the one they were measured on (the filter does
# nothing without them, and thresholds measured on a fraction of the catalogue
# judge the rest wrongly). No fixed delay: the catalogue itself decides.
fences_ensure() {
    [[ -f $DB ]] || return 0
    local state
    state="$(db_python "$DB" <<'PYN' 2>/dev/null || true
import sqlite3,sys
db=sqlite3.connect(f"file:{sys.argv[1]}?mode=ro",uri=True,timeout=30)
try:
    measured = db.execute("SELECT coalesce(max(sample),0) FROM vcggtx_fences WHERE metric NOT IN ('cumul','cumul_rejet')").fetchone()[0]
    announcements = db.execute("SELECT count(*) FROM vcggtx_announcements").fetchone()[0]
    print("current" if measured and measured == announcements else "stale")
except sqlite3.Error:
    print("stale")
PYN
)"
    if [[ $state != current ]]; then
        fences_update
    fi
}

# cmd_fences - recomputes the thresholds now and shows them.
cmd_fences() {
    need_root
    need_installed
    fences_update
}

# cmd_rejects [--csv] - extraction of the automatic rejections of N2 and N3 (verdict at the entry, 0.33.7): the
# passages of the security database whose outcome is a rejection, with their rules and reasons. Read only;
# nothing of a rejected event is kept, so the event itself is looked up on the relays from its identifier.
# The author is given only when the signature was verified. A rejection is lifted for one rule and one
# event with a laissez-passer (interface, or « vercinggtorix --admin derogation »).
cmd_rejects() {
    need_root
    need_installed
    local format=table
    case "${1:-}" in
        "") ;;
        --csv) format=csv ;;
        *) die_usage "rejects $1" "--csv" ;;
    esac
    [[ -f $SEC_DB ]] || die_need "base:$SEC_DB"
    db_python "$SEC_DB" "$format" <<'PYREJECTS'
import csv, os, sqlite3, sys, time
from pathlib import Path
sys.path.insert(0, os.environ["VCGGTX_EVENTS"])
import events
database, fmt = sys.argv[1], sys.argv[2]
db = sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
if not db.execute("SELECT 1 FROM sqlite_master WHERE name='vcggtx_passages'").fetchone():
    rows = []
else:
    rows = db.execute("""SELECT p.last_at,p.event_id,CASE WHEN p.verified=1 THEN p.pubkey ELSE '' END,
        group_concat(m.rule || ' (' || m.reason || ')', ' ; ')
        FROM vcggtx_passages p JOIN vcggtx_motifs m ON m.passage_id=p.id
        WHERE p.outcome='rejet' AND p.level IN ('N2','N3') AND m.effect='rejet'
        GROUP BY p.id ORDER BY p.last_at DESC,p.event_id""").fetchall()
stamp = lambda t: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t or 0))
clean = lambda v: "".join(c if c.isprintable() else repr(c)[1:-1] for c in str(v or ""))
if fmt == "csv":
    out = csv.writer(sys.stdout)
    out.writerow(["date", "evenement", "auteur", "indices"])
    for t, event, author, clues in rows:
        out.writerow([stamp(t), event, author, clean(clues)])
else:
    shown = [("FILTRE.REJET", {"date": stamp(t), "evenement": event, "auteur": author, "indices": clean(clues)}) for t, event, author, clues in rows[:200]]
    shown.append(("FILTRE.REJETS", {"total": len(rows), "affiches": min(len(rows), 200)}))
    events.emit(shown, os.environ["VCGGTX_MODE"])
PYREJECTS
}

# BAYES_PY - the python function that decides whether the Bayesian filter votes; it mirrors
# ClassifierState (vcggtx internal/database/stats.go): same method, same numbers (tested in both).
# Progressive validation: the lower bound of the Wilson interval (95 %) of the agreement of the
# filter with the decisions must exceed the share of the majority kind of decision.
BAYES_PY="$(cat <<'PYBAYES'
import math
def bayes_measure(db, tables):
    z = 1.96
    docs = dict(db.execute("SELECT class,count FROM vcggtx_bayes WHERE token=''")) if "vcggtx_bayes" in tables else {}
    good, abuse = docs.get("bon", 0), docs.get("abus", 0)
    checked = agreed = 0
    if "vcggtx_bayes_check" in tables:
        checked, agreed = db.execute("SELECT coalesce(sum(count),0),coalesce(sum(CASE WHEN agreed=1 THEN count END),0) FROM vcggtx_bayes_check WHERE class NOT LIKE '§%'").fetchone()
    m = {"good": good, "abuse": abuse, "checked": checked, "agreed": agreed, "baseline": 0.0, "needed": 0, "lower": 0.0, "votes": False}
    if good <= 0 or abuse <= 0:
        return m
    m["baseline"] = max(good, abuse) / (good + abuse)
    if m["baseline"] < 1:
        m["needed"] = int(math.floor(z * z * m["baseline"] / (1 - m["baseline"]))) + 1
    if checked > 0:
        p = agreed / checked
        m["lower"] = (p + z * z / (2 * checked) - z * math.sqrt(p * (1 - p) / checked + z * z / (4 * checked * checked))) / (1 + z * z / checked)
    m["votes"] = m["lower"] > m["baseline"]
    return m
def bayes_missing(m):
    """What the minimum waits for: a decision of each kind (empty when the minimum is computable)."""
    lacking = [name for name, count in (("1 réintégration apprise", m["good"]), ("1 sanction", m["abuse"])) if count <= 0]
    return " et ".join(lacking)
def bayes_text(m):
    if m["votes"]:
        state = "mesure suffisante ; son avis est enregistré, sans effet sur le verdict (rejet probabiliste non activé)"
    elif m["good"] <= 0 or m["abuse"] <= 0:
        state = "en apprentissage : il faut au moins une réintégration apprise et une sanction"
    elif m["needed"] == 0:
        state = "en apprentissage : un seul genre de décision, rien à démontrer"
    else:
        state = f"en apprentissage : {m['checked']} / {m['needed']} avis comparés aux décisions"
    return f"Filtre bayésien : {state} ; décisions apprises : {m['good']} réintégrations, {m['abuse']} sanctions" + (f" ; accord {m['agreed']} sur {m['checked']}, borne basse {100*m['lower']:.0f} % contre {100*m['baseline']:.0f} % pour la réponse majoritaire." if m["checked"] else ".")
def bayes_short(m):
    if m["votes"]:
        state = "mesure suffisante, sans effet sur le verdict"
    elif m["good"] <= 0 or m["abuse"] <= 0:
        state = "apprentissage, 1 réintégration apprise et 1 sanction requises"
    elif m["needed"] == 0:
        state = "apprentissage, genre unique"
    else:
        state = f"apprentissage {m['checked']}/{m['needed']}"
    return f"{state} · réintégrés {m['good']} · rejets {m['abuse']}" + (f" · accord {m['agreed']}/{m['checked']}" if m["checked"] else "")
PYBAYES
)"

# stats_report - thresholds in force, state of the classifier and of the
# journal of dropped messages.
stats_report() {
    { printf '%s\n' "$BAYES_PY"; cat <<'PYSTAT'; } | db_python "$DB" "$SEC_DB" || true
import os,sqlite3,sys,time
db=sqlite3.connect(f"file:{sys.argv[1]}?mode=ro",uri=True,timeout=30)
tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
if os.path.isfile(sys.argv[2]):
    from pathlib import Path
    db.execute("ATTACH DATABASE ? AS sec",(Path(sys.argv[2]).resolve().as_uri()+"?mode=ro",))
    tables|={r[0] for r in db.execute("SELECT name FROM sec.sqlite_master WHERE type='table'")}
labels={"taille":"taille de l'annonce (octets)","description":"description (octets)","titre":"titre (caractères)","bloc":"bloc sans espace (octets)",
        "mots_cles":"mots-clés (tags t)","tag_repete":"même tag répété (fois)","avance_date":"date dans le futur (secondes)",
        "nip09_attente":"suppressions NIP-09 en attente par auteur","refus_jour":"refus par relais et par jour","refus_duree":"vie d'une ligne de refus (jours)",
        "auteur_jour":"annonces d'un auteur par jour (indice)","doublons":"annonces au même texte (indice)","trackers_partages":"annonces à la même liste de trackers (indice)"}
columns={r[1] for r in db.execute("PRAGMA table_info(vcggtx_fences)")} if "vcggtx_fences" in tables else set()
above="above" if "above" in columns else "0"
rows=db.execute(f"SELECT metric,threshold,sample,computed_at,{above} FROM vcggtx_fences").fetchall() if columns else []
sys.path.insert(0,os.environ["VCGGTX_EVENTS"])
import events
out=[]
for key in labels:
    for metric,threshold,sample,computed,over in rows:
        if metric==key:
            out.append(("FILTRE.SEUIL",{"metrique":key,"seuil":"non mesurable" if threshold<=0 else f"{threshold:.0f}","au_dessus":"" if threshold<=0 else over,"echantillon":sample,"mesure_le":time.strftime("%d/%m/%Y %H:%M",time.localtime(computed))}))
if {"vcggtx_quarantine","torrents"} <= tables:
    # The rate is an indicator of efficiency, never a criterion of a verdict.
    total=db.execute("SELECT count(*) FROM torrents").fetchone()[0]
    held=db.execute("SELECT count(*) FROM vcggtx_quarantine WHERE state='attente'").fetchone()[0]
    out.append(("FILTRE.QUARANTAINE",{"retenus":held,"total":total,"pour_mille":f"{1000*held/max(total,1):.2f}","visee":"1"}))
if "vcggtx_bayes" in tables:
    m=bayes_measure(db,tables)
    out.append(("FILTRE.BAYES",{"etat":"mesure suffisante, sans effet sur le verdict" if m["votes"] else "apprentissage","reintegres":m["good"],"rejets":m["abuse"],"compares":m["checked"],"necessaires":m["needed"] if m["good"]>0 and m["abuse"]>0 else "","accord":m["agreed"] if m["checked"] else "","manque":bayes_missing(m)}))
if "vcggtx_oversize" in tables:
    out.append(("FILTRE.GROS",{"lignes":db.execute("SELECT count(*) FROM vcggtx_oversize").fetchone()[0]}))
events.emit(out,os.environ["VCGGTX_MODE"])
PYSTAT
}

# sizes_report - the messages dropped at the read limit, by relay.
sizes_report() {
    db_python "$DB" "$SEC_DB" <<'PYSIZE' || true
import os,sqlite3,sys
sys.path.insert(0,os.environ["VCGGTX_EVENTS"])
import events
DROPPED="Message de plus de 1 Mio (abandonné sans être chargé)"
db=sqlite3.connect(f"file:{sys.argv[1]}?mode=ro",uri=True,timeout=30)
tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
if os.path.isfile(sys.argv[2]):
    from pathlib import Path
    db.execute("ATTACH DATABASE ? AS sec",(Path(sys.argv[2]).resolve().as_uri()+"?mode=ro",))
    tables|={r[0] for r in db.execute("SELECT name FROM sec.sqlite_master WHERE type='table'")}
if "vcggtx_refusals" in tables:
    rows=db.execute("SELECT key,count FROM vcggtx_refusals WHERE scope='relay' AND reason=? ORDER BY count DESC",(DROPPED,)).fetchall()
    events.emit([("MESSAGES.TROPGROS",{"relais":key.encode('ascii','backslashreplace').decode()[:100],"nombre":count}) for key,count in rows],os.environ["VCGGTX_MODE"])
PYSIZE
}

# --- health check (0.33.2) --------------------------------------------------
# `health` is read only: it measures and gives one verdict. The unit of its
# timer runs `health-auto`: rotation of the relay journals, then the check.
readonly HEALTH_NAME="$NAME-health"
readonly HEALTH_SERVICE="/etc/systemd/system/$HEALTH_NAME.service"
readonly HEALTH_TIMER="/etc/systemd/system/$HEALTH_NAME.timer"
readonly HEALTH_CONF="$CONF_DIR/health.conf"
readonly HEALTH_FILE="$DATA_DIR/health.json"
readonly DEFAULT_RELAY_LOG_MB=20

# health_get KEY - a setting of the health check.
health_get() {
    [[ -r $HEALTH_CONF ]] || return 0
    sed -n "s/^$1=//p" "$HEALTH_CONF" | head -n 1
}

# health_set KEY VALUE
health_set() {
    local key="$1" value="$2" tmp
    tmp="$(mktemp "$HEALTH_CONF.XXXXXX")" || return 1
    { [[ -r $HEALTH_CONF ]] && grep -v "^$key=" "$HEALTH_CONF" || true; printf '%s=%s\n' "$key" "$value"; } > "$tmp"
    chmod 0644 "$tmp"
    mv -f -- "$tmp" "$HEALTH_CONF"
}

# rotate_relay_logs - the journals of the discovery (relay-*.jsonl) are copied
# compressed and truncated when they exceed the limit (RELAY_LOG_MB, 20 by
# default). The service writes them in append mode: truncating is safe. Three
# compressed generations are kept.
rotate_relay_logs() {
    local limit file size i
    limit="$(health_get RELAY_LOG_MB)"
    [[ $limit =~ ^[0-9]+$ && $limit -gt 0 ]] || limit="$DEFAULT_RELAY_LOG_MB"
    for file in "$DATA_DIR"/relay-*.jsonl; do
        [[ -f $file ]] || continue
        size="$(stat -c %s -- "$file")"
        (( size > limit * 1048576 )) || continue
        for ((i=2; i>=1; i--)); do
            if [[ -f $file.$i.gz ]]; then mv -f -- "$file.$i.gz" "$file.$((i+1)).gz"; fi
        done
        gzip -c -- "$file" > "$file.1.gz" && : > "$file" || { warn "rotation de $file impossible."; continue; }
        for ((i=1; i<=3; i++)); do
            if [[ -f $file.$i.gz ]]; then chown "$SVC_USER:$SVC_USER" "$file.$i.gz" 2>/dev/null || true; fi
        done
        step journal rotation OK "$(basename -- "$file") $((size / 1048576)) Mio archivés"
    done
}

# health_db_facts - the facts that come from the database, as JSON lines, read as the service user.
health_db_facts() {
    { printf '%s\n' "$BAYES_PY"; cat <<'PYHEALTH'; } | db_python "$DB" "$DATA_DIR" "$SEC_DB"
import json, os, sqlite3, sys, time
from pathlib import Path
db_path, data, sec_path = sys.argv[1], sys.argv[2], sys.argv[3]
out = []
def add(key, level, value, limit=""): out.append({"key": key, "level": level, "value": value, "limit": limit, "text": f"{key} : {value}"})
def n(x): return f"{int(x):,}".replace(",", " ")
db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=30)
tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
# The security database, read only: an unqualified name of a security table resolves in it.
if os.path.isfile(sec_path):
    db.execute("ATTACH DATABASE ? AS sec", (Path(sec_path).resolve().as_uri() + "?mode=ro",))
    tables |= {r[0] for r in db.execute("SELECT name FROM sec.sqlite_master WHERE type='table'")}
else:
    add("base-securite", "fail", "absente : " + sec_path)
size = os.path.getsize(db_path)
add("base", "info", f"{size / 1048576:.0f} Mio")
out.append({"key": "size_bytes", "level": "data", "text": str(size)})
# 1. integrity
verdict = db.execute("PRAGMA quick_check").fetchone()[0]
add("integrite", "ok" if verdict == "ok" else "fail", "ok" if verdict == "ok" else verdict)
# 2. thresholds of the statistical filter
fences = []
if "vcggtx_fences" in tables:
    fences = db.execute("SELECT metric,computed_at,sample,threshold FROM vcggtx_fences").fetchall()
if not fences:
    add("seuils", "fail", "aucun")
else:
    oldest = min(r[1] for r in fences)
    age = max(0, int(time.time()) - oldest)
    flat = [r[0] for r in fences if r[3] <= 0]
    value = f"{len([r for r in fences if r[3] > 0 and r[0] not in ('cumul', 'cumul_rejet')])} seuils · âge {age // 86400} j {age % 86400 // 3600} h · échantillon {n(max(r[2] for r in fences))}"
    if flat: value += " · non mesurables " + ",".join(flat)
    add("seuils", "ok", value)
# 3. quarantine (verdict at the entry: nothing waits for a judgement). The rate against 1 in 1000 is an
# indicator of efficiency, never a criterion of a verdict.
total = db.execute("SELECT count(*) FROM torrents").fetchone()[0] if "torrents" in tables else 0
if "vcggtx_quarantine" in tables and total:
    held = db.execute("SELECT count(*) FROM vcggtx_quarantine WHERE state='attente'").fetchone()[0]
    rate = 1000 * held / total
    level = "warn" if rate > 1 else "ok"
    add("quarantaine", level, f"{n(held)}/{n(total)} · {rate:.2f} ‰", "1 ‰")
else:
    add("quarantaine", "warn", "moteur non initialisé ou catalogue vide")
# 4. Bayesian filter
if "vcggtx_bayes" in tables:
    add("bayesien", "info", bayes_short(bayes_measure(db, tables)))
else:
    add("bayesien", "warn", "table absente")
# 5. counters
counters = dict(db.execute("SELECT key,value FROM vcggtx_counters")) if "vcggtx_counters" in tables else {}
refusals = db.execute("SELECT count(*),coalesce(sum(count),0) FROM vcggtx_refusals").fetchone() if "vcggtx_refusals" in tables else (0, 0)
if "vcggtx_counters" not in tables:
    add("compteurs", "warn", "table absente")
else:
    add("compteurs", "info", f"alphabet {n(counters.get('alphabet', 0))} · n2 {n(counters.get('n2', 0))} · refus {n(refusals[1])} sur {n(refusals[0])} lignes")
# 6. discovery
status_file = os.path.join(data, "relay-status.json")
try:
    st = json.load(open(status_file))
except (OSError, ValueError):
    st = None
if st is None:
    add("decouverte", "info", "aucun état")
elif not st.get("enabled", True):
    add("decouverte", "info", "désactivée")
else:
    last = st.get("last_end_at")
    when = time.strftime("%d/%m/%Y %H:%M", time.localtime(last)) if last else "jamais"
    add("decouverte", "ok" if last or st.get("running") else "info", f"passe {when}{' · en cours' if st.get('running') else ''} · moniteurs {st.get('monitors', 0)} · candidats {st.get('candidates', 0)} · testés {st.get('tested', 0)}")
if "vcggtx_disc_relays" in tables:
    states = dict(db.execute("SELECT state,count(*) FROM vcggtx_disc_relays GROUP BY state"))
    if states:
        add("base-decouverte", "info", " · ".join(f"{k} {v}" for k, v in sorted(states.items())))
# 7. journals of the relays
files = sorted(f for f in os.listdir(data) if f.startswith("relay-") and f.endswith(".jsonl"))
for name in files:
    out.append({"key": "journal", "level": "data", "text": f"{name}\t{os.path.getsize(os.path.join(data, name))}"})
print(json.dumps(out))
PYHEALTH
}

# health_line - the last verdict of the health check, from its file.
health_line() {
    VCGGTX_EVENTS="$HERE/vercinggtorix_core" VCGGTX_MODE="$OUTPUT_MODE" python3 -I - "$HEALTH_FILE" <<'PYLINE' || true
import json, os, sys, time
sys.path.insert(0, os.environ["VCGGTX_EVENTS"])
import events
try:
    report = json.load(open(sys.argv[1]))
except (OSError, ValueError):
    events.emit([("SANTE.AUCUN", {})], os.environ["VCGGTX_MODE"])
    sys.exit(0)
states = {"ok": "OK", "warn": "ALERTE", "fail": "ECHEC", "info": "INFO"}
levels = [c.get("level") for c in report.get("checks", [])]
shown = [("SANTE.VERDICT", {"etat": states.get(report.get("verdict"), "?"), "echecs": levels.count("fail"), "alertes": levels.count("warn"),
                            "releve": time.strftime("%d/%m/%Y %H:%M", time.localtime(report["at"])) if report.get("at") else ""})]
shown += [("SANTE.CTRL", {"etat": states[c["level"]], "controle": c.get("key", ""), "valeur": c.get("value", c.get("text", "")), "limite": c.get("limit", "")})
          for c in report.get("checks", []) if c.get("level") in ("warn", "fail")]
events.emit(shown, os.environ["VCGGTX_MODE"])
PYLINE
}

# cmd_health [--quiet] - read only. One verdict and the measures behind it;
# written to health.json for the interface. Exit status 1 only on FAIL.
cmd_health() {
    need_root
    need_installed
    local quiet=no api_state=down service_state facts
    [[ ${1:-} == --quiet ]] && quiet=yes
    service_state="$(systemctl is-active "$SERVICE" || true)"
    if api GET /api/setup/status >/dev/null 2>&1; then api_state=up; fi
    # API silent: a service still starting (database start-up, before the "HTTP server listening" line of its
    # journal) is not a failure. Judged on the journal of the current run, with no duration chosen by hand.
    if [[ $api_state == down && $service_state == active ]]; then
        local since journal
        since="$(systemctl show "$SERVICE" -p ActiveEnterTimestamp --value 2>/dev/null || true)"
        if [[ -n $since ]]; then
            journal="$(journalctl -u "$SERVICE" --since "$since" -o cat --no-pager 2>/dev/null || true)"
            if grep -q 'Starting Lighthouse' <<<"$journal" && ! grep -q 'HTTP server listening' <<<"$journal" \
               && ! grep -Eq 'Failed to|FTL|panic' <<<"$journal"; then api_state=starting; fi
        fi
    fi
    facts="$(health_db_facts)" || facts='[{"key":"base","level":"fail","value":"illisible","limit":"","text":"base : illisible"}]'
    VCGGTX_FACTS="$facts" VCGGTX_SERVICE="$service_state" VCGGTX_API="$api_state" \
    VCGGTX_DATA="$DATA_DIR" VCGGTX_BACKUP="$(maint_get BACKUP_DIR)" VCGGTX_QUIET="$quiet" \
    VCGGTX_FILE="$HEALTH_FILE" VCGGTX_LOGMB="$(health_get RELAY_LOG_MB)" VCGGTX_DEFMB="$DEFAULT_RELAY_LOG_MB" \
    VCGGTX_EVENTS="$HERE/vercinggtorix_core" VCGGTX_MODE="$OUTPUT_MODE" VCGGTX_MAINT="$MAINT_NAME" VCGGTX_HEALTH="$HEALTH_NAME" VCGGTX_GROUP="$SVC_USER" \
    python3 -I - <<'PYROOT'
import json, os, shutil, subprocess, sys, time
facts = json.loads(os.environ["VCGGTX_FACTS"])
checks = [f for f in facts if f["level"] != "data"]
data_rows = [f for f in facts if f["level"] == "data"]
def add(key, level, value, limit=""): checks.insert(0, {"key": key, "level": level, "value": value, "limit": limit, "text": f"{key} : {value}"})
sys.path.insert(0, os.environ["VCGGTX_EVENTS"])
import events
def show(unit, *props):
    out = subprocess.run(["systemctl", "show", unit, *[a for p in props for a in ("-p", p)]], capture_output=True, text=True).stdout
    return dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
# service and API
service, api = os.environ["VCGGTX_SERVICE"], os.environ["VCGGTX_API"]
add("api", {"up": "ok", "starting": "warn"}.get(api, "fail"), {"up": "répond", "starting": "démarrage"}.get(api, "muette"))
add("service", "ok" if service == "active" else "fail", service)
# disk: a compaction and a backup each need about the size of the database
size = next((int(f["text"]) for f in data_rows if f["key"] == "size_bytes"), 0)
for label, path in (("données", os.environ["VCGGTX_DATA"]), ("sauvegardes", os.environ["VCGGTX_BACKUP"] or "")):
    if not path or not os.path.isdir(path):
        continue
    free = shutil.disk_usage(path).free
    level = "ok" if free >= size else "warn"
    value = f"{free / 1073741824:.1f} Gio"
    checks.insert(2, {"key": "disque-" + label, "level": level, "value": value, "limit": f"{size / 1048576:.0f} Mio", "text": f"disque-{label} : {value}"})
# maintenance timer and its last pass
maint = os.environ["VCGGTX_MAINT"]
timer = show(maint + ".timer", "ActiveState", "NextElapseUSecRealtime")
last = show(maint + ".service", "Result", "ExecMainStatus", "ExecMainExitTimestamp")
if timer.get("ActiveState") != "active":
    checks.append({"key": "entretien", "level": "warn", "value": "non planifié", "limit": "", "text": "entretien : non planifié"})
else:
    result = last.get("Result", "")
    stamp = last.get("ExecMainExitTimestamp") or "aucun"
    level = "ok" if result in ("success", "") else "fail"
    value = f"actif · prochain {timer.get('NextElapseUSecRealtime') or 'inconnu'} · dernier {stamp}" + ("" if level == "ok" else f" · échec {result}")
    checks.append({"key": "entretien", "level": level, "value": value, "limit": "", "text": f"entretien : {value}"})
# journals of the relays against their limit
limit = os.environ["VCGGTX_LOGMB"]
limit = int(limit) if limit.isdigit() and int(limit) > 0 else int(os.environ["VCGGTX_DEFMB"])
for row in data_rows:
    if row["key"] != "journal":
        continue
    name, nbytes = row["text"].split("\t")
    over = int(nbytes) > limit * 1048576
    value = f"{int(nbytes) / 1048576:.1f} Mio"
    checks.append({"key": "journal", "level": "warn" if over else "info", "value": value, "limit": f"{limit} Mio", "text": f"journal {name} : {value}", "name": name})
levels = [c["level"] for c in checks]
verdict = "fail" if "fail" in levels else "warn" if "warn" in levels else "ok"
states = {"ok": "OK", "warn": "ALERTE", "fail": "ECHEC", "info": "INFO"}
report = {"at": int(time.time()), "verdict": verdict, "checks": checks}
if os.environ["VCGGTX_QUIET"] != "yes":
    shown = [("SANTE.CTRL", {"etat": states[c["level"]], "controle": c.get("name") and "journal:" + c["name"] or c["key"], "valeur": c["value"], "limite": c.get("limit", "")}) for c in checks]
    shown.append(("SANTE.VERDICT", {"etat": states[verdict], "echecs": levels.count("fail"), "alertes": levels.count("warn"), "releve": time.strftime("%d/%m/%Y %H:%M", time.localtime(report["at"]))}))
    events.emit(shown, os.environ["VCGGTX_MODE"])
else:
    events.emit([("SANTE.VERDICT", {"etat": states[verdict], "echecs": levels.count("fail"), "alertes": levels.count("warn"), "releve": time.strftime("%d/%m/%Y %H:%M", time.localtime(report["at"]))})], os.environ["VCGGTX_MODE"])
target = os.environ["VCGGTX_FILE"]
tmp = target + ".new"
with open(tmp, "w") as handle:
    json.dump(report, handle)
os.chmod(tmp, 0o640)
try:
    import grp
    os.chown(tmp, 0, grp.getgrnam(os.environ["VCGGTX_GROUP"]).gr_gid)
except (KeyError, OSError):
    os.chmod(tmp, 0o644)
os.replace(tmp, target)
sys.exit(events.EXIT_FAILED if verdict == "fail" else events.EXIT_OK)
PYROOT
}

# cmd_health_auto - what the timer runs: rotation, then the check. Its output
# goes to the journal (journalctl -u vercinggtorix-health).
cmd_health_auto() {
    need_root
    need_installed
    rotate_relay_logs
    fences_ensure || true
    cmd_health
}

# cmd_health_schedule - the timer of the health check: hourly by default,
# every day or week, or a free systemd calendar expression.
cmd_health_schedule() {
    need_root
    need_installed
    if [[ -e $HEALTH_TIMER ]]; then
        plan health-schedule actuel "$(health_get FREQUENCY) · rotation $(health_get RELAY_LOG_MB) Mio"
    else
        plan health-schedule actuel "non planifié"
    fi
    if ! confirm "Planifier ou régler le contrôle de santé ?" o; then
        if [[ -e $HEALTH_TIMER ]] && confirm "Désactiver la minuterie ?" n; then
            systemctl disable --now "$HEALTH_NAME.timer" 2>/dev/null || true
            rm -f -- "${HEALTH_TIMER:?}" "${HEALTH_SERVICE:?}"
            systemctl daemon-reload
            health_set SCHEDULE no
            step health-schedule minuterie OK "désactivée"
        else
            health_set SCHEDULE no
        fi
        return 0
    fi
    local frequency current mb
    while true; do
        current=1
        case "$(health_get FREQUENCY)" in hourly|"") current=1;; daily) current=2;; weekly) current=3;; *) current=4;; esac
        ask frequency "Fréquence (1 heure, 2 jour, 3 semaine, 4 libre)" "$current"
        case "$frequency" in
            1) frequency=hourly; break;;
            2) frequency=daily; break;;
            3) frequency=weekly; break;;
            4) if ask_calendar "$(health_get FREQUENCY)"; then frequency="$CALENDAR_CHOSEN"; break; fi;;
            *) ev_err ERR.USAGE commande=health-schedule attendu="1|2|3|4";;
        esac
    done
    while true; do
        ask mb "Rotation des journaux de relais (Mio)" "$(health_get RELAY_LOG_MB | grep -E '^[0-9]+$' || echo "$DEFAULT_RELAY_LOG_MB")"
        [[ $mb =~ ^[0-9]+$ && $mb -gt 0 ]] && break
        ev_err ERR.USAGE commande=health-schedule attendu="entier de Mio > 0"
    done
    install_schedule_script
    {
        printf '# Written by vercinggtorix.sh %s (command: health schedule).\n' "$VERSION"
        printf '[Unit]\nDescription=VercinGGtoriX: health check\nAfter=%s\n\n' "$SERVICE"
        printf '[Service]\nType=oneshot\nExecStart=%s/vercinggtorix.sh health-auto\nNice=10\nIOSchedulingClass=idle\n' "$LIB_DIR"
    } > "$HEALTH_SERVICE"
    {
        printf '# Written by vercinggtorix.sh %s (command: health schedule).\n' "$VERSION"
        printf '[Unit]\nDescription=VercinGGtoriX: periodic health check\n\n[Timer]\n'
        printf 'OnCalendar=%s\n' "$frequency"
        printf 'Persistent=true\n'
        case "$frequency" in hourly|daily|weekly) printf 'RandomizedDelaySec=5min\n';; *) printf 'RandomizedDelaySec=0\n';; esac
        printf '\n[Install]\nWantedBy=timers.target\n'
    } > "$HEALTH_TIMER"
    health_set SCHEDULE yes
    health_set FREQUENCY "$frequency"
    health_set RELAY_LOG_MB "$mb"
    systemctl daemon-reload
    systemctl enable --now "$HEALTH_NAME.timer" >/dev/null 2>&1
    result health-schedule OK "$frequency · journalctl -u $HEALTH_NAME"
}

# offer_health - at installation and update: proposed once, then kept in step.
offer_health() {
    if [[ -e $HEALTH_TIMER ]]; then
        install_schedule_script
    elif [[ -z $(health_get SCHEDULE) ]]; then
        info ""
        cmd_health_schedule
    fi
}

# auto : unattended maintenance run by the timer.
cmd_auto() {
    need_root
    need_installed
    local dir
    dir="$(maint_get BACKUP_DIR)"
    [[ $dir == /* ]] || die "entretien automatique non configuré : ./vercinggtorix.sh schedule"
    backup_db "$dir"
    retention_purge
    rejects_purge
    fences_update
    if [[ $(maint_get COMPACT) == yes ]]; then
        compact_db
    fi
}

# disable_schedule - stops and removes the timer, its service and the copy
# of this script they run.
disable_schedule() {
    systemctl disable --now "$MAINT_NAME.timer" 2>/dev/null || true
    rm -f -- "${MAINT_TIMER:?}" "${MAINT_SERVICE:?}"
    # The copy of this script stays: the interface runs its fixed operations on relays through it.
    systemctl daemon-reload
}

# install_schedule_script - copies this script where the timer runs it.
install_schedule_script() {
    install -d -m 0755 -o root -g root "$LIB_DIR"
    install -m 0755 -o root -g root "$HERE/vercinggtorix.sh" "$LIB_DIR/vercinggtorix.sh"
    install -m 0644 -o root -g root "$HERE/VERSION.md" "$LIB_DIR/VERSION.md"
    verify_copy "$HERE/VERSION.md" "$LIB_DIR/VERSION.md"
    verify_copy "$HERE/vercinggtorix.sh" "$LIB_DIR/vercinggtorix.sh"
}

# ask_calendar [CURRENT] - asks for a systemd calendar expression (OnCalendar,
# see systemd.time(7): "*-*-* 03:30:00" every day at 03:30, "Mon,Thu 02:00",
# "*-*-01 04:00" the first of each month, "*:0/6" every six hours...), checks
# it with systemd-analyze and shows the next passes. The result is in
# CALENDAR_CHOSEN. Returns 1 when nothing valid was chosen.
ask_calendar() {
    local expr="${1:-}" check line
    if [[ $expr == daily || $expr == weekly || $expr == monthly ]]; then expr=""; fi
    info "Expression OnCalendar de systemd, par exemple :"
    info "    *-*-* 03:30:00     chaque jour à 03h30"
    info "    Mon,Thu 02:00      le lundi et le jeudi à 02h00"
    info "    *-*-01 04:00       le premier de chaque mois à 04h00"
    info "    *-*-* 00/6:00      toutes les 6 heures"
    info "    (référence : man systemd.time, section « Calendar Events »)"
    ask expr "Expression" "$expr"
    if [[ ! $expr =~ ^[A-Za-z0-9\ ,.*:/~+-]+$ || ${#expr} -gt 100 ]]; then
        ev_err ERR.USAGE commande=OnCalendar attendu="lettres, chiffres, espaces et , . * : / ~ + - ; 100 caractères au plus"
        return 1
    fi
    if ! check="$(systemd-analyze calendar --iterations=5 "$expr" 2>&1)"; then
        ev_err ERR.USAGE commande=OnCalendar attendu="expression valide pour systemd : ${check%%$'\n'*}"
        return 1
    fi
    while IFS= read -r line; do step calendrier passage OK "${line#"${line%%[![:space:]]*}"}"; done <<< "$check"
    confirm "Retenir cette expression ?" o || return 1
    CALENDAR_CHOSEN="$expr"
}

# apply_schedule FREQUENCY DIR COMPACT - writes the settings and the systemd timer of the automatic
# maintenance (used by `schedule` and, with the same checks, by `settings-do schedule`).
apply_schedule() {
    local frequency="$1" dir="$2" compact="$3"
    local keep_backups
    keep_backups="$(maint_get KEEP_BACKUPS)"
    printf 'SCHEDULE=yes\nFREQUENCY=%s\nBACKUP_DIR=%s\nCOMPACT=%s\n' \
        "$frequency" "$dir" "$compact" > "$MAINT_CONF"
    if [[ -n $keep_backups ]]; then maint_set KEEP_BACKUPS "$keep_backups"; fi
    install_schedule_script
    {
        printf '# Written by vercinggtorix.sh %s (command: schedule).\n' "$VERSION"
        printf '[Unit]\n'
        printf 'Description=VercinGGtoriX: backup and maintenance of the database\n'
        printf 'After=%s\n\n' "$SERVICE"
        printf '[Service]\n'
        printf 'Type=oneshot\n'
        printf 'ExecStart=%s/vercinggtorix.sh auto\n' "$LIB_DIR"
        printf 'Nice=10\n'
        printf 'IOSchedulingClass=idle\n'
    } > "$MAINT_SERVICE"
    {
        printf '# Written by vercinggtorix.sh %s (command: schedule).\n' "$VERSION"
        printf '[Unit]\n'
        printf 'Description=VercinGGtoriX: periodic backup and maintenance of the database\n\n'
        printf '[Timer]\n'
        printf 'OnCalendar=%s\n' "$frequency"
        printf 'Persistent=true\n'
        # The three presets are spread over an hour; a chosen expression keeps its exact time.
        case "$frequency" in daily|weekly|monthly) printf 'RandomizedDelaySec=1h\n\n';; *) printf 'RandomizedDelaySec=0\n\n';; esac
        printf '[Install]\n'
        printf 'WantedBy=timers.target\n'
    } > "$MAINT_TIMER"
    systemctl daemon-reload
    systemctl enable --now "$MAINT_NAME.timer" >/dev/null 2>&1
    result schedule OK "$frequency · prochain $(systemctl show "$MAINT_NAME.timer" -p NextElapseUSecRealtime --value 2>/dev/null || true) · journalctl -u $MAINT_NAME"
}

# schedule : sets the automatic backup and maintenance.
cmd_schedule() {
    need_root
    need_installed
    local frequency dir compact=no

    if [[ -e $MAINT_TIMER ]]; then
        plan schedule actuel "$(maint_get FREQUENCY) · $(maint_get BACKUP_DIR) · compactage $(yes_no "$(maint_get COMPACT)")"
    else
        plan schedule actuel "désactivé"
    fi
    if ! confirm "Activer ou régler l'entretien automatique ?" o; then
        if [[ -e $MAINT_TIMER ]] && confirm "Désactiver la minuterie (sauvegardes conservées) ?" n; then
            disable_schedule
            step schedule minuterie OK "désactivée"
        fi
        if [[ ! -e $MAINT_TIMER ]]; then printf 'SCHEDULE=no\n' > "$MAINT_CONF"; fi
        return 0
    fi

    while true; do
        local current_frequency=2 current_value
        current_value="$(maint_get FREQUENCY)"
        case "$current_value" in daily) current_frequency=1;; weekly|"") current_frequency=2;; monthly) current_frequency=3;; *) current_frequency=4;; esac
        ask frequency "Fréquence (1 jour, 2 semaine, 3 mois, 4 libre)" "$current_frequency"
        case "$frequency" in
            1) frequency=daily; break;;
            2) frequency=weekly; break;;
            3) frequency=monthly; break;;
            4) if ask_calendar "$current_value"; then frequency="$CALENDAR_CHOSEN"; break; fi;;
            *) ev_err ERR.USAGE commande=schedule attendu="1|2|3|4";;
        esac
    done
    while true; do
        ask dir "Dossier de sauvegarde" \
            "$(maint_get BACKUP_DIR | grep -E '^/' || echo "$DEFAULT_BACKUP_DIR")"
        [[ $dir =~ ^/[A-Za-z0-9._/-]+$ ]] && break
        ev_err ERR.USAGE commande=schedule attendu="chemin absolu [A-Za-z0-9._/-]"
    done
    if confirm "Compacter aussi la base à chaque passage (service arrêté pendant l'opération) ?" n; then
        compact=yes
    fi

    plan schedule reglages "$MAINT_CONF"
    plan schedule script "$LIB_DIR (copie lancée par la minuterie)"
    plan schedule minuterie "$MAINT_NAME.timer ($frequency)"
    plan schedule sauvegarde "$dir/$NAME.db (copie unique, remplacée si la base est saine)"
    plan schedule compactage "$(yes_no "$compact")"
    confirm "Continuer ?" o || { result schedule ABANDON; return 0; }

    apply_schedule "$frequency" "$dir" "$compact"
}

# offer_schedule - at installation and update: proposes the automatic
# maintenance once, and keeps the copy of the script of the timer current.
offer_schedule() {
    if [[ -e $MAINT_TIMER ]]; then
        install_schedule_script
    elif [[ -z $(maint_get SCHEDULE) ]]; then
        cmd_schedule
    fi
}

# --- terminal interface ------------------------------------------------------

# textual_ok - tells whether the Textual library the interface needs is there.
# venv_stamp - what the environment was built from: the pinned list and
# the Python of the system. A change of either rebuilds it.
venv_stamp() {
    sha256sum < "$HERE/$REQS_NAME"
    python3 -I -c 'import sys; print(sys.version)'
}

# venv_ready - true when the environment exists and holds every library.
venv_ready() {
    [[ -x $VPY ]] && "$VPY" -I -c "import $VENV_MODULES" 2>/dev/null
}

# venv_setup - builds the Python environment of the interface: versions
# pinned by requirements.txt, every file checked by pip against the hashes
# of that list (itself covered by SHA256SUMS), wheels only, downloaded from
# pypi.org. Built beside the current one and swapped only when complete: a
# failure leaves the previous state untouched. Returns 1 when it could not
# be built.
venv_setup() {
    [[ -f $HERE/$REQS_NAME ]] || die "fichier absent : $REQS_NAME (à copier avec les autres)."
    if venv_ready && [[ -f $VENV/.stamp ]] && cmp -s "$VENV/.stamp" <(venv_stamp); then
        # Created under a restrictive umask by 0.31.0/0.31.1, the environment was closed to the interface account.
        chmod -R a+rX,go-w "$VENV"
        step venv environnement OK "à jour : $VENV"
        return 0
    fi
    plan venv environnement "$VENV (pip, empreintes de $REQS_NAME, pypi.org ; Python du système intact)"
    if ! python3 -I -c 'import venv, ensurepip' 2>/dev/null; then
        plan venv manque "python3-venv"
        if command -v apt-get >/dev/null 2>&1 && confirm "Installer python3-venv (apt demande confirmation) ?" o; then
            apt-get install python3-venv || true
        fi
        if ! python3 -I -c 'import venv, ensurepip' 2>/dev/null; then
            step venv environnement ECHEC "module venv absent"
            return 1
        fi
    fi
    local new="$VENV.new" old="$VENV.old"
    rm -rf -- "${new:?}" "${old:?}"
    install -d -m 0755 -o root -g root "$LIB_DIR"
    if python3 -I -m venv "$new" \
        && "$new/bin/python3" -I -m pip install --quiet --disable-pip-version-check --no-input --require-hashes --only-binary :all: -r "$HERE/$REQS_NAME" \
        && "$new/bin/python3" -I -c "import $VENV_MODULES"; then
        venv_stamp > "$new/.stamp"
        chown -R root:root "$new"
        chmod -R a+rX,go-w "$new"
        if [[ -e $VENV ]]; then mv -- "$VENV" "$old"; fi
        mv -- "$new" "$VENV"
        rm -rf -- "${old:?}"
        step venv environnement OK "Textual $("$VPY" -I -c 'import textual; print(textual.__version__)') · $(description_libs_versions)"
        return 0
    fi
    rm -rf -- "${new:?}"
    step venv environnement ECHEC "pypi.org ou version de Python ; rien modifié"
    return 1
}

# apt_cleanup [force] - proposes to remove the system packages former
# versions of this script offered to install, now that the interface has its
# own environment. The script kept no record of what it installed itself:
# the list is shown, a package another installed package depends on is
# left in place, and apt is first run in simulation; nothing is removed if
# the simulation names anything outside the list. Dependencies and
# configuration are left alone (no autoremove, no purge). Asked once; again
# with « ./vercinggtorix.sh config packages ».
apt_cleanup() {
    command -v apt-get >/dev/null 2>&1 && command -v dpkg-query >/dev/null 2>&1 || return 0
    if ! venv_ready; then
        step apt paquets IGNORE "environnement Python absent"
        return 0
    fi
    if [[ ${1:-} != force && -e $APT_STATE ]]; then return 0; fi
    local package simulated present=() removable=() kept=()
    for package in $APT_PY_PACKAGES; do
        if [[ $(dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null) == installed ]]; then present+=("$package"); fi
    done
    if ((${#present[@]} == 0)); then
        step apt paquets IGNORE "aucun paquet des versions précédentes"
        printf 'aucun\n' > "$APT_STATE"
        return 0
    fi
    for package in "${present[@]}"; do
        simulated="$(LC_ALL=C apt-get -s remove "$package" 2>/dev/null | awk '$1 == "Remv" {print $2}' | sort | tr '\n' ' ')"
        if [[ $simulated == "$package " ]]; then removable+=("$package"); else kept+=("$package"); fi
    done
    plan apt presents "${present[*]}"
    if ((${#kept[@]} > 0)); then plan apt conserves "${kept[*]} (dépendance d'un autre paquet)"; fi
    if ((${#removable[@]} == 0)); then
        printf 'conserves\n' > "$APT_STATE"
        return 0
    fi
    simulated="$(LC_ALL=C apt-get -s remove "${removable[@]}" 2>/dev/null | awk '$1 == "Remv" {print $2}' | sort | tr '\n' ' ')"
    if [[ $simulated != "$(printf '%s\n' "${removable[@]}" | sort | tr '\n' ' ')" ]]; then
        step apt retrait ABANDON "la simulation retirerait autre chose : $simulated"
        return 0
    fi
    plan apt RETRAIT-ROOT "apt-get remove ${removable[*]} (simulation : aucun autre paquet)"
    plan apt risque "peut servir à un autre programme Python ; dépendances et configuration non touchées"
    if confirm "Retirer ces paquets (apt demande confirmation) ?" o; then
        if apt-get remove "${removable[@]}"; then printf 'retires\n' > "$APT_STATE"; step apt retrait OK; else step apt retrait ECHEC; fi
    else
        printf 'conserves\n' > "$APT_STATE"
        step apt retrait ABANDON "reprise : config packages"
    fi
}

# cmd_packages - asks again about the system packages.
cmd_packages() {
    need_root
    need_installed
    apt_cleanup force
}

# tui_text - the interface as it is installed: this version, run by the
# Python of its environment.
tui_text() {
    sed "1s|^#!.*|#!$VPY -I|; s/^VERSION = .*/VERSION = \"$VERSION\"/" "$HERE/$TUI_NAME"
}

# Succeeds when the interface Python environment provides the pinned Textual version.
textual_ok() {
    [[ -x $VPY ]] && "$VPY" -I -c 'import sys, textual
version = tuple(int(part) for part in textual.__version__.split(".")[:2])
sys.exit(0 if version >= (2, 1) else 1)' 2>/dev/null
}

# description_libs_ok - tells whether the libraries that clean the
# descriptions are there (markdown-it comes with Textual).
description_libs_ok() {
    [[ -x $VPY ]] && "$VPY" -I -c 'import html2text, markdown_it, nh3' 2>/dev/null
}

# Prints the versions of the description libraries (nh3, html2text, markdown-it).
description_libs_versions() {
    "$VPY" -I -c 'import html2text, markdown_it, nh3
print("nh3", getattr(nh3, "__version__", "?") + ",", "html2text", ".".join(map(str, html2text.__version__)) + ",", "markdown-it", markdown_it.__version__)' 2>/dev/null
}

# install_docs - copies the documentation and the licences where the interface
# reads them (menu Aide), owned by root, read-only for everybody else.
install_docs() {
    local file
    install -d -m 0755 -o root -g root "$DOC_DIR" "$DOC_DIR/LICENSES"
    for file in README.md CHANGELOG.md LIMITES.md LICENSE CREDITS.md THIRD_PARTY_NOTICES.md BUILD.md; do
        if [[ -f $HERE/$file ]]; then install -m 0644 -o root -g root "$HERE/$file" "$DOC_DIR/$file"; fi
    done
    install -d -m 0755 -o root -g root "$DOC_DIR/docs"
    for file in "${DOC_FILES[@]}"; do
        if [[ -f $HERE/$file ]]; then install -m 0644 -o root -g root "$HERE/$file" "$DOC_DIR/$file"; fi
    done
    if [[ -d $HERE/LICENSES ]]; then
        cp -a "$HERE/LICENSES/." "$DOC_DIR/LICENSES/"
        chown -R root:root "$DOC_DIR"
        chmod -R a+rX,go-w "$DOC_DIR"
    fi
}

# install_core - installs the Python packages of the interface in LIB_DIR: owned by root, read-only for the others, each
# one replaced as a whole. The interface (run with python -I) looks for them there first.
install_core() {
    local core_dir
    install -d -m 0755 -o root -g root "$LIB_DIR"
    for core_dir in "${CORE_DIRS[@]}"; do
        [[ -f $HERE/$core_dir/__init__.py ]] || die "paquet absent : $core_dir (à copier avec les autres)."
        rm -rf -- "${LIB_DIR:?}/$core_dir.new"
        cp -a -- "$HERE/$core_dir" "$LIB_DIR/$core_dir.new"
        find "$LIB_DIR/$core_dir.new" -name __pycache__ -prune -exec rm -rf -- {} +
        if [[ -f $LIB_DIR/$core_dir.new/config.py ]]; then core_config_text "$HERE/$core_dir/config.py" > "$LIB_DIR/$core_dir.new/config.py"; fi
        chown -R root:root "$LIB_DIR/$core_dir.new"
        chmod -R a+rX,go-w "$LIB_DIR/$core_dir.new"
        rm -rf -- "${LIB_DIR:?}/$core_dir"
        mv -- "$LIB_DIR/$core_dir.new" "$LIB_DIR/$core_dir"
    done
    core_installed_ok || die "paquets Python installés non conformes."
}

# core_config_text FILE - config.py of the core with the version of this release stamped in
# (the source holds "dev"; the installed copy and its checks use this text).
core_config_text() {
    sed "s/^VERSION = .*/VERSION = \"$VERSION\"/" "$1"
}

# core_installed_ok - tells whether the installed packages hold exactly the files of this version
# (config.py with the version stamped in).
core_installed_ok() {
    local core_dir
    for core_dir in "${CORE_DIRS[@]}"; do
        [[ -d $LIB_DIR/$core_dir ]] || return 1
        diff -rq -x __pycache__ -x config.py -- "$HERE/$core_dir" "$LIB_DIR/$core_dir" >/dev/null || return 1
        if [[ -f $HERE/$core_dir/config.py ]]; then
            cmp -s "$LIB_DIR/$core_dir/config.py" <(core_config_text "$HERE/$core_dir/config.py") || return 1
        fi
    done
}

# install_tui - installs the terminal interface, with its dependency when
# the user agrees to it.
install_tui() {
    install_docs
    if ! venv_ready || ! textual_ok; then
        step interface installation ECHEC "environnement Python absent ; relancer install (pypi.org joignable)"
        return 0
    fi
    install_core
    tui_text > "$TUI.new"
    chown root:root "$TUI.new"
    chmod 0755 "$TUI.new"
    mv "$TUI.new" "$TUI"
    cmp -s "$TUI" <(tui_text) || die "interface installée non conforme."
    step interface installation OK "$TUI_NAME"
}

# sudoers_text USER yes|no - prints the sudo rule: one fixed command per
# root operation of the interface, no free argument.
sudoers_text() {
    local user="$1" tag="" op first=1
    if [[ $2 == yes ]]; then tag="NOPASSWD: "; fi
    printf '# VercinGGtoriX %s - written by vercinggtorix.sh. Change it with: ./vercinggtorix.sh config\n' "$VERSION"
    printf '# Fixed root operations of the terminal interface; parameters are read on\n'
    printf '# standard input and checked again by root.\n'
    printf 'Cmnd_Alias VCGGTX_ADMIN = '
    for op in $ADMIN_OPS; do
        if [[ $first -eq 1 ]]; then first=0; else printf ', \\\n    '; fi
        printf '%s --admin %s' "$TUI" "$op"
    done
    printf '\n%s ALL=(root) %sVCGGTX_ADMIN\n' "$user" "$tag"
}

# sudoers_outdated - true when the installed rule lacks an operation of this version.
sudoers_outdated() {
    local op
    [[ -e $SUDOERS && -s $UI_USER_FILE ]] || return 1
    for op in $ADMIN_OPS; do
        grep -qE -- "$TUI --admin $op(,|\$| )" "$SUDOERS" || return 0
    done
    return 1
}

# sudoers_refresh - writes the rule again for the same user, with the same
# password policy, when this version adds root operations.
sudoers_refresh() {
    local user nopass=no tmp
    sudoers_outdated || return 0
    IFS= read -r user < "$UI_USER_FILE"
    if [[ ! $user =~ ^[a-z_][a-z0-9_-]{0,31}$ ]] || ! id "$user" >/dev/null 2>&1; then
        warn "règle sudo non complétée : utilisateur de l'interface inconnu (./vercinggtorix.sh config, rubrique 9)."
        return 0
    fi
    if grep -q 'NOPASSWD:' "$SUDOERS"; then nopass=yes; fi
    tmp="$(mktemp)"
    sudoers_text "$user" "$nopass" > "$tmp"
    if visudo -cf "$tmp" >/dev/null; then
        install -m 0440 -o root -g root "$tmp" "$SUDOERS"
        step interface sudoers OK "$SUDOERS"
    else
        warn "règle sudo refusée par visudo : inchangée."
    fi
    rm -f -- "${tmp:?}"
}

# useradd_group USER OPTION... - creates the account with its own group, or in the group of
# the same name when it already exists (a previous removal leaves it behind: useradd refuses
# --user-group then, and the installation would stop).
useradd_group() {
    local user="$1"
    shift
    if getent group "$user" >/dev/null 2>&1; then
        useradd -g "$user" "$@" "$user"
    else
        useradd --user-group "$@" "$user"
    fi
}

# setup_ui_user - chooses the ordinary user the interface belongs to and
# installs the sudo rule of its root operations. The interface started by
# root hands over to that user.
setup_ui_user() {
    local current="" user home nopass=no tmp yes=n shell=/bin/bash
    if [[ -s $UI_USER_FILE ]]; then IFS= read -r current < "$UI_USER_FILE"; fi
    if [[ -z $current && -n ${SUDO_USER:-} && $SUDO_USER != root ]]; then current="$SUDO_USER"; fi
    plan interface compte "utilisateur ordinaire, jamais root (lancée par root, elle bascule vers lui)"
    if [[ -z ${SUDO_USER:-} || ${SUDO_USER:-} == root ]]; then
        # Machine administered as root only: a dedicated account that nobody
        # logs into (no password, no shell), and Enter accepts every step.
        yes=o
        shell=/usr/sbin/nologin
        if [[ -z $current ]]; then current="$UI_DEFAULT_USER"; fi
        plan interface compte-dedie "$current (sans mot de passe, sans shell) ; Entrée accepte chaque étape"
    fi
    while true; do
        ask user "Utilisateur ordinaire de l'interface" "$current"
        if [[ $user =~ ^[a-z_][a-z0-9_-]{0,31}$ && $user != root && $user != "$SVC_USER" ]]; then break; fi
        ev_err ERR.USAGE commande=interface-utilisateur attendu="nom ni vide, ni root, ni $SVC_USER"
    done
    if ! id "$user" >/dev/null 2>&1; then
        if ! confirm "Créer l'utilisateur $user (dossier personnel, sans mot de passe) ?" "$yes"; then
            step interface compte ECHEC "non défini : l'interface refusera de démarrer en root"
            return 1
        fi
        useradd_group "$user" --create-home --shell "$shell"
    fi
    if [[ $(id -u "$user") -eq 0 ]]; then
        ev_err ERR.REFUS regle="utilisateur:$user a l'identifiant de root"
        return 1
    fi
    if ! id -nG "$user" | tr ' ' '\n' | grep -qx "$SVC_USER"; then
        usermod -aG "$SVC_USER" "$user"
        step interface groupe OK "$user ajouté à $SVC_USER (effectif à la prochaine session)"
    fi
    printf '%s\n' "$user" > "$UI_USER_FILE"
    chmod 644 "$UI_USER_FILE"

    home="$(getent passwd "$user" | cut -d: -f6)"
    if [[ -d /root/.config/$NAME && -n $home && ! -e $home/.config/$NAME ]]; then
        plan interface reglages-root "/root/.config/$NAME : identités chiffrées, brouillons, quarantaine"
        if confirm "Copier ces réglages vers $home/.config/$NAME (original conservé) ?" "$yes"; then
            # Written by the user, never by root, in a directory the user controls.
            if runuser -u "$user" -- mkdir -p -- "$home/.config" \
                && tar -C /root/.config -cf - "$NAME" | runuser -u "$user" -- tar -C "$home/.config" --no-same-owner -xf -; then
                step interface reglages OK copiés
            else
                step interface reglages ECHEC "copie incomplète"
            fi
        fi
    fi

    if [[ -z $(missing_cmds sudo visudo) ]]; then
        step interface sudo OK "$(sudo -V | head -n 1)"
    else
        plan interface sudo-requis "opérations root de l'interface (entretien, modération)"
        if confirm "Installer sudo (apt demande confirmation) ?" "$yes"; then
            apt-get install sudo || true
        fi
    fi
    if [[ -n $(missing_cmds sudo visudo) ]]; then
        step interface sudo ECHEC "absent : entretien et modération indisponibles"
        return 0
    fi
    plan interface operations-root "$ADMIN_OPS (commande fixe par opération, sans argument libre)"
    plan interface RISQUE-SANS-MOT-DE-PASSE "qui prend le compte $user lance ces opérations, dont la remise à zéro du catalogue (sauvegarde préalable), et rien d'autre"
    plan interface avec-mot-de-passe "sudo -v avant l'interface ; impossible sans mot de passe du compte ou depuis root"
    if confirm "Autoriser ces opérations à $user sans mot de passe ?" "$yes"; then nopass=yes; fi
    tmp="$(mktemp)"
    sudoers_text "$user" "$nopass" > "$tmp"
    if visudo -cf "$tmp" >/dev/null; then
        install -m 0440 -o root -g root "$tmp" "$SUDOERS"
        step interface sudoers OK "$SUDOERS"
    else
        step interface sudoers ECHEC "refusée par visudo"
    fi
    rm -f -- "$tmp"
}

# Optional publication module; never modifies the indexer configuration.
publication_crypto_ready() {
    python3 - <<'PYTHON'
import ctypes,ctypes.util
for name in dict.fromkeys(filter(None,(ctypes.util.find_library("sodium"),"libsodium.so.26","libsodium.so.23"))):
    try:
        lib=ctypes.CDLL(name)
        if lib.sodium_init()>=0 and hasattr(lib,"crypto_aead_xchacha20poly1305_ietf_encrypt") and hasattr(lib,"crypto_aead_xchacha20poly1305_ietf_decrypt"):
            raise SystemExit(0)
    except OSError:
        pass
raise SystemExit(1)
PYTHON
}

# Tor is an existing SOCKS5 service; never install or start Tor automatically.
# tor_probe HOST PORT - checks the SOCKS5 proxy (TCP, authentication, exit through Tor) and prints the endpoint
# as it is stored; exits non-zero with the reason on the standard error stream. Used by `config` and `settings-do`.
tor_probe() {
    python3 - "$1" "$2" <<'PYTOR'
import ipaddress,socket,sys,secrets,ssl,http.client,json
try:
    ip=ipaddress.ip_address(sys.argv[1]); port=int(sys.argv[2])
    if not 1<=port<=65535: raise ValueError("Port invalide")
except ValueError as e: raise SystemExit(f"Configuration : {e}")
try:
    s=socket.create_connection((str(ip),port),timeout=10)
except OSError as e: raise SystemExit(f"TCP : {e}")
try:
    with s:
        r=s.makefile("rb")
        s.sendall(b"\x05\x01\x02")
        if r.read(2)!=b"\x05\x02": raise ValueError("méthode utilisateur/mot de passe refusée")
        u=b"<torS0X>0"; pw=secrets.token_hex(32).encode()
        s.sendall(bytes([1,len(u)])+u+bytes([len(pw)])+pw)
        if r.read(2)!=b"\x01\x00": raise ValueError("authentification refusée")
        host=b"check.torproject.org"
        s.sendall(bytes([5,1,0,3,len(host)])+host+bytes([1,187]))
        h=r.read(4)
        if len(h)!=4 or h[:3]!=b"\x05\x00\x00": raise ValueError("CONNECT refusé")
        n={1:4,4:16}.get(h[3])
        if h[3]==3: n=r.read(1)[0]
        if n is None or len(r.read(n+2))!=n+2: raise ValueError("réponse tronquée")
        r.close()
        try:
            with ssl.create_default_context().wrap_socket(s,server_hostname=host.decode()) as tls:
                c=http.client.HTTPSConnection(host.decode(),timeout=20); c.sock=tls
                c.request("GET","/api/ip")
                response=c.getresponse()
                if response.status!=200 or json.loads(response.read()).get("IsTor") is not True: raise ValueError("sortie Tor non confirmée")
        except Exception as e: raise SystemExit(f"Sortie Tor : {e}")
except (OSError,ValueError,IndexError) as e: raise SystemExit(f"SOCKS5 : {e}")
print(f"[{ip}]:{port}" if ip.version==6 else f"{ip}:{port}")
PYTOR
}

# Asks for the Tor SOCKS proxy; Tor is never bypassed once set.
ask_tor() {
    local existing=off default=n host port
    if [[ -f $CONF_DIR/tor-proxy ]]; then
        existing="$(cat "$CONF_DIR/tor-proxy")"
        if [[ $existing != off ]]; then default=o; fi
    fi
    TOR_CHOICE=off
    if ! confirm "Utiliser Tor pour les connexions Nostr ?" "$default"; then return; fi
    host=127.0.0.1; port=9050
    if [[ $existing != off ]]; then
        host="${existing%:*}"; port="${existing##*:}"; host="${host#[}"; host="${host%]}"
    fi
    ask host "Adresse IP du proxy SOCKS5" "$host"
    ask port "Port du proxy SOCKS5" "$port"
    TOR_CHOICE="$(tor_probe "$host" "$port")" || die "Proxy SOCKS5 indisponible ou invalide ; configuration précédente conservée."
    step tor controle OK "$TOR_CHOICE (TCP, SOCKS5, sortie Tor ; aucun repli direct)"
    if [[ -x $VPY ]] && "$VPY" -I -c 'import websocket' >/dev/null 2>&1; then
        info "websocket-client présent dans l'environnement de l'interface."
    else
        warn "websocket-client absent : communications Nostr de l'interface via Tor indisponibles (relancer install)."
    fi
}
# Writes the Tor choice atomically (tor-proxy.new then rename).
write_tor() {
    printf '%s\n' "$TOR_CHOICE" > "$CONF_DIR/tor-proxy.new"
    chmod 644 "$CONF_DIR/tor-proxy.new"
    mv -f "$CONF_DIR/tor-proxy.new" "$CONF_DIR/tor-proxy"
}

# as_ui_user COMMAND... - runs a verification under the account of the
# interface (or the calling account), never as root.
as_ui_user() {
    local user=""
    if [[ -s $UI_USER_FILE ]]; then user="$(cat "$UI_USER_FILE")"; fi
    if [[ -z $user || $user == root ]] || ! id "$user" >/dev/null 2>&1; then user="${SUDO_USER:-}"; fi
    if [[ -z $user || $user == root ]] || ! id "$user" >/dev/null 2>&1; then user=nobody; fi
    (cd / && runuser -u "$user" -- "$@")
}

# provider_safe FILE - a signing provider must be a root-owned file that
# nobody else can replace.
provider_safe() {
    local file
    file="$(readlink -f -- "$1")" || return 1
    [[ -f $file && $(stat -c %U "$file") == root ]] || return 1
    (( (8#$(stat -c %a "$file") & 8#022) == 0 ))
}

# Offers the publication settings during install; never asks again once defined.
offer_publication() {
    local provider="" tmp=""
    rm -f -- "$CONF_DIR/publication-signing-ready"
    if ! confirm "Activer la publication NIP-35 ?" o; then
        rm -f -- "$CONF_DIR/publication-enabled"
        return
    fi
    if command -v ffprobe >/dev/null; then
        step publication ffprobe OK "$(ffprobe -version 2>/dev/null | head -n 1 | cut -d' ' -f1-3)"
    else
        if confirm "Installer ffmpeg (ffprobe : codecs, résolution, conteneur ; facultatif) ?" n; then
            apt-get install ffmpeg || step publication ffprobe ECHEC "détection par nom et NFO seulement"
        else
            step publication ffprobe IGNORE "détection par nom et NFO seulement"
        fi
    fi
    # shellcheck disable=SC2088  # « ~/ » is the literal default shown to the person, expanded later by the interface
    local torrent_dir='~/torrents' chosen_dir
    if [[ -s $CONF_DIR/publication-torrent-directory ]]; then
        IFS= read -r torrent_dir < "$CONF_DIR/publication-torrent-directory"
    fi
    while true; do
        read -r -p "Dossier par défaut des .torrent [${torrent_dir}] : " chosen_dir
        chosen_dir="${chosen_dir:-$torrent_dir}"
        # shellcheck disable=SC2088  # literal « ~/ » prefix accepted as typed
        if [[ $chosen_dir == /* || $chosen_dir == '~/'* ]]; then break; fi
        ev_err ERR.USAGE commande=publication attendu="chemin absolu ou ~/..."
    done
    printf '%s\n' "$chosen_dir" > "$CONF_DIR/publication-torrent-directory"
    chmod 644 "$CONF_DIR/publication-torrent-directory"
    step publication dossier-torrents OK "$chosen_dir"
    # Checked first: a question is asked only when something is missing.
    if [[ -s $CONF_DIR/publication-provider ]]; then
        IFS= read -r provider < "$CONF_DIR/publication-provider"
        if [[ $provider != /* || ! -x $provider ]]; then provider=""; fi
    fi
    if [[ -z $provider ]]; then provider="$(command -v nak || true)"; fi
    if [[ -n $provider ]]; then
        step publication fournisseur OK "$provider $(as_ui_user "$provider" --version 2>/dev/null | head -n 1 || true)"
    elif confirm "Installer nak v0.22.3 (absent ; SHA256 vérifié) ?" o; then
        if [[ $(uname -m) == x86_64 ]] && command -v curl >/dev/null; then
            tmp="$(mktemp)"
            if curl --fail --silent --show-error --location --proto '=https' --max-time 180 -o "$tmp" 'https://github.com/fiatjaf/nak/releases/download/v0.22.3/nak-nodb-v0.22.3-linux-amd64' \
                && echo "a0d2b7be59572cddeb63f216fd5b0d4b63f73b4a0ae2216114ffc35a3e6c4b2b  $tmp" | sha256sum -c -; then
                install -m 0755 -o root -g root "$tmp" /usr/local/bin/nak
                provider=/usr/local/bin/nak
            fi
            rm -f -- "$tmp"
        else
            step publication fournisseur ECHEC "installation automatique indisponible sur cette architecture"
        fi
    else
        ask provider "Fournisseur compatible nak (chemin absolu, vide : aucun)" ""
    fi
    if [[ $provider == /* && -x $provider ]] && ! provider_safe "$provider"; then
        ev_err ERR.REFUS regle="fournisseur:$provider doit appartenir à root et être modifiable par root seul"
        provider=""
    fi
    if [[ $provider == /* && -x $provider ]] && as_ui_user "$provider" --version; then
        printf '%s\n' "$provider" > "$CONF_DIR/publication-provider"
        chmod 644 "$CONF_DIR/publication-provider"
        if [[ -x $TUI ]] && as_ui_user "$TUI" --check-identity-provider; then
            step publication identites OK
        else
            rm -f -- "$CONF_DIR/publication-provider"
            step publication identites ECHEC "génération ou dérivation"
        fi
    else
        rm -f -- "$CONF_DIR/publication-provider"
        step publication fournisseur IGNORE "absent : création locale seulement"
    fi
    if ! publication_crypto_ready; then
        local package=""
        for candidate in libsodium23 libsodium26; do
            if apt-cache show "$candidate" >/dev/null 2>&1; then package="$candidate"; break; fi
        done
        if [[ -n $package ]] && confirm "Installer $package (NIP-49 : identités chiffrées) ?" o; then
            apt-get install "$package" || step publication libsodium ECHEC "installation de $package"
        fi
    fi
    if publication_crypto_ready; then
        step publication libsodium OK
    else
        step publication libsodium ECHEC "chiffrement NIP-49 indisponible"
    fi
    if [[ -x $VPY ]] && "$VPY" -I -c 'import qrcode, websocket; assert callable(websocket.create_connection)' >/dev/null 2>&1; then
        step publication qr OK
    else
        step publication qr ECHEC "bunker toujours possible"
    fi
    touch "$CONF_DIR/publication-enabled"
    chmod 644 "$CONF_DIR/publication-enabled"
    if [[ -x $TUI && -f $CONF_DIR/publication-provider ]]; then
        if as_ui_user "$TUI" --check-publication; then
            touch "$CONF_DIR/publication-signing-ready"
            chmod 644 "$CONF_DIR/publication-signing-ready"
        else
            step publication signature ECHEC "publication désactivée ; identités et catalogue conservés"
        fi
    fi
}

# --- qBittorrent ------------------------------------------------------------

# qbt_unit - prints the running qbittorrent-nox systemd unit, if any.
qbt_unit() {
    systemctl list-units --type=service --state=running --no-legend --plain \
        'qbittorrent-nox*' 2>/dev/null | awk 'NR==1 {print $1}'
}

# offer_qbt_restart - qBittorrent only reads its search plugins at start.
offer_qbt_restart() {
    local unit
    unit="$(qbt_unit)"
    if [[ -z $unit ]]; then
        step qbittorrent redemarrage IGNORE "aucun service qbittorrent-nox : redémarrage manuel requis"
        return 0
    fi
    plan qbittorrent redemarrage "$unit : transferts interrompus le temps du redémarrage"
    if confirm "Redémarrer $unit maintenant ?" o; then
        systemctl restart "$unit"
        step qbittorrent redemarrage OK "$unit $(systemctl is-active "$unit" || true)"
    else
        step qbittorrent redemarrage ABANDON "plus tard : systemctl restart $unit"
    fi
}

# plugin_put OWNER FILE UMASK - writes standard input to FILE as OWNER. The
# plugin directory belongs to the qBittorrent account: root never writes
# there itself and changes no owner, so that nothing this account placed in
# the directory (a symbolic link, for instance) is followed with root rights.
plugin_put() {
    local owner="$1" file="$2" mask="$3"
    if [[ -z $owner || $owner == root ]] || ! id "$owner" >/dev/null 2>&1; then
        warn "dossier du module non possédé par un compte ordinaire : rien n'a été écrit."
        return 1
    fi
    if [[ -L $file || -L $(dirname "$file") ]]; then
        warn "lien symbolique refusé : $file"
        return 1
    fi
    runuser -u "$owner" -- sh -c 'umask "$1" && cat > "$2"' sh "$mask" "$file"
}

# write_plugin_conf DIR - writes the plugin configuration (port and key),
# as the owner of the directory.
write_plugin_conf() {
    printf '{"url": "%s", "api_key": "%s"}\n' \
        "$(api_url)" "$(conf_get api_key)" \
        | plugin_put "$(stat -c %U "$1")" "$1/$NAME.json" 077
}

# remove_plugin - removes the search plugin and its configuration, as the
# owner of the directory.
remove_plugin() {
    local dir owner
    dir="$(plugin_dir)"
    if [[ -z $dir ]]; then step qbittorrent module IGNORE "non installé"; return 0; fi
    if [[ -d $dir ]]; then
        owner="$(stat -c %U "$dir")"
        if [[ $owner == root ]]; then
            rm -f -- "${dir:?}/${NAME:?}.py" "${dir:?}/${NAME:?}.json"
        else
            runuser -u "$owner" -- rm -f -- "${dir:?}/${NAME:?}.py" "${dir:?}/${NAME:?}.json"
        fi
    fi
    rm -f -- "${CONF_DIR:?}/plugin_dir"
    step qbittorrent retrait OK "redémarrage de qBittorrent requis"
}

# qbt_menu - the qBittorrent link is optional and off by default.
qbt_menu() {
    local sub dir
    while true; do
        dir="$(plugin_dir)"
        info "Liaison qBittorrent : optionnelle, désactivée par défaut."
        info "Module de recherche : ${dir:-non installé}"
        info "1 Installer ou réinstaller le module de recherche"
        info "2 Retirer le module de recherche"
        info "3 Liaison depuis l'interface (WebUI : téléchargement, mise en partage)"
        info "0 Retour"
        ask sub "Choix" "0"
        case "$sub" in
            1) (install_plugin) || warn "Module qBittorrent non installé." ;;
            2) if confirm "Retirer le module de recherche de qBittorrent ?" n; then remove_plugin; fi ;;
            3) user_config qbit || warn "Menu interrompu." ;;
            0) return 0 ;;
        esac
    done
}

plugin_dir() { cat "$CONF_DIR/plugin_dir" 2>/dev/null || true; }

# install_plugin - copies the search plugin and its configuration.
install_plugin() {
    local detected qbt_user qbt_home engines
    detected="$(ps -o user= -C qbittorrent-nox 2>/dev/null | head -n 1 | tr -d ' ')"
    ask qbt_user "Utilisateur système qui exécute qbittorrent-nox" "${detected:-qbittorrent}"
    id "$qbt_user" >/dev/null 2>&1 || { warn "utilisateur inconnu : module non installé."; return 1; }
    qbt_home="$(getent passwd "$qbt_user" | cut -d: -f6)"
    ask engines "Dossier des modules de recherche" "$qbt_home/.local/share/qBittorrent/nova3/engines"
    if [[ ! -d $engines ]]; then
        warn "$engines n'existe pas."
        confirm "Le créer maintenant ?" n || { warn "module non installé."; return 1; }
        runuser -u "$qbt_user" -- mkdir -p -- "$engines" || { warn "création impossible sous « $qbt_user » : module non installé."; return 1; }
    fi
    if [[ $(stat -c %U "$engines") != "$qbt_user" ]]; then
        warn "$engines n'appartient pas à « $qbt_user » : module non installé."
        return 1
    fi

    plugin_put "$qbt_user" "$engines/$NAME.py" 022 < "$HERE/$NAME.py" || return 1
    verify_copy "$HERE/$NAME.py" "$engines/$NAME.py"
    write_plugin_conf "$engines" || return 1
    printf '%s\n' "$engines" > "$CONF_DIR/plugin_dir"
    step qbittorrent module OK "$engines"
    offer_qbt_restart
}

# --- upgrade ----------------------------------------------------------------

# --- migration from the names used up to version 0.5.0 -----------------------

# migrate - moves an installation named "lighthouse" to the current names.
# The catalogue, the API key, the port and the relays are kept.
migrate() {
    local old_conf="$OLD_CONF_DIR/config.yaml" port key relays dir suffix owner group

    port="$(conf_get port "$old_conf")"
    key="$(conf_get api_key "$old_conf")"
    relays="$(conf_relays "$old_conf")"
    [[ -n $port && -n $key && -n $relays ]] \
        || die "configuration $old_conf illisible ou incomplète : migration impossible, rien n'a été modifié."
    [[ ! -e $CONF_DIR && ! -e $DATA_DIR ]] \
        || die "$CONF_DIR ou $DATA_DIR existe déjà : migration impossible, rien n'a été modifié."
    dir="$(cat "$OLD_CONF_DIR/plugin_dir" 2>/dev/null || true)"

    plan migrate service "arrêt et retrait de $OLD_NAME.service"
    plan migrate utilisateur "$SVC_USER créé, $OLD_NAME supprimé"
    plan migrate configuration "$OLD_CONF_DIR -> $CONF_DIR"
    plan migrate donnees "$OLD_DATA_DIR -> $DATA_DIR (base $NAME.db)"
    plan migrate installation "binaire et unité $SERVICE, service démarré"
    if [[ -n $dir && -f $dir/$OLD_NAME.py ]]; then plan migrate qbittorrent "$OLD_NAME.py -> $NAME.py dans $dir"; fi
    plan migrate conserve "clé d'API, port, relais, catalogue"
    plan migrate INTERRUPTION "recherche indisponible ; ne pas interrompre une fois lancée"
    confirm "Migrer ?" n \
        || die_refused migration-anciens-noms

    systemctl disable --now "$OLD_NAME.service" 2>/dev/null || true
    rm -f -- "${OLD_UNIT:?}"
    id "$SVC_USER" >/dev/null 2>&1 \
        || useradd_group "$SVC_USER" --system --home-dir "$DATA_DIR" --no-create-home \
                   --shell /usr/sbin/nologin

    mv -- "$OLD_DATA_DIR" "$DATA_DIR"
    for suffix in "" -wal -shm; do
        if [[ -e $DATA_DIR/$OLD_NAME.db$suffix ]]; then
            mv -- "$DATA_DIR/$OLD_NAME.db$suffix" "$DB$suffix"
        fi
    done
    chown -R "$SVC_USER":"$SVC_USER" "$DATA_DIR"

    mv -- "$OLD_CONF_DIR" "$CONF_DIR"
    PORT="$port"
    RELAYS="$relays"
    write_config "$key"

    install -m 0755 -o root -g root "$HERE/$BIN_NAME" "$BIN"
    verify_copy "$HERE/$BIN_NAME" "$BIN"
    install -m 0644 -o root -g root "$HERE/$SERVICE" "$UNIT"
    verify_copy "$HERE/$SERVICE" "$UNIT"
    systemctl daemon-reload
    systemctl enable --now "$SERVICE"
    wait_api || die "le service ne répond pas : journalctl -u $SERVICE -n 50"

    if id "$OLD_NAME" >/dev/null 2>&1; then
        userdel "$OLD_NAME" || step migrate utilisateur ECHEC "$OLD_NAME non supprimé"
    fi

    if [[ -n $dir && -f $dir/$OLD_NAME.py ]]; then
        owner="$(stat -c %U "$dir/$OLD_NAME.py")"
        group="$(stat -c %G "$dir/$OLD_NAME.py")"
        install -m 0644 -o "$owner" -g "$group" "$HERE/$NAME.py" "$dir/$NAME.py"
        if [[ -f $dir/$OLD_NAME.json ]]; then
            mv -- "$dir/$OLD_NAME.json" "$dir/$NAME.json"
        fi
        rm -f -- "${dir:?}/${OLD_NAME:?}.py"
        step migrate qbittorrent OK "$NAME"
        offer_qbt_restart
    fi
    result migrate OK
}

# --- update -----------------------------------------------------------------

# installed_version - version of the installed copy: stamped in the installed core, else (before the split of the
# core and the interface) in the installed interface; empty when neither says.
installed_version() {
    local file version=""
    for file in "$LIB_DIR/vercinggtorix_core/config.py" "$TUI"; do
        [[ -r $file ]] || continue
        version="$(sed -nE 's/^VERSION = "([0-9]+\.[0-9]+\.[0-9]+)".*/\1/p' "$file" | head -n 1)"
        [[ -n $version ]] && break
    done
    printf '%s' "$version"
}

# show_upgrade_changelog - the notes of the versions between the installed one and this one, taken from CHANGELOG.md.
show_upgrade_changelog() {
    local installed
    installed="$(installed_version)"
    info ""
    info "== Changelog : ${installed:-version installée inconnue} → $VERSION =="
    awk -v old="$installed" -v target="$VERSION" '
        function compare(a,b, x,y,i) {
            split(a,x,"."); split(b,y,".")
            for(i=1;i<=3;i++) if(x[i]+0!=y[i]+0) return (x[i]+0>y[i]+0)?1:-1
            return 0
        }
        /^## / {
            show=0
            if ($2 ~ /^\[[0-9]+\.[0-9]+\.[0-9]+\]$/) {
                v=$2; gsub(/[][]/,"",v)
                if (old=="" || compare(old,target)>=0) show=(v==target)
                else show=(compare(v,old)>0 && compare(v,target)<=0)
            }
        }
        show {print; found=1}
        END {if(!found) print "Aucune entrée de changelog correspondante."}
    ' "$HERE/CHANGELOG.md"
    info ""
}

# upgrade - replaces the binary, the systemd unit, the interface and the qBittorrent plugin of an existing
# installation; the configuration (port, API key, relays) and the database are kept unless a plan line says otherwise.
upgrade() {
    local dir legacy=no alphabets=Latin
    dir="$(plugin_dir)"

    plan upgrade binaire "$BIN"
    if [[ -e $OLD_BIN ]]; then plan upgrade suppression "$OLD_BIN"; fi
    plan upgrade service "$SERVICE (redémarré)"
    if [[ -n $dir && -f $dir/$NAME.py ]] && ! cmp -s "$HERE/$NAME.py" "$dir/$NAME.py"; then
        plan upgrade qbittorrent "$dir"
    fi
    plan upgrade interface "$TUI"
    if [[ -e $MAINT_TIMER ]]; then plan upgrade script-minuterie "copie remplacée"; fi
    if [[ -z $(conf_get admin_key_sha256) ]]; then plan upgrade cle-admin "$ADMIN_KEY_FILE créée ; clé actuelle = lecture seule"; fi
    if [[ ! -f $CONF_DIR/tor-proxy ]]; then plan upgrade tor "réglage demandé (sans réglage, aucune connexion)"; fi
    plan upgrade sauvegardes "dossiers réservés à root"
    if sudoers_outdated; then plan upgrade sudo "règle complétée : $ADMIN_OPS"; fi
    local fresh_relays=no
    if relays_fresh_needed; then fresh_relays=yes; fi
    # A catalogue of an earlier version (security tables inside, or filled before the rules of 0.31.0): test
    # migration on new files, as « db fresh » does; the old files stay, unchanged and no longer read.
    if db_has_security_tables || db_is_legacy || db_before_filter; then
        legacy=yes
        alphabets="$(service_alphabets)" || alphabets="$(ui_alphabets)"
        plan upgrade MIGRATION-TEST "nouvelles bases vierges : $DATA_DIR/test-AAAAMMJJ-HHMMSS/ ($NAME.db, security.sqlite3)"
        plan upgrade NON-REPRIS "catalogue, quarantaine, sanctions, laissez-passer, statistiques, seuils, apprentissage"
        plan upgrade repris "réglages, identités, relais configurés, alphabets, rétention, politique des rejets"
        plan upgrade conserve "anciennes bases inchangées ($DB), clés, brouillons, préférences de l'interface"
        plan upgrade alphabets "${alphabets:-aucun}"
    else
        plan upgrade conserve "configuration, clé de lecture, base"
    fi
    if [[ $fresh_relays == yes ]]; then
        plan upgrade REMISE-RELAIS "relais remis aux défauts ($DEFAULT_RELAYS), base de découverte vidée ; relais ajoutés à la main perdus"
    else
        plan upgrade conserve "relais"
    fi
    show_upgrade_changelog
    confirm "Mettre à jour vers $VERSION ?" n || { result upgrade ABANDON; return 0; }

    if [[ ! -f $CONF_DIR/tor-proxy ]]; then
        ask_tor
        write_tor
    fi
    if [[ -z $(conf_get admin_key_sha256) ]]; then
        local admin_hash
        admin_hash="$(admin_key_hash)"
        sed "s/^  api_key: .*/&\n  admin_key_sha256: $admin_hash/" "$CONF" > "$CONF.new"
        if ! grep -q "^  admin_key_sha256: $admin_hash$" "$CONF.new"; then
            rm -f -- "${CONF:?}.new"
            die "configuration non mise à jour (clé d'administration)."
        fi
        chown root:"$SVC_USER" "$CONF.new"
        chmod 0640 "$CONF.new"
        mv -f "$CONF.new" "$CONF"
    fi
    backup_dirs_migrate
    root_settings_cleanup
    if [[ $legacy == yes ]]; then
        systemctl stop "$SERVICE"
        db_fresh_run "$alphabets" || { systemctl start "$SERVICE" || true; die "migration de test échouée ; l'ancienne version reste en place."; }
    fi
    # A product that starts from nothing starts from the default relays, with no discovered relay.
    if [[ $fresh_relays == yes ]]; then
        [[ $legacy == yes ]] || systemctl stop "$SERVICE"
        relays_fresh_reset || { systemctl start "$SERVICE" || true; die "remise des relais aux défauts échouée ; rien d'autre n'a été modifié."; }
        step upgrade relais OK "défauts"
    fi
    install -m 0755 -o root -g root "$HERE/$BIN_NAME" "$BIN"
    verify_copy "$HERE/$BIN_NAME" "$BIN"
    install -m 0644 -o root -g root "$HERE/$SERVICE" "$UNIT"
    verify_copy "$HERE/$SERVICE" "$UNIT"
    systemctl daemon-reload
    restart_service
    if [[ -e $OLD_BIN ]]; then
        rm -f -- "${OLD_BIN:?}"
    fi
    step upgrade service OK "$VERSION"

    if [[ -n $dir && -f $dir/$NAME.py ]] && ! cmp -s "$HERE/$NAME.py" "$dir/$NAME.py"; then
        # Written as the owner of the directory, never by root.
        if plugin_put "$(stat -c %U "$dir")" "$dir/$NAME.py" 022 < "$HERE/$NAME.py"; then
            verify_copy "$HERE/$NAME.py" "$dir/$NAME.py"
            step upgrade qbittorrent OK "redémarrer qBittorrent si nécessaire"
        else
            step upgrade qbittorrent ECHEC
        fi
    fi

    install_tui
    apt_cleanup
    if [[ ! -s $UI_USER_FILE || ! -e $SUDOERS ]]; then setup_ui_user || true; else sudoers_refresh; fi
    # A setting that already exists is never asked again during an update:
    # it is changed with "config".
    wait_api || true
    if [[ -z $(maint_get KEEP_BACKUPS) ]]; then (backup_keep_config) || true; fi
    install_schedule_script
    fences_ensure || true
    (offer_health) || true
    if ! discovery_is_set; then (discovery_config) || true; fi
    relays_known_sync || true
    report_installed
    cmd_status
    result upgrade OK "$VERSION"
}

# Final report of an installation: versions, checks and next steps.
report_installed() {
    verify_copy "$HERE/$BIN_NAME" "$BIN"
    verify_copy "$HERE/$SERVICE" "$UNIT"
    step verification moteur OK "$VERSION"
    if [[ -f $TUI ]] && cmp -s "$TUI" <(tui_text) && core_installed_ok; then
        step verification interface OK "$VERSION"
    else
        step verification interface ECHEC
        die "interface terminal non conforme ou absente : installation incomplète."
    fi
    local dir
    dir="$(plugin_dir)"
    if [[ -n $dir && -f $dir/$NAME.py ]]; then
        verify_copy "$HERE/$NAME.py" "$dir/$NAME.py"
        step verification qbittorrent OK "$VERSION"
    else
        step verification qbittorrent IGNORE "désactivé"
    fi
    if [[ -s $UI_USER_FILE ]]; then
        step verification utilisateur-interface OK "$(cat "$UI_USER_FILE")"
    else
        step verification utilisateur-interface ECHEC "non défini : config, rubrique 9"
    fi
}

# --- install ----------------------------------------------------------------

# install : installs or updates the service and the terminal interface (root).
cmd_install() {
    need_root
    verify_release
    ensure_binary
    [[ -f $HERE/$TUI_NAME ]] || die "fichier absent : $TUI_NAME (à copier avec les autres)."
    local core_dir
    for core_dir in "${CORE_DIRS[@]}"; do [[ -f $HERE/$core_dir/__init__.py ]] || die "paquet absent : $core_dir (à copier avec les autres)."; done
    local missing
    missing="$(missing_cmds python3 systemctl useradd userdel groupdel gpasswd usermod getent install runuser stat cmp tar)"
    [[ -f $HERE/$SERVICE && -f $HERE/$NAME.py ]] || die "fichiers absents : $SERVICE ou $NAME.py (à copier avec les autres)."
    [[ -z $missing ]] || die "commandes manquantes : $missing (python3 : apt install python3)"

    [[ -f $HERE/$REQS_NAME ]] || die "fichier absent : $REQS_NAME (à copier avec les autres)."
    # The Python environment of the interface first: what follows checks
    # its libraries. Without it the service is installed all the same.
    venv_setup || warn "interface terminal indisponible tant que son environnement Python n'est pas créé."

    if needs_migration; then
        migrate
    fi
    if [[ -e $CONF ]]; then
        upgrade
        return 0
    fi

    ask_host ""
    ask_port ""
    ask_relays ""
    ask_tor

    plan install utilisateur "$SVC_USER (système, sans shell)"
    plan install binaire "$BIN"
    plan install configuration "$CONF"
    plan install cle-admin "$ADMIN_KEY_FILE (root seul)"
    plan install service "$SERVICE"
    plan install interface "$TUI"
    plan install ecoute "$(host_port "$HOST" "$PORT")"
    plan install base "$DATA_DIR"
    plan install relais "$RELAYS"
    confirm "Continuer ?" n || { result install ABANDON; return 0; }

    id "$SVC_USER" >/dev/null 2>&1 \
        || useradd_group "$SVC_USER" --system --home-dir "$DATA_DIR" --no-create-home \
                   --shell /usr/sbin/nologin
    step install utilisateur OK "$SVC_USER"
    install -m 0755 -o root -g root "$HERE/$BIN_NAME" "$BIN"
    verify_copy "$HERE/$BIN_NAME" "$BIN"
    step install binaire OK "$BIN"
    write_config "$(new_key)"
    write_tor
    mark_known_relays
    step install configuration OK "$CONF"
    install -m 0644 -o root -g root "$HERE/$SERVICE" "$UNIT"
    verify_copy "$HERE/$SERVICE" "$UNIT"
    systemctl daemon-reload
    systemctl enable --now "$SERVICE" >/dev/null 2>&1

    wait_api || { step install service ECHEC "journalctl -u $SERVICE -n 50"; die "le service ne répond pas"; }
    # The service only starts indexing once its "setup" is marked as done.
    api POST /api/setup/complete >/dev/null
    restart_service
    step install service OK "$SERVICE"
    relays_fresh_mark || warn "marque de remise des relais non écrite : la première mise à jour remettrait les relais aux défauts."
    install_tui
    setup_ui_user || true
    (reject_policy_config) || true
    (backup_keep_config) || true
    install_schedule_script
    (discovery_config) || true
    fences_ensure || true
    offer_publication
    offer_schedule
    (offer_health) || true

    report_installed
    cmd_status
    result install OK "$VERSION"
}

# --- configure --------------------------------------------------------------

# Asks for the listening address, the port, and the API key (config, rubrique API).
cmd_configure() {
    need_root
    need_installed
    info "== Configuration de VercinGGtoriX (adresse, port, clé d'API) =="
    info "Les relais se gèrent avec : ./vercinggtorix.sh relays"
    local key dir
    key="$(conf_get api_key)"
    RELAYS="$(conf_relays)"

    ask_host "$(listen_host)"
    ask_port "$(conf_get port)"
    if confirm "Générer une nouvelle clé d'API ?" n; then
        key="$(new_key)"
    fi
    confirm "Appliquer et redémarrer le service $SERVICE ?" n || { result configuration ABANDON "rien modifié"; return 0; }

    write_config "$key"
    restart_service

    dir="$(plugin_dir)"
    if [[ -n $dir && -f $dir/$NAME.json ]]; then
        # Keep the plugin in step with the port and the key.
        if write_plugin_conf "$dir"; then
            step configuration qbittorrent OK "module mis à jour"
        else
            warn "configuration du module qBittorrent non mise à jour."
        fi
    fi
    result config OK
}

# --- relays -----------------------------------------------------------------

# probe URL... - measures relays with the service binary, as the service
# user. Read-only: nothing is added or changed.
probe() {
    runuser -u "$SVC_USER" -- "$BIN" probe "$@" || true
}

# relay_counts - JSON {relay: facts}: the number of stored announcements it
# delivered (an announcement seen on several relays counts for the first
# that gave it), its last successful connection, the failures since and the
# last error. Facts only: the user decides what to keep.
relay_counts() {
    db_python "$DB" <<'PYCOUNT' 2>/dev/null || printf '{}'
import json,sqlite3,sys
db=sqlite3.connect(f"file:{sys.argv[1]}?mode=ro",uri=True,timeout=30)
facts={url:{"annonces":n} for url,n in db.execute("SELECT relay_url,count(*) FROM torrent_uploads GROUP BY relay_url")}
if db.execute("SELECT 1 FROM sqlite_master WHERE name='vcggtx_relay_health'").fetchone():
    for url,failures,error,ok,down in db.execute("SELECT url,failures,last_error,last_ok_at,down_since FROM vcggtx_relay_health"):
        facts.setdefault(url,{}).update(echecs=failures,erreur=error,succes=ok,panne=down)
print(json.dumps(facts))
PYCOUNT
}

# ui_relay_lists - the relay lists set in the interface (private messages,
# profile indexation, public diffusion, NIP-46 signer), grouped by list, one
# line per list. Only the "relays" entry of publication.json is read: nothing
# else of that file is ever printed. Same file lookup as ui_alphabets.
ui_relay_lists() {
    local user="" home="" file
    if [[ -s $UI_USER_FILE ]]; then IFS= read -r user < "$UI_USER_FILE"; fi
    if [[ $user =~ ^[a-z_][a-z0-9_-]{0,31}$ ]]; then home="$(getent passwd "$user" | cut -d: -f6)"; fi
    local found="" candidates=()
    if [[ -n $home ]]; then candidates+=("$home"); fi
    candidates+=(/root)
    # The last candidate (empty) stands for "no settings file yet": the defaults apply, unless a file exists and fails.
    for home in "${candidates[@]}" ""; do
        file="$home/.config/$NAME/publication.json"
        if [[ -z $home ]]; then
            [[ -z $found ]] && file="" || continue
        elif [[ ! -f $file || -L $file ]]; then
            continue
        else
            found=1
        fi
        VCGGTX_EVENTS="$(events_dir)" VCGGTX_MODE="$OUTPUT_MODE" python3 -I - "$file" <<'PYLISTS' && return 0
import json, os, sys
sys.path.insert(0, os.environ["VCGGTX_EVENTS"])
import events
DEFAULTS = {
    "prives": ["wss://auth.nostr1.com", "wss://relay.nostrmap.net"],
    "indexation": ["wss://profiles.nostr1.com", "wss://purplepag.es"],
    "diffusion": ["wss://nos.lol", "wss://relay.ditto.pub", "wss://relay.primal.net"],
    "recherche": [],
    "nip46": ["wss://relay.nip46.com", "wss://nrs.primal.net", "wss://auth.nostr1.com"],
}
LABELS = (("prives", "Messagerie privée"), ("indexation", "Indexation des profils"),
          ("diffusion", "Diffusion publique"), ("recherche", "Recherche (NIP-50)"), ("nip46", "Signataire NIP-46"))
try:
    cfg = {}  # no settings file yet: the defaults apply
    if sys.argv[1]:
        with open(sys.argv[1], encoding="utf-8") as source:
            cfg = json.loads(source.read(1 << 20))
    saved = cfg.get("relays")
    if saved is not None and not isinstance(saved, dict):
        raise ValueError
    out = []
    for key, label in LABELS:
        urls = (saved or {}).get(key)
        origin = "réglée"
        if urls is None:
            urls, origin = DEFAULTS[key], "défaut"
        if not isinstance(urls, list):
            raise ValueError
        clean = [u.replace("\n", " ")[:200] for u in urls if isinstance(u, str)]
        out += [("RELAIS.LISTE", {"liste": key, "origine": origin, "relais": u}) for u in clean] or [("RELAIS.LISTE", {"liste": key, "origine": origin, "relais": ""})]
    events.emit(out, os.environ["VCGGTX_MODE"])
except Exception:
    sys.exit(1)
PYLISTS
    done
    return 1
}

# Shows the relays: state, volume, outages and the lists of the interface.
show_relays() {
    local via="connexion directe"
    if [[ -f $CONF_DIR/tor-proxy && $(cat "$CONF_DIR/tor-proxy") != off ]]; then via="Tor"; fi
    VCGGTX_RELAYS="$(api GET /api/relays/)" VCGGTX_COUNTS="$(relay_counts)" VCGGTX_VIA="$via" VCGGTX_RAW="${1:-}" VCGGTX_EVENTS="$(events_dir)" VCGGTX_MODE="$OUTPUT_MODE" python3 -I - <<'PY'
import json, os, re, sys, time
sys.path.insert(0, os.environ["VCGGTX_EVENTS"])
import events
words = {"connected": "connecté", "disconnected": "déconnecté", "connecting": "connexion", "error": "injoignable"}
tor = os.environ.get("VCGGTX_VIA") == "Tor"
raw = os.environ.get("VCGGTX_RAW") == "raw"

def cause(text):
    """Short French cause of a connection error; the raw text stays available on request."""
    low = text.lower()
    status = re.search(r"http response status: (\d{3})", low)
    if status:
        return "réponse HTTP " + status.group(1)
    if "host unreachable" in low:
        return "hôte injoignable" + (" (proxy)" if "proxy" in low else "")
    if "refused by the proxy" in low:
        return "refusé par le proxy"
    if "timed out" in low or "timeout" in low or "deadline exceeded" in low:
        return "délai dépassé" + (" (Tor)" if tor else "")
    if "connection refused" in low:
        return "connexion refusée"
    if "no such host" in low:
        return "nom introuvable"
    if "certificate" in low or "tls" in low or "x509" in low:
        return "erreur TLS"
    return "autre erreur" if text else ""

def span(seconds):
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{minutes} min"
    if minutes < 2880:
        return f"{minutes // 60} h {minutes % 60:02d}"
    return f"{minutes // 1440} j {minutes % 1440 // 60} h"

try:
    facts = json.loads(os.environ.get("VCGGTX_COUNTS") or "{}")
except ValueError:
    facts = {}
out, details = [("RELAIS.VIA", {"via": os.environ.get("VCGGTX_VIA", "")})], []
for relay in json.loads(os.environ["VCGGTX_RELAYS"] or "[]") or []:
    f = facts.get(relay["url"], {})
    ok = time.strftime("%d/%m/%Y %H:%M", time.localtime(f["succes"])) if f.get("succes") else "jamais"
    down = tries = why = ""
    if f.get("echecs"):
        since = f.get("panne") or 0
        down = span(time.time() - since) if since else ""
        tries = f["echecs"]
        why = cause(str(f.get("erreur", "")))
        details.append((relay["url"], str(f.get("erreur", ""))))
    out.append(("RELAIS.ETAT", {"relais": relay["url"], "etat": words.get(relay["status"], relay["status"]), "annonces": f.get("annonces", 0),
                                "reussie": ok, "panne": down, "essais": tries, "cause": why}))
if raw:
    out = [("RELAIS.ERREUR", {"relais": url, "texte": text[:300]}) for url, text in details]
events.emit(out, os.environ["VCGGTX_MODE"])
PY
    if [[ ${1:-} != raw ]]; then
        ui_relay_lists || ev_err ERR.ALERTE operation=show_relays detail=listes-interface-illisibles
    fi
}

# idle_relays - relays that never answered since their follow-up began and
# delivered no stored announcement: one URL per line.
idle_relays() {
    VCGGTX_WANTED="$RELAYS" VCGGTX_COUNTS="$(relay_counts)" python3 - <<'PY'
import json, os
try:
    facts = json.loads(os.environ.get("VCGGTX_COUNTS") or "{}")
except ValueError:
    facts = {}
for url in os.environ["VCGGTX_WANTED"].split():
    f = facts.get(url, {})
    if f.get("echecs") and not f.get("succes") and not f.get("annonces"):
        print(url)
PY
}

# wait_relays - after a restart every relay is noted "déconnecté" until its
# connection is back: waits, at most 30 s, for the first one to answer, so
# that the list shown next is not the state written when the service stopped.
wait_relays() {
    for _ in $(seq 1 15); do
        if api GET /api/relays/ 2>/dev/null | grep -q '"status":"connected"'; then return 0; fi
        sleep 2
    done
    step relais connexion IGNORE "aucun relais reconnecté après 30 s ; reprise en arrière-plan ; voir status"
}

# --- découverte de relais (NIP-66), sans rien ajouter seule ---------------

readonly MONITORS_FILE="$CONF_DIR/monitors"
readonly DISCOVERY_FILE="$CONF_DIR/discovery"
readonly PROPOSALS_FILE="$DATA_DIR/relay-proposals.json"
readonly REFUSED_FILE="$DATA_DIR/relay-refused.tsv"
# nostr.watch (Amsterdam): the only monitor key verified in the NIP-66 documents; the default for now.
readonly DEFAULT_MONITOR="9bbbb845e5b6c831c29789900769843ab43bb5047abe697870cb50b6fc9bf923"

# monitors_csv - the monitor keys chosen by the user (one per line, 64 hex
# characters), comma separated. No list is shipped: NIP-66 names no monitor.
monitors_csv() {
    [[ -f $MONITORS_FILE ]] || return 0
    grep -Eix '[0-9a-f]{64}' "$MONITORS_FILE" | tr 'A-F' 'a-f' | sort -u | paste -sd, -
}

# monitor_key_from_input TEXT - the 64-character hexadecimal public key of a
# monitor, from that key, an npub or an nprofile (NIP-19, bech32 checksum
# verified). Prints nothing when the text is none of them.
monitor_key_from_input() {
    python3 -I - "$1" <<'PYKEY'
import re, sys
text = sys.argv[1].strip().lower()
if text.startswith("nostr:"):
    text = text[6:]
if re.fullmatch(r"[0-9a-f]{64}", text):
    print(text); raise SystemExit
CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
def polymod(values):
    chk = 1
    for v in values:
        top = chk >> 25
        chk = (chk & 0x1ffffff) << 5 ^ v
        for i, g in enumerate((0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3)):
            if (top >> i) & 1:
                chk ^= g
    return chk
try:
    if not re.fullmatch(r"(npub|nprofile)1[" + CHARSET + "]{6,}", text) or len(text) > 400:
        raise ValueError
    hrp, data = text.rsplit("1", 1)
    values = [CHARSET.index(c) for c in data]
    if polymod([ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp] + values) != 1:
        raise ValueError
    acc = bits = 0
    raw = bytearray()
    for v in values[:-6]:
        acc = acc << 5 | v; bits += 5
        while bits >= 8:
            bits -= 8; raw.append(acc >> bits & 255)
    raw = bytes(raw)
    if hrp == "npub":
        key = raw if len(raw) == 32 else b""
    else:
        key, pos = b"", 0
        while pos + 2 <= len(raw):
            kind, length = raw[pos], raw[pos + 1]
            if kind == 0 and length == 32 and pos + 2 + 32 <= len(raw):
                key = raw[pos + 2:pos + 34]; break
            pos += 2 + length
    if len(key) == 32:
        print(key.hex())
except ValueError:
    pass
PYKEY
}

# monitor_add INPUT - adds a monitor (hexadecimal key, npub or nprofile).
monitor_add() {
    local key
    key="$(monitor_key_from_input "$1")"
    if [[ ! $key =~ ^[0-9a-f]{64}$ ]]; then
        warn "clé invalide : 64 caractères hexadécimaux, npub ou nprofile attendus."
        return 1
    fi
    install -d -m 755 "$CONF_DIR" 2>/dev/null || true
    if grep -qix "$key" "$MONITORS_FILE" 2>/dev/null; then step moniteur ajout IGNORE "déjà présent"; return 0; fi
    printf '%s\n' "$key" >> "$MONITORS_FILE"
    chmod 644 "$MONITORS_FILE"
    step moniteur ajout OK
}

# monitor_remove KEY - removes a monitor.
monitor_remove() {
    local key tmp
    key="$(printf '%s' "$1" | tr 'A-F' 'a-f')"
    [[ $key =~ ^[0-9a-f]{64}$ ]] || { warn "clé invalide."; return 1; }
    grep -qix "$key" "$MONITORS_FILE" 2>/dev/null || { warn "ce moniteur n'est pas dans la liste."; return 1; }
    tmp="$(mktemp)"
    { grep -vix "$key" "$MONITORS_FILE" || true; } > "$tmp"
    cat "$tmp" > "$MONITORS_FILE"
    rm -f -- "${tmp:?}"
    step moniteur retrait OK
}

# Menu of the NIP-66 monitors (add by npub/nprofile/hex, remove).
relays_monitors_menu() {
    local choice key n
    local -a keys
    while true; do
        mapfile -t keys < <(grep -Eix '[0-9a-f]{64}' "$MONITORS_FILE" 2>/dev/null | tr 'A-F' 'a-f' | sort -u)
        info ""
        info "Moniteurs NIP-66 (clés publiques) : la découverte ne lit que ceux-là."
        if (( ${#keys[@]} == 0 )); then info "  aucun"; fi
        for n in "${!keys[@]}"; do info "  $((n+1))  ${keys[n]}"; done
        info "  a  ajouter une clé (hexadécimal, npub ou nprofile)   s  retirer par numéro   0  retour"
        ask choice "Action" "0"
        case "$choice" in
            a)
                ask key "Clé publique du moniteur" ""
                monitor_add "$key" || true
                ;;
            s)
                ask n "Numéro à retirer" "0"
                if [[ $n =~ ^[1-9][0-9]{0,3}$ ]] && (( n <= ${#keys[@]} )); then monitor_remove "${keys[n-1]}"; fi
                ;;
            0|q) return 0 ;;
            *) ev_err ERR.USAGE commande=choix attendu="entrée du menu" ;;
        esac
    done
}

# --- the discovery is a task of the service (background, all the time, through Tor if set) ---------
# The service writes its state next to the database (relay-*.json*); the script and the interface
# show it and carry out the decisions of the user. Nothing is added to a list without him.

# discovery_state - yes or no (default yes).
discovery_state() {
    local value=""
    if [[ -r $DISCOVERY_FILE ]]; then value="$(head -n 1 "$DISCOVERY_FILE")"; fi
    if [[ ${value,,} == no ]]; then printf no; else printf yes; fi
}

discovery_is_set() { [[ -s $DISCOVERY_FILE ]]; }

# discovery_set yes|no - the service reads it again within a minute.
discovery_set() {
    install -d -m 750 -o root -g "$SVC_USER" "$CONF_DIR" 2>/dev/null || true
    printf '%s\n' "$1" > "$DISCOVERY_FILE"
    chmod 644 "$DISCOVERY_FILE"
}

# discovery_config - asked once, by the installation or the update that introduces the setting.
discovery_config() {
    if confirm "Activer la découverte de relais NIP-66 (propose, n'intègre rien sans décision) ?" o; then
        discovery_set yes
        if [[ -z $(monitors_csv) ]]; then
            printf '%s\n' "$DEFAULT_MONITOR" > "$MONITORS_FILE"
            chmod 644 "$MONITORS_FILE"
            step decouverte moniteur OK "nostr.watch $DEFAULT_MONITOR"
        fi
    else
        discovery_set no
        step decouverte etat OK desactivee
    fi
}

# discovery_state_file FILE - creates a state file readable by the group of the service.
discovery_state_file() {
    [[ -e $1 ]] || (umask 027; : > "$1")
    chown root:"$SVC_USER" "$1"
    chmod 0640 "$1"
}

# relays_ui_run ARGS... - runs the interface for an option that changes its own settings, under the
# account of the interface (never as root).
relays_ui_run() {
    local user="" home=""
    if [[ -s $UI_USER_FILE ]]; then user="$(cat "$UI_USER_FILE")"; fi
    if [[ -z $user || $user == root ]] || ! id "$user" >/dev/null 2>&1; then user="${SUDO_USER:-root}"; fi
    home="$(getent passwd "$user" | cut -d: -f6)"
    (cd / && runuser -u "$user" -- env HOME="$home" "$TUI" "$@")
}

relays_ui_add() { relays_ui_run --add-relay "$1" "$2"; }

# relays_known_sync - keeps next to the database the addresses of the other lists of the user (read by the
# service: a relay that is already in one of them is not a candidate of the discovery).
relays_known_sync() {
    local tmp
    [[ -d $DATA_DIR ]] || return 0
    tmp="$(mktemp)"
    relays_ui_run --list-relays > "$tmp" 2>/dev/null || { rm -f -- "${tmp:?}"; return 0; }
    discovery_state_file "$DATA_DIR/relay-known.tsv"
    cat "$tmp" > "$DATA_DIR/relay-known.tsv"
    rm -f -- "${tmp:?}"
}

# relay_list_change add|remove|default LIST [URL] - one logic for every list: the catalogue (configuration
# of the service, restart) and the lists of the interface (its own settings).
relay_list_change() {
    local action="$1" group="$2" url="${3:-}" other kept
    case "$group" in catalogue|prives|indexation|diffusion|recherche|nip46) ;; *) warn "liste inconnue : $group"; return 1 ;; esac
    case "$action" in add|remove|default) ;; *) warn "action inconnue : $action"; return 1 ;; esac
    if [[ $action != default ]] && ! valid_relay "$url"; then warn "adresse invalide : wss://… attendu."; return 1; fi
    if [[ $group == catalogue ]]; then
        RELAYS="$(conf_relays)"
        case "$action" in
            add)
                if [[ " $RELAYS " == *" $url "* ]]; then step relais ajout IGNORE "déjà dans la liste"; return 0; fi
                RELAYS="${RELAYS:+$RELAYS }$url" ;;
            remove)
                if [[ " $RELAYS " != *" $url "* ]]; then warn "ce relais n'est pas dans la liste."; return 1; fi
                if [[ $RELAYS == "$url" ]]; then warn "impossible : c'est le dernier relais."; return 1; fi
                kept=""
                for other in $RELAYS; do [[ $other == "$url" ]] || kept="${kept:+$kept }$other"; done
                RELAYS="$kept" ;;
            default) RELAYS="$DEFAULT_RELAYS" ;;
        esac
        apply_relays
    else
        case "$action" in
            add) relays_ui_run --add-relay "$group" "$url" ;;
            remove) relays_ui_run --remove-relay "$group" "$url" ;;
            default) relays_ui_run --reset-relays "$group" ;;
        esac
        relays_known_sync
    fi
}

# relays_pending_tsv - the proposals waiting (list, address, reason, date, torrents brought when the relay is
# read as a candidate), without those already in a list. Tab separated.
relays_pending_tsv() {
    [[ -s $PROPOSALS_FILE ]] || return 0
    VCGGTX_FILE="$PROPOSALS_FILE" VCGGTX_CATALOGUE="$(conf_relays)" VCGGTX_UILISTS="$(relays_ui_run --list-relays 2>/dev/null || true)" \
        VCGGTX_COUNTS="$(relay_counts)" python3 -I - <<'PYPEND'
import json, os, time
try:
    waiting = json.load(open(os.environ["VCGGTX_FILE"], encoding="utf-8"))
    counts = json.loads(os.environ.get("VCGGTX_COUNTS") or "{}")
except (OSError, ValueError):
    raise SystemExit
present = {("catalogue", u.rstrip("/").lower()) for u in os.environ["VCGGTX_CATALOGUE"].split()}
for line in os.environ["VCGGTX_UILISTS"].splitlines():
    group, _, url = line.partition("\t")
    present.add((group, url.rstrip("/").lower()))
for p in waiting if isinstance(waiting, list) else []:
    try:
        group, url = str(p["group"]), str(p["url"])
        if (group, url.rstrip("/").lower()) in present:
            continue
        brought = counts.get(url, {}).get("annonces") if isinstance(counts.get(url), dict) else None
        since = time.strftime("%d/%m/%y", time.localtime(int(p.get("since", 0))))
        why = " ".join(str(p.get("why", "")).split())[:200]
        print("\t".join((group, url, why, since, "" if brought is None else str(brought))))
    except (KeyError, TypeError, ValueError):
        continue
PYPEND
}

# relays_proposal_drop LIST URL - removes a proposal from the waiting ones.
relays_proposal_drop() {
    [[ -f $PROPOSALS_FILE ]] || return 0
    VCGGTX_FILE="$PROPOSALS_FILE" python3 -I - "$1" "$2" <<'PYDROP'
import json, os, sys
path = os.environ["VCGGTX_FILE"]
try:
    waiting = json.load(open(path, encoding="utf-8"))
except (OSError, ValueError):
    raise SystemExit
kept = [p for p in waiting if not (isinstance(p, dict) and p.get("group") == sys.argv[1] and p.get("url") == sys.argv[2])]
with open(path, "w", encoding="utf-8") as handle:
    json.dump(kept, handle, ensure_ascii=False)
PYDROP
}

# relay_candidate_id URL - the identifier of a relay the service reads as a candidate (nothing otherwise).
relay_candidate_id() {
    VCGGTX_URL="$1" VCGGTX_CURRENT="$(api GET /api/relays/ 2>/dev/null)" python3 -I - <<'PYCAND'
import json, os
try:
    for relay in json.loads(os.environ["VCGGTX_CURRENT"] or "[]") or []:
        if relay.get("url") == os.environ["VCGGTX_URL"] and relay.get("preset") == "candidate":
            print(relay["id"])
except ValueError:
    pass
PYCAND
}

# relay_decide accept|refuse LIST URL - the decision of the user on a proposal.
relay_decide() {
    local action="$1" group="$2" url="$3" candidate
    case "$group" in catalogue|prives|indexation|diffusion|recherche) ;; *) warn "liste inconnue : $group"; return 1 ;; esac
    valid_relay "$url" || { warn "adresse invalide."; return 1; }
    case "$action" in
        accept)
            if [[ $group == catalogue ]]; then
                relay_list_change add catalogue "$url" || return 1
            else
                relays_ui_add "$group" "$url" || { warn "ajout impossible dans la liste de l'interface."; return 1; }
                relays_known_sync
            fi
            step relais ajout OK "$url $group" ;;
        refuse)
            discovery_state_file "$REFUSED_FILE"
            printf '%s\t%s\n' "$group" "$url" >> "$REFUSED_FILE"
            if [[ $group == catalogue ]]; then
                candidate="$(relay_candidate_id "$url")"
                if [[ -n $candidate ]]; then
                    api DELETE "/api/relays/$candidate" >/dev/null || true
                    restart_service
                    step relais candidat OK "retiré, catalogue conservé"
                fi
            fi
            step relais refus OK "$url $group" ;;
        *) warn "action inconnue : $action"; return 1 ;;
    esac
    relays_proposal_drop "$group" "$url"
}

# cmd_relays_do ACTION ARGS... - the decisions of the user, without question: what the interface asks of root
# (operation « relays »). Every argument is checked again here.
# cmd_settings_do NAME ARGS... - the system settings of the interface (Outils > Paramètres), each one a fixed,
# non-interactive operation, checked again here. Started by root only (through the sudo rule of the
# interface: « vercinggtorix --admin settings »). What would widen the privileges of the interface is
# NOT settable from it: the interface account and its sudo rule, a Tor setting « off », an API
# address outside the loopback (all stay in `config`, as root).
cmd_settings_do() {
    need_root
    need_installed
    local name="${1:-}"
    shift || true
    case "$name" in
        tor)
            local endpoint="${1:-}" host port
            [[ $endpoint =~ ^(\[[0-9a-fA-F:.]+\]|[0-9.]+):([0-9]{1,5})$ ]] || die "tor : adresse:port attendus (« off » ne se règle pas depuis l'interface)."
            host="${BASH_REMATCH[1]}"; port="${BASH_REMATCH[2]}"; host="${host#[}"; host="${host%]}"
            TOR_CHOICE="$(tor_probe "$host" "$port")" || die "Proxy SOCKS5 indisponible ou invalide ; configuration précédente conservée."
            write_tor && restart_service
            result settings OK "tor $TOR_CHOICE (aucun repli direct)" ;;
        schedule)
            local frequency="${1:-}" dir="${2:-}" compact="${3:-}" check
            if [[ $frequency == no ]]; then
                disable_schedule
                local keep_backups; keep_backups="$(maint_get KEEP_BACKUPS)"
                printf 'SCHEDULE=no\n' > "$MAINT_CONF"
                if [[ -n $keep_backups ]]; then maint_set KEEP_BACKUPS "$keep_backups"; fi
                result settings OK "entretien désactivé (sauvegardes conservées)"
                return 0
            fi
            if [[ $frequency != daily && $frequency != weekly && $frequency != monthly ]]; then
                [[ $frequency =~ ^[A-Za-z0-9\ ,.*:/~+-]+$ && ${#frequency} -le 100 ]] || die_refused schedule-expression
                check="$(systemd-analyze calendar --iterations=1 "$frequency" 2>&1)" || die "schedule : expression invalide pour systemd : $check"
            fi
            [[ $dir =~ ^/[A-Za-z0-9._/-]+$ ]] || die "schedule : chemin absolu attendu (lettres, chiffres, . _ - /)."
            [[ $compact == yes || $compact == no ]] || die "schedule : compactage yes ou no."
            apply_schedule "$frequency" "$dir" "$compact" ;;
        keep)
            [[ ${1:-} =~ ^[0-9]{1,3}$ ]] || die "keep : nombre entier de 0 à 999."
            maint_set KEEP_BACKUPS "$1"
            result settings OK "sauvegardes conservées $1 (0 = toutes)" ;;
        rejects)
            [[ ${1:-} =~ ^[0-9]{1,7}$ && ${2:-} =~ ^[0-9]{1,5}$ ]] || die "rejects : deux nombres entiers (refus par relais et par jour, jours de conservation)."
            db_python "$DB" "$1" "$2" <<'PYSET'
import sqlite3,sys
with sqlite3.connect(sys.argv[1],timeout=30) as db:
    db.execute("CREATE TABLE IF NOT EXISTS vcggtx_reject_policy(id INTEGER PRIMARY KEY CHECK(id=1),relay_daily INTEGER NOT NULL CHECK(relay_daily>=0),unverified_days INTEGER NOT NULL CHECK(unverified_days>=0),quarantine_days INTEGER NOT NULL CHECK(quarantine_days>=0))")
    row=db.execute("SELECT quarantine_days FROM vcggtx_reject_policy WHERE id=1").fetchone()
    db.execute("INSERT OR REPLACE INTO vcggtx_reject_policy VALUES(1,?,?,?)",(int(sys.argv[2]),int(sys.argv[3]),row[0] if row else 0))
import os; sys.path.insert(0, os.environ["VCGGTX_EVENTS"]); import events; events.emit([("OP.ETAPE", {"operation": "rejets", "etape": "politique", "etat": "OK", "detail": "purge lors de l'entretien automatique"})], os.environ["VCGGTX_MODE"])
PYSET
            ;;
        retention)
            [[ ${1:-} =~ ^[0-9]{1,9}$ ]] || die "retention : nombre de secondes (0 = illimitée)."
            db_python "$DB" "$1" <<'PYSET'
import sqlite3,sys
with sqlite3.connect(sys.argv[1],timeout=30) as db:
    db.execute("UPDATE vcggtx_retention SET seconds=? WHERE id=1",(int(sys.argv[2]),))
import os; sys.path.insert(0, os.environ["VCGGTX_EVENTS"]); import events; events.emit([("OP.ETAPE", {"operation": "rétention", "etape": "enregistrée", "etat": "OK", "detail": "purge après sauvegarde lors de l'entretien quotidien"})], os.environ["VCGGTX_MODE"])
PYSET
            ;;
        api)
            local key regen="${3:-no}"
            [[ ${1:-} == 127.0.0.1 || ${1:-} == ::1 ]] || die "api : adresse de la boucle locale seulement (une autre adresse se règle avec « config », en root)."
            [[ ${2:-} =~ ^[0-9]+$ ]] && (( $2 >= 1024 && $2 <= 65535 )) || die "api : port de 1024 à 65535."
            [[ $regen == yes || $regen == no ]] || die "api : nouvelle clé yes ou no."
            key="$(conf_get api_key)"
            if [[ $regen == yes || -z $key ]]; then key="$(new_key)"; fi
            RELAYS="$(conf_relays)"; HOST="$1"; PORT="$2"
            write_config "$key"
            restart_service
            local plugin; plugin="$(plugin_dir)"
            if [[ -n $plugin && -f $plugin/$NAME.json ]]; then write_plugin_conf "$plugin" || warn "configuration du module qBittorrent non mise à jour."; fi
            result settings OK "api $HOST:$PORT$([[ $regen == yes ]] && echo ' · nouvelle clé de lecture')" ;;
        *) die "réglage inconnu : $name" ;;
    esac
}

# relays-do : root operations on relays called by the interface.
cmd_relays_do() {
    need_root
    need_installed
    local action="${1:-}"
    shift || true
    case "$action" in
        accept|refuse) relay_decide "$action" "${1:-}" "${2:-}" ;;
        sync) relays_known_sync ;;
        forget-refused) discovery_state_file "$REFUSED_FILE"; : > "$REFUSED_FILE"; step relais refus-oubliés OK "proposables de nouveau" ;;
        list-add) relay_list_change add "${1:-}" "${2:-}" ;;
        list-remove) relay_list_change remove "${1:-}" "${2:-}" ;;
        list-default) relay_list_change default "${1:-}" ;;
        monitor-add) monitor_add "${1:-}" ;;
        monitor-remove) monitor_remove "${1:-}" ;;
        discovery)
            case "${1:-}" in
                on) discovery_set yes; step découverte activation OK ;;
                off) discovery_set no; step découverte désactivation OK ;;
                *) die "discovery : on ou off" ;;
            esac ;;
        *) die "opération inconnue : $action" ;;
    esac
}

# discover_check - ONE pass in the foreground, read only (nothing is written, nothing is added anywhere),
# through the same connection as the service (Tor if set). Prints a short numbered account.
discover_check() {
    need_root
    need_installed
    local monitors sources known sample="${1:-5}"
    [[ $sample =~ ^[1-9][0-9]{0,2}$ ]] || die_usage "relays check $sample" "nombre de relais à tester, 1 à 999 (5 par défaut)"
    monitors="$(monitors_csv)"
    if [[ -z $monitors ]]; then
        ev_err ERR.ECHEC operation=discover_check cause=aucun-moniteur
        return 1
    fi
    sources="$(conf_relays | tr ' ' '\n' | grep -E '^wss?://' | head -8 | paste -sd, -)"
    known="$( { conf_relays | tr ' ' '\n'; relays_ui_run --list-relays 2>/dev/null | cut -f2; } | grep -E '^wss?://' | sort -u | paste -sd, -)"
    runuser -u "$SVC_USER" -- env VCGGTX_OUTPUT="$OUTPUT_MODE" "$BIN" discover --report "$sample" "$monitors" "$sources" "$known"
}

# relays_proposals_review - the proposals waiting, one by one.
relays_proposals_review() {
    local group url why since brought label answer snapshot
    snapshot="$(mktemp)"
    relays_pending_tsv > "$snapshot"
    if [[ ! -s $snapshot ]]; then
        step propositions liste IGNORE "aucune en attente"
        rm -f -- "${snapshot:?}"
        return 0
    fi
    # Read on descriptor 3: the answers come from the keyboard, and the decisions rewrite the real file.
    while IFS=$'\t' read -r -u 3 group url why since brought; do
        case "$group" in
            catalogue) label="la liste du catalogue" ;;
            diffusion) label="la diffusion publique" ;;
            prives) label="la messagerie privée" ;;
            recherche) label="la recherche" ;;
            *) continue ;;
        esac
        info ""
        info "$url → $label"
        info "  $why (proposé le $since)"
        if [[ -n $brought ]]; then info "  Torrents apportés par ce relais depuis qu'il est lu : $brought"; fi
        ask answer "Ajouter (o), refuser (r), garder en attente (Entrée)" ""
        case "$answer" in
            o|O) relay_decide accept "$group" "$url" || true ;;
            r|R) relay_decide refuse "$group" "$url" || true ;;
        esac
    done 3< "$snapshot"
    rm -f -- "${snapshot:?}"
}

# relays_lists_menu - every list of relays, one logic.
relays_lists_menu() {
    local choice group label action url n
    local -a entries
    while true; do
        local lists
        lists="$(relays_ui_run --list-relays 2>/dev/null || true)"
        info ""
        info "Listes de relais"
        info "  1 - Catalogue NIP-35 : $(conf_relays | wc -w) relais"
        info "  2 - Messagerie privée : $(printf '%s\n' "$lists" | grep -c '^prives	' || true) relais"
        info "  3 - Indexation des profils : $(printf '%s\n' "$lists" | grep -c '^indexation	' || true) relais"
        info "  4 - Diffusion publique : $(printf '%s\n' "$lists" | grep -c '^diffusion	' || true) relais"
        info "  5 - Recherche (NIP-50) : $(printf '%s\n' "$lists" | grep -c '^recherche	' || true) relais"
        info "  6 - Signataire distant NIP-46 : $(printf '%s\n' "$lists" | grep -c '^nip46	' || true) relais"
        info "  0 - Retour"
        ask choice "Liste" "0"
        case "$choice" in
            1) group=catalogue; label="Catalogue NIP-35" ;;
            2) group=prives; label="Messagerie privée" ;;
            3) group=indexation; label="Indexation des profils" ;;
            4) group=diffusion; label="Diffusion publique" ;;
            5) group=recherche; label="Recherche (NIP-50)" ;;
            6) group=nip46; label="Signataire distant NIP-46" ;;
            0|q) return 0 ;;
            *) ev_err ERR.USAGE commande=choix attendu="entrée du menu"; continue ;;
        esac
        while true; do
            if [[ $group == catalogue ]]; then
                read -r -a entries <<< "$(conf_relays)"
            else
                mapfile -t entries < <(relays_ui_run --list-relays 2>/dev/null | awk -F'\t' -v g="$group" '$1==g {print $2}')
            fi
            info ""
            info "$label"
            if (( ${#entries[@]} == 0 )); then info "  aucun"; fi
            for n in "${!entries[@]}"; do info "  $((n+1))  ${entries[n]}"; done
            info "  a - Ajouter un relais   s - Retirer un relais (par numéro)   d - Valeurs par défaut   0 - Retour"
            ask action "Action" "0"
            case "$action" in
                a)
                    ask url "Adresse du relais (wss://...)" ""
                    if ! valid_relay "$url"; then ev_err ERR.USAGE commande=adresse attendu="URL de relais ws:// ou wss://"
                    else
                        if [[ $group == catalogue ]]; then probe "$url"; confirm "Ajouter $url ?" n || continue; fi
                        relay_list_change add "$group" "$url" || true
                    fi ;;
                s)
                    ask n "Numéro du relais" "0"
                    if [[ $n =~ ^[1-9][0-9]{0,5}$ ]] && (( n <= ${#entries[@]} )); then
                        confirm "Retirer ${entries[n-1]} ?" n && { relay_list_change remove "$group" "${entries[n-1]}" || true; }
                    fi ;;
                d)
                    confirm "Rétablir les valeurs par défaut de cette liste ?" n && { relay_list_change default "$group" || true; } ;;
                0|q) break ;;
                *) ev_err ERR.USAGE commande=choix attendu="entrée du menu" ;;
            esac
        done
    done
}

# relays : menu of the relay lists and of the discovery (root).
cmd_relays() {
    need_root
    need_installed
    local choice relay kept other index idle
    RELAYS="$(conf_relays)"

    while true; do
        info ""
        show_relays
        info ""
        local monitor_count state_label pending
        monitor_count="$(monitors_csv | tr ',' '\n' | grep -c . || true)"
        if [[ $(discovery_state) == yes ]]; then
            if discovery_is_set; then state_label="Activée"; else state_label="Activée (défaut)"; fi
        else
            state_label="Désactivée"
        fi
        pending="$(relays_pending_tsv | grep -c . || true)"
        info "  1 - Gérer les listes de relais : ajouter, retirer, valeurs par défaut"
        info "  2 - Découverte de relais (NIP-66) : $state_label"
        info "  3 - Suivi de la découverte"
        info "  4 - Propositions en attente : $pending"
        info "  5 - Moniteurs NIP-66 : $monitor_count"
        info "  6 - Mesurer les relais configurés"
        info "  7 - Relais jamais joignables et sans annonce en base"
        info "  8 - Dernières erreurs des relais en panne"
        info "  9 - Contrôle rapide de la découverte : 5 relais testés, lecture seule"
        info "  h - Aide"
        info "  0 - Retour"
        ask choice "Action" "0"
        case "$choice" in
            1|l) relays_lists_menu ;;
            2|d)
                if [[ $(discovery_state) == yes ]]; then
                    confirm "Désactiver la découverte de relais ?" n && { discovery_set no; step relais decouverte OK desactivee; }
                else
                    confirm "Activer la découverte de relais ?" o && { discovery_set yes; step relais decouverte OK activee; }
                fi ;;
            3|s) relays_ui_run --discovery-report --sortie "$OUTPUT_MODE" ;;
            9|v) discover_check || true ;;
            4|p) relays_proposals_review ;;
            5|n) relays_monitors_menu ;;
            6|m)
                # shellcheck disable=SC2086  # one argument per relay
                probe $RELAYS
                ;;
            7|r)
                idle="$(idle_relays)"
                if [[ -z $idle ]]; then
                    step relais inactifs IGNORE aucun
                    continue
                fi
                kept="$RELAYS"
                for relay in $idle; do
                    if [[ $kept == "$relay" ]]; then
                        step relais retrait IGNORE "$relay : dernier relais"
                    elif confirm "Retirer $relay de la liste ?" n; then
                        other=""
                        for index in $kept; do
                            [[ $index == "$relay" ]] || other="${other:+$other }$index"
                        done
                        kept="$other"
                    fi
                done
                if [[ $kept != "$RELAYS" ]]; then
                    RELAYS="$kept"
                    apply_relays
                fi
                ;;
            8|e)
                show_relays raw
                ;;
            h|aide)
                info ""
                info "Usage : vercinggtorix.sh relays [check [N]]"
                info ""
                info "Entrées du menu."
                info "  1  listes de relais : catalogue (redémarrage à l'application) et listes de l'interface"
                info "     (messagerie privée, profils, diffusion, recherche, NIP-46) ; mêmes réglages que l'interface"
                info "  2  découverte NIP-66 : activation ; tâche de fond du service, un candidat à la fois,"
                info "     par Tor si réglé, jamais contourné ; elle propose et n'ajoute rien"
                info "  3  suivi : état de la passe, relais candidats lus avec leur nombre réel de torrents, historique"
                info "  4  propositions : ajouter à la liste concernée, refuser (n'est plus proposé), garder en attente"
                info "  5  moniteurs NIP-66 : clé publique (hexadécimal, npub ou nprofile) ; défaut : nostr.watch"
                info "  6  mesure des relais configurés ; lecture seule"
                info "  7  relais jamais joignables et sans annonce en base"
                info "  8  dernières erreurs des relais en panne"
                info "  9  contrôle rapide de la découverte (relays check) ; lecture seule"
                info "Passes espacées par la fréquence annoncée par les moniteurs (une heure à défaut)."
                info "NIP-11 ne prévoit aucun champ sur Tor ni sur les proxys : la fiche dit seulement si le relais"
                info "exige une authentification, un paiement ou une condition d'écriture."
                ;;
            0|q) break ;;
            *) ev_err ERR.USAGE commande=choix attendu="entrée du menu" ;;
        esac
    done
}

# --- status -----------------------------------------------------------------

# status : state of the service, the index and the relays (root).
cmd_status() {
    need_root
    need_installed
    local total timer_state next_run backup last=""
    total="$(VCGGTX_STATS="$(api GET /api/stats)" python3 -I -c 'import json,os; print(json.loads(os.environ["VCGGTX_STATS"]).get("total_torrents", "?"))' 2>/dev/null || printf '?')"
    {
        ev ETAT.SERVICE etat="$(systemctl is-active "$SERVICE" || true)" ecoute="$(host_port "$(listen_host)" "$(conf_get port)")"
        ev ETAT.CATALOGUE torrents="$total"
    } | ev_render
    show_relays
    if [[ -e $MAINT_TIMER ]]; then
        timer_state="$(systemctl is-active "$MAINT_NAME.timer" || true)"
        next_run="$(systemctl show "$MAINT_NAME.timer" -p NextElapseUSecRealtime --value 2>/dev/null || true)"
        backup="$(maint_get BACKUP_DIR)"
        last="$(ls -1t "$backup"/*.db 2>/dev/null | head -n 1 | xargs -r stat -c '%Y' | xargs -r -I{} date -d @{} '+%d/%m/%Y %H:%M' || true)"
        [[ -n $next_run ]] && next_run="$(date -d "$next_run" '+%d/%m/%Y %H:%M' 2>/dev/null || printf '%s' "$next_run")"
        if [[ $timer_state == active ]]; then
            ev ETAT.ENTRETIEN etat=ACTIF frequence="$(maint_get FREQUENCY)" prochain="${next_run:-inconnu}" sauvegarde="$last" | ev_render
        else
            ev ETAT.ENTRETIEN etat="INACTIF" frequence="" prochain="" sauvegarde="$last" | ev_render
        fi
    else
        ev ETAT.ENTRETIEN etat=JAMAIS frequence="" prochain="" sauvegarde="" | ev_render
    fi
    health_line
    sizes_report
    stats_report
}

# --- uninstall --------------------------------------------------------------

# remove_empty_group NAME - after userdel: removes the group of that name when nobody is left in it
# (userdel keeps it when it is not the primary group of a removed user, and a later installation
# would meet it).
remove_empty_group() {
    local group="$1" members
    getent group "$group" >/dev/null 2>&1 || return 0
    members="$(getent group "$group" | cut -d: -f4)"
    if [[ -z $members ]] && ! getent passwd | awk -F: -v g="$(getent group "$group" | cut -d: -f3)" '$4==g{f=1} END{exit !f}'; then
        groupdel "$group" 2>/dev/null || warn "groupe « $group » non supprimé."
    fi
}

# release_group NAME - removes every member from the group, then the group itself.
release_group() {
    local group="$1" member
    getent group "$group" >/dev/null 2>&1 || return 0
    for member in $(getent group "$group" | cut -d: -f4 | tr ',' ' '); do
        gpasswd -d "$member" "$group" >/dev/null 2>&1 || warn "« $member » n'a pas pu quitter le groupe « $group »."
    done
    remove_empty_group "$group"
}

# uninstall : removes item by item, each removal asked, « no » by default (root).
cmd_uninstall() {
    need_root
    local dir core_dir ui_user="" home folder seen_folders=""
    dir="$(plugin_dir)"
    # Read now: the file goes with the configuration.
    if [[ -s $UI_USER_FILE ]]; then IFS= read -r ui_user < "$UI_USER_FILE" || true; fi

    if [[ -e $BIN || -e $UNIT ]]; then
        if confirm "Supprimer le service (binaire et unité systemd) ?" n; then
            systemctl disable --now "$SERVICE" 2>/dev/null || true
            rm -f -- "${UNIT:?}" "${BIN:?}"
            systemctl daemon-reload
            step uninstall service OK "$BIN, $UNIT"
        else
            step uninstall service CONSERVE
        fi
    fi
    if [[ -e $MAINT_TIMER || -d $LIB_DIR ]]; then
        if confirm "Supprimer la minuterie d'entretien (sauvegardes conservées) ?" n; then
            disable_schedule
            step uninstall minuterie-entretien OK
        else
            step uninstall minuterie-entretien CONSERVE
        fi
    fi
    if [[ -e $HEALTH_TIMER || -e $HEALTH_SERVICE ]]; then
        if confirm "Supprimer la minuterie du contrôle de santé ?" n; then
            systemctl disable --now "$HEALTH_NAME.timer" 2>/dev/null || true
            rm -f -- "${HEALTH_TIMER:?}" "${HEALTH_SERVICE:?}"
            systemctl daemon-reload
            step uninstall minuterie-sante OK
        else
            step uninstall minuterie-sante CONSERVE
        fi
    fi
    if [[ -e $TUI ]]; then
        if confirm "Supprimer l'interface ($TUI, règle sudo, documentation) ?" n; then
            rm -f -- "${TUI:?}" "${SUDOERS:?}"
            rm -rf -- "${DOC_DIR:?}"
            rm -rf -- "${VENV:?}"
            rm -f -- "${LIB_DIR:?}/vercinggtorix.sh" "${LIB_DIR:?}/VERSION.md"
            for core_dir in "${CORE_DIRS[@]}"; do rm -rf -- "${LIB_DIR:?}/${core_dir:?}"; done
            rmdir -- "${LIB_DIR:?}" 2>/dev/null || true
            step uninstall interface OK "$TUI"
        else
            step uninstall interface CONSERVE
        fi
    fi
    if [[ -n $dir ]]; then
        if confirm "Supprimer le module qBittorrent de $dir ?" n; then
            remove_plugin
            step uninstall qbittorrent OK "$dir"
        else
            step uninstall qbittorrent CONSERVE "$dir"
        fi
    fi
    if [[ -d $CONF_DIR ]]; then
        if confirm "Supprimer la configuration $CONF_DIR (clé d'API comprise) ?" n; then
            rm -rf -- "${CONF_DIR:?}"
            step uninstall configuration OK "$CONF_DIR"
        else
            step uninstall configuration CONSERVE "$CONF_DIR"
        fi
    fi
    if [[ -d $DATA_DIR ]]; then
        plan uninstall PERTE-DEFINITIVE "$DATA_DIR : tout le catalogue indexé"
        if confirm "Supprimer la base $DATA_DIR ?" n; then
            rm -rf -- "${DATA_DIR:?}"
            step uninstall base OK "$DATA_DIR"
        else
            step uninstall base CONSERVE "$DATA_DIR"
        fi
    fi
    if id "$SVC_USER" >/dev/null 2>&1 && confirm "Supprimer l'utilisateur système « $SVC_USER » ?" n; then
        # userdel reports on stderr that the group keeps members: the next lines release them, so the notice is dropped.
        if userdel "$SVC_USER" 2>/dev/null; then
            # The group gave read access to the catalogue and to the key: its members (the account of the
            # interface) leave it with the service, so that the group can go and a reinstallation starts clean.
            release_group "$SVC_USER"
            step uninstall utilisateur OK "$SVC_USER"
        else
            step uninstall utilisateur ECHEC "$SVC_USER"
        fi
    fi
    # The account of the interface: only proposed, never for root or an account that is not this one;
    # the installation may have created it or taken an existing user, hence the warning.
    if [[ $ui_user =~ ^[a-z_][a-z0-9_-]{0,31}$ && $ui_user != root && $ui_user != "$SVC_USER" ]] && id "$ui_user" >/dev/null 2>&1; then
        plan uninstall compte-interface "$ui_user : à supprimer seulement si l'installation l'a créé (dossier personnel conservé)"
        if confirm "Supprimer le compte « $ui_user » ?" n; then
            if userdel "$ui_user"; then remove_empty_group "$ui_user"; step uninstall compte OK "$ui_user"; else step uninstall compte ECHEC "$ui_user"; fi
        else
            step uninstall compte CONSERVE "$ui_user"
        fi
    fi
    # Settings of the interface: encrypted identities, drafts, quarantine decisions. Never removed without a question.
    for home in /root "$(getent passwd "$ui_user" 2>/dev/null | cut -d: -f6)" "$(getent passwd "${SUDO_USER:-}" 2>/dev/null | cut -d: -f6)"; do
        folder="$home/.config/$NAME"
        [[ -n $home && -d $folder && $home != / ]] || continue
        [[ $seen_folders == *"|$folder|"* ]] && continue
        seen_folders="$seen_folders|$folder|"
        plan uninstall PERTE-DEFINITIVE "$folder : identités chiffrées, brouillons, décisions de quarantaine"
        if confirm "Supprimer $folder ?" n; then
            rm -rf -- "${folder:?}"
            step uninstall reglages-interface OK "$folder"
        else
            step uninstall reglages-interface CONSERVE "$folder"
        fi
    done
    result uninstall OK
}

# Central configuration: system changes require root; user preferences use
# the account that invoked sudo (if any), never the service account.
user_config() {
    if [[ $EUID -eq 0 && -n ${SUDO_USER:-} && $SUDO_USER != root ]]; then
        runuser -u "$SUDO_USER" -- "$TUI" --config-section "$1"
    else
        "$TUI" --config-section "$1"
    fi
}
# Runs a system setting; without root, explains how to relaunch it.
system_config() {
    if [[ $EUID -ne 0 ]]; then
        warn "Réglage système : relancer ./vercinggtorix.sh config avec les droits root."
        return 0
    fi
    case "$1" in
        tor)
            (ask_tor; confirm "Appliquer le réglage Tor et redémarrer le service ?" n || exit 0
             write_tor && restart_service) || warn "Réglage Tor non appliqué ou redémarrage en échec."
            ;;
        api) (cmd_configure) || warn "Configuration API non terminée." ;;
        relays) (cmd_relays) || warn "Configuration des relais non terminée." ;;
        schedule) (cmd_schedule) || warn "Configuration de l’entretien non terminée." ;;
        plugin) qbt_menu ;;
        ui) (setup_ui_user) || warn "Utilisateur de l'interface non configuré." ;;
        rejects) (reject_policy_config) || warn "Politique de rejets non modifiée." ;;
        keep) (backup_keep_config) || warn "Nombre de sauvegardes non modifié." ;;
        publication) (offer_publication) || warn "Configuration publication non terminée." ;;
    esac
}
# config : centralised configuration menu.
cmd_config() {
    need_installed
    local choice sub
    while true; do
        info ""
        info "CONFIGURATION — VercinGGtoriX $VERSION (préférences : ${SUDO_USER:-$(id -un)})"
        info "1 Identités"
        info "2 Relais"
        info "3 Dossiers"
        info "4 Connexion"
        info "5 Base de données"
        info "6 Sources de métadonnées"
        info "7 Liaison qBittorrent (optionnelle, désactivée par défaut)"
        info "8 Catalogue et agrégateur"
        info "9 Utilisateur de l'interface et opérations root"
        info "0 Quitter"
        ask choice "Choix" "0"
        case "$choice" in
            1)
                while true; do
                    info "1 Identités et sessions Nostr"
                    info "2 Activation et fournisseur de publication"
                    info "0 Retour"
                    ask sub "Choix" "0"
                    case "$sub" in 1) user_config identities || warn "Menu interrompu.";; 2) system_config publication;; 0) break;; esac
                done ;;
            2)
                while true; do
                    info "1 Relais : catalogue, listes par rôle, découverte"
                    info "2 Trackers publics par défaut"
                    info "0 Retour"
                    ask sub "Choix" "0"
                    case "$sub" in 1) system_config relays;; 2) user_config trackers || warn "Menu interrompu.";; 0) break;; esac
                done ;;
            3)
                while true; do
                    info "Base système : $DATA_DIR (emplacement fixe)"
                    info "Sauvegardes : $(maint_get BACKUP_DIR || true)"
                    info "1 Médias et fichiers .torrent"
                    info "2 Dossier de sauvegarde et entretien"
                    info "0 Retour"
                    ask sub "Choix" "0"
                    case "$sub" in 1) user_config directories || warn "Menu interrompu.";; 2) system_config schedule;; 0) break;; esac
                done ;;
            4)
                while true; do
                    info "Tor : $(cat "$CONF_DIR/tor-proxy" 2>/dev/null || echo 'non configuré')"
                    info "API : $(host_port "$(listen_host)" "$(conf_get port || true)")"
                    info "1 Tor / SOCKS5"
                    info "2 API locale / clé"
                    info "3 qBittorrent WebUI"
                    info "0 Retour"
                    ask sub "Choix" "0"
                    case "$sub" in 1) system_config tor;; 2) system_config api;; 3) user_config qbit || warn "Menu interrompu.";; 0) break;; esac
                done ;;
            5)
                info "Base : $DB"
                info "Entretien : $(maint_get FREQUENCY || true) ; compactage : $(maint_get COMPACT || true)"
                info "1 Planification, sauvegarde et compactage automatiques"
                info "2 Contrôle de sécurité du catalogue"
                info "3 Politique de rétention"
                info "4 Limites des rejets et de la quarantaine"
                info "5 Nombre de sauvegardes horodatées conservées (entretien F7)"
                info "0 Retour"
                ask sub "Choix" "0"
                case "$sub" in 1) system_config schedule;; 2) cmd_security_maintain;; 3) retention_config;; 4) system_config rejects;; 5) system_config keep;; esac ;;
            6) user_config metadata || warn "Menu interrompu." ;;
            7) system_config plugin ;;
            8) user_config catalogue || warn "Menu interrompu." ;;
            9) system_config ui ;;
            0) return 0 ;;
            *) ev_err ERR.USAGE commande=choix attendu="entrée du menu" ;;
        esac
    done
}

# --- entry point ------------------------------------------------------------

# help_row NAME DESCRIPTION - one line of a help list: name on a fixed column of 15, description after it.
help_row() { printf '  %-15s %s\n' "$1" "$2"; }

# Short help (no argument): the commands of the first level, one per line, nothing else.
usage() {
    printf 'Usage : vercinggtorix.sh [--sortie MODE] COMMANDE [ARGUMENT]...\n\nCommandes :\n'
    help_row build "Compile le service"
    help_row install "Installe ou met à jour le service et l'interface"
    help_row uninstall "Supprime les éléments installés"
    help_row config "Règle le service, les relais et les identités"
    help_row relays "Gère les relais et la découverte"
    help_row db "Sauvegarde, entretient et contrôle la base"
    help_row security "Contrôle les filtres de sécurité"
    help_row status "Affiche l'état du service, de l'index et des relais"
    help_row health "Contrôle la santé du programme"
    help_row schedule "Planifie la sauvegarde et l'entretien"
    help_row completion "Affiche la complétion bash"
    printf '\nDétail : « vercinggtorix.sh --help », « vercinggtorix.sh COMMANDE --help ».\n'
}

# Full help (« --help »), GNU layout: usage, commands with their sub-commands, options, exit status.
full_help() {
    printf 'Usage : vercinggtorix.sh [OPTION]... COMMANDE [SOUS-COMMANDE] [ARGUMENT]...\n'
    printf 'VercinGGtoriX %s : catalogue Nostr NIP-35 local.\n\nCommandes :\n' "$VERSION"
    help_row build "Compile le service (utilisateur normal)"
    help_row install "Installe ou met à jour le service et l'interface (root)"
    help_row uninstall "Supprime les éléments installés, un par un (root)"
    help_row config "Règle le service : publish, packages"
    help_row relays "Relais, listes et découverte : check"
    help_row db "Base : backup, maintain, fences, audit, rejects"
    help_row security "Sécurité : status, maintain, selftest"
    help_row status "État du service, de l'index et des relais (root)"
    help_row health "Contrôle de santé : schedule"
    help_row schedule "Sauvegarde et entretien automatiques (root)"
    help_row completion "Complétion bash : source <(vercinggtorix.sh completion)"
    printf '\nOptions :\n'
    help_row "--sortie MODE" "Rendu des sorties : table (défaut), kv ou json"
    help_row "-y, --yes" "Répond à chaque question par sa valeur par défaut"
    help_row "-h, --help" "Affiche cette aide"
    help_row "-V, --version" "Affiche la version"
    printf '\nCode de retour : 0 succès, 1 échec, 2 usage, 3 prérequis manquant,\n'
    printf '4 refus par une règle de sécurité.\n'
    printf 'Couleurs : seulement sur un terminal ; NO_COLOR ou TERM=dumb les désactive.\n'
    printf 'Interface de recherche : « %s » (après l'\''installation).\n' "$TUI_NAME"
    printf 'Événements de sortie : docs/EVENTS.md.\n'
}

# help_command NAME - the detail of one command or group (« NAME --help »), same layout everywhere.
help_command() {
    case "$1" in
        build)
            printf 'Usage : vercinggtorix.sh build\n\nCompile le service (vcggtx). Utilisateur normal ; aucun droit root.\n' ;;
        install)
            printf 'Usage : vercinggtorix.sh install\n\nInstalle ou met à jour le service et l'\''interface terminal. Droits : root.\n'
            printf 'La liaison qBittorrent est facultative (config, rubrique 7).\n' ;;
        uninstall)
            printf 'Usage : vercinggtorix.sh uninstall\n\nSupprime les éléments installés, un par un. Droits : root.\n'
            printf 'Chaque suppression est demandée ; réponse par défaut : non.\n' ;;
        config)
            printf 'Usage : vercinggtorix.sh config [SOUS-COMMANDE]\n\n'
            printf 'Menu de configuration : API, Tor, relais, entretien, identités, interface.\n'
            printf 'Droits root pour les réglages système.\n\nSous-commandes :\n'
            help_row publish "Identités et relais de publication (utilisateur courant)"
            help_row packages "Retire les anciens paquets Python du système (root)" ;;
        relays)
            printf 'Usage : vercinggtorix.sh relays [SOUS-COMMANDE]\n\nRelais, listes de relais et découverte. Droits : root.\n\nSous-commandes :\n'
            help_row "check [N]" "Contrôle rapide de la découverte sur N relais (5 par défaut)" ;;
        db)
            printf 'Usage : vercinggtorix.sh db SOUS-COMMANDE [OPTION]\n\nBase et filtre. Droits : root.\n\nSous-commandes :\n'
            help_row backup "Sauvegarde la base, service en marche"
            help_row maintain "Contrôle l'intégrité ; compactage proposé"
            help_row fences "Recalcule les seuils du filtre statistique"
            help_row audit "Repasse les annonces dans les règles (lecture seule)"
            help_row rejects "Extrait les rejets automatiques (lecture seule)"
            help_row fresh "Migration de test sur bases vierges"
            printf '\nOptions de rejects :\n'
            help_row "--csv" "Sortie CSV complète" ;;
        security)
            printf 'Usage : vercinggtorix.sh security SOUS-COMMANDE\n\nContrôle de sécurité.\n\nSous-commandes :\n'
            help_row status "Bilan actuel, sans modification (root)"
            help_row maintain "État et reprogrammation du contrôle (root)"
            help_row selftest "Vérifie les filtres sur un corpus d'attaques (base intacte)"
            printf '\nselftest : code de retour non nul au moindre échec.\n' ;;
        health)
            printf 'Usage : vercinggtorix.sh health [SOUS-COMMANDE]\n\nContrôle de santé en lecture seule : verdict et mesures. Droits : root.\n\nSous-commandes :\n'
            help_row schedule "Planifie le contrôle (horaire) et la rotation des journaux" ;;
        schedule)
            printf 'Usage : vercinggtorix.sh schedule\n\nRègle la sauvegarde et l'\''entretien automatiques. Droits : root.\n' ;;
        completion)
            printf 'Usage : vercinggtorix.sh completion\n\nAffiche le script de complétion bash des commandes.\n'
            printf 'Activation : source <(vercinggtorix.sh completion)\n' ;;
        status)
            printf 'Usage : vercinggtorix.sh status\n\nÉtat du service, de l'\''index et des relais. Droits : root.\n' ;;
        *) usage ;;
    esac
}

# COMMANDS - the commands of the first level, for the completion and the suggestion.
readonly COMMANDS="build install uninstall config relays db security status health schedule completion"

# suggest_command WORD - the expected commands, with the closest one when the word looks like it.
suggest_command() {
    local near
    near="$(python3 -I -c 'import difflib,sys; print(" ".join(difflib.get_close_matches(sys.argv[1], sys.argv[2].split(), 1, 0.6)))' "$1" "$COMMANDS" 2>/dev/null || true)"
    if [[ -n $near ]]; then printf '%s ; voulez-vous dire « %s » ?' "${COMMANDS// /|}" "$near"; else printf '%s' "${COMMANDS// /|}"; fi
}

# cmd_completion - the bash completion script: first-level commands, then the sub-commands of each.
cmd_completion() {
    cat <<'COMP'
_vercinggtorix_sh() {
    local cur="${COMP_WORDS[COMP_CWORD]}" first="${COMP_WORDS[1]:-}" words
    case "$first" in
        config) words="publish packages" ;;
        relays) words="check" ;;
        db) words="backup maintain fences audit rejects fresh" ;;
        security) words="status maintain selftest" ;;
        health) words="schedule" ;;
        *) words="" ;;
    esac
    if (( COMP_CWORD == 1 )); then
        words="build install uninstall config relays db security status health schedule completion --sortie --yes --help --version"
    fi
    COMPREPLY=($(compgen -W "$words --help" -- "$cur"))
}
complete -F _vercinggtorix_sh vercinggtorix.sh ./vercinggtorix.sh
COMP
}

# run_command WORDS... - runs one command of the grouped interface. The names of before the regrouping are
# still accepted, without being listed in the help; « auto » and « health-auto » are the ones of the timers
# and « relays-do », « settings-do » the ones of the interface, they keep their names.
run_command() {
    local command="${1:-}" sub="${2:-}"
    local -a rest=("${@:3}")
    case "$command" in
        configure) command=config ;;
        publish) command=config; sub=publish; rest=("${@:2}") ;;
        packages) command=config; sub=packages; rest=("${@:2}") ;;
        discover-check) command=relays; sub=check; rest=("${@:2}") ;;
        backup|maintain|fences|audit|rejects) sub="$command"; command=db; rest=("${@:2}") ;;
        selftest) command=security; sub=selftest; rest=("${@:2}") ;;
        security-status) command=security; sub=status; rest=("${@:2}") ;;
        security-maintain) command=security; sub=maintain; rest=("${@:2}") ;;
        health-schedule) command=health; sub=schedule; rest=("${@:2}") ;;
    esac
    if [[ $sub == --help || $sub == -h || ${rest[0]:-} == --help || ${rest[0]:-} == -h ]]; then help_command "$command"; return 0; fi
    # A command that takes no argument refuses one (status 2) before anything is read or asked.
    case "$command" in
        build|install|uninstall|status|schedule|auto|health-auto) [[ -z $sub ]] || die_usage "$command $sub" "aucun argument" ;;
    esac
    case "$command $sub" in
        "db backup"|"db maintain"|"db fences"|"db audit"|"db fresh"|"security status"|"security maintain"|"security selftest"|"health schedule"|"config packages"|"config publish")
            (( ${#rest[@]} == 0 )) || die_usage "$command $sub ${rest[0]}" "aucun argument" ;;
    esac
    case "$command" in
        build) cmd_build ;;
        install) cmd_install ;;
        uninstall) cmd_uninstall ;;
        config)
            case "$sub" in
                "") cmd_config ;;
                publish)
                    [[ -x $TUI ]] || die "l'interface n'est pas installée ($TUI) : lancer d'abord « ./vercinggtorix.sh install »."
                    "$TUI" --publish-config ;;
                packages) cmd_packages ;;
                *) die_usage "config $sub" "$(help_command config | head -1)" ;;
            esac ;;
        relays)
            case "$sub" in
                "") cmd_relays ;;
                check) discover_check ${rest[@]+"${rest[@]}"} ;;
                *) die_usage "relays $sub" "check" ;;
            esac ;;
        relays-do) cmd_relays_do "${@:2}" ;;
        settings-do) cmd_settings_do "${@:2}" ;;
        db)
            case "$sub" in
                backup) cmd_backup ;;
                maintain) cmd_maintain ;;
                fences) cmd_fences ;;
                audit) cmd_audit ;;
                rejects) cmd_rejects ${rest[@]+"${rest[@]}"} ;;
                fresh) cmd_db_fresh ;;
                "") help_command db ;;
                *) die_usage "db $sub" "backup|maintain|fences|audit|rejects|fresh" ;;
            esac ;;
        security)
            case "$sub" in
                status) cmd_security_status ;;
                maintain) cmd_security_maintain ;;
                selftest) cmd_selftest ;;
                "") help_command security ;;
                *) die_usage "security $sub" "status|maintain|selftest" ;;
            esac ;;
        health)
            case "$sub" in
                "") cmd_health ;;
                --quiet) cmd_health --quiet ;;
                schedule) cmd_health_schedule ;;
                *) die_usage "health $sub" "schedule" ;;
            esac ;;
        health-auto) cmd_health_auto ;;
        auto) cmd_auto ;;
        schedule) cmd_schedule ;;
        status) cmd_status ;;
        -h|--help|help) full_help ;;
        completion) cmd_completion ;;
        -V|--version) printf 'vercinggtorix.sh %s\n' "$VERSION" ;;
        *) die_usage "$command" "$(suggest_command "$command")" ;;
    esac
}

# Entry point: the short help when no argument, else runs the given command.
main() {
    # global options, before the command: « --sortie table|kv|json », « -y » / « --yes »
    while [[ ${1:-} == --sortie || ${1:-} == -y || ${1:-} == --yes ]]; do
        case "$1" in
            --sortie)
                case "${2:-}" in
                    table|kv|json) OUTPUT_MODE="$2"; shift 2 ;;
                    *) die_usage --sortie "table|kv|json" ;;
                esac ;;
            *) ASSUME_YES=1; shift ;;
        esac
    done
    local -a words=("$@")
    if [[ ${#words[@]} -eq 0 ]]; then
        usage
        return 0
    fi
    run_command "${words[@]}"
}

main "$@"
