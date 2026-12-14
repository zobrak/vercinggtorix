#!/usr/bin/env bash
# Backups: an existing directory is never modified, a directory that does
# not belong to root is refused, the administration key is root only.
set -euo pipefail
cd "$(dirname "$0")"
if [[ $EUID -ne 0 ]]; then echo "IGNORÉ : test à lancer en root (chown, stat)"; exit 0; fi
tmp=$(mktemp -d)
trap 'rm -rf -- "${tmp:?}"' EXIT
die() { echo "REFUS : $*"; return 1; }
info() { :; }
step() { :; }
warn() { :; }
NAME=vercinggtorix; SVC_USER=daemon; CONF_DIR="$tmp/etc"; ADMIN_KEY_FILE="$CONF_DIR/admin-key"
MAINT_CONF="$tmp/maintenance.conf"; DEFAULT_BACKUP_DIR="$tmp/default"
for f in backup_dir_ready backup_dirs_migrate maint_set maint_get new_key admin_key_hash; do
    source <(sed -n "/^$f() {/,/^}/p" vercinggtorix.sh)
done
source <(grep -E '^new_key\(\)' vercinggtorix.sh)

# 1. A new directory is created for root only.
backup_dir_ready "$tmp/new"
[[ $(stat -c '%U %a' "$tmp/new") == "root 700" ]]

# 2. An existing root directory is left exactly as it is.
mkdir -m 0755 "$tmp/existing"
backup_dir_ready "$tmp/existing"
[[ $(stat -c '%U %a' "$tmp/existing") == "root 755" ]]

# 3. A directory of another account, a symbolic link and a file are refused.
mkdir "$tmp/foreign"; chown daemon "$tmp/foreign"
! (backup_dir_ready "$tmp/foreign") >/dev/null
[[ $(stat -c %U "$tmp/foreign") == daemon ]]
ln -s "$tmp/existing" "$tmp/link"
! (backup_dir_ready "$tmp/link") >/dev/null
: > "$tmp/file"
! (backup_dir_ready "$tmp/file") >/dev/null

# 4. Migration: a directory of the service account holding only backups goes
#    to root; one holding anything else is left untouched.
mkdir "$tmp/default"; : > "$tmp/default/vercinggtorix.db"; : > "$tmp/default/catalogue-20261211-101010-123456.db"; : > "$tmp/default/moderation-20261211-151212-410568.db"
chown -R daemon "$tmp/default"
mkdir "$tmp/mixed"; : > "$tmp/mixed/vercinggtorix.db"; : > "$tmp/mixed/notes.txt"
chown -R daemon "$tmp/mixed"
printf 'BACKUP_DIR=%s\n' "$tmp/mixed" > "$MAINT_CONF"
backup_dirs_migrate
[[ $(stat -c '%U %a' "$tmp/default") == "root 700" ]]
[[ $(stat -c '%U %a' "$tmp/default/vercinggtorix.db") == "root 600" ]]
[[ $(stat -c %U "$tmp/mixed") == daemon && $(stat -c %U "$tmp/mixed/notes.txt") == daemon ]]

# 5. maint_set keeps the other settings.
maint_set KEEP_BACKUPS 5
maint_set KEEP_BACKUPS 2
[[ $(maint_get KEEP_BACKUPS) == 2 && $(maint_get BACKUP_DIR) == "$tmp/mixed" ]]
[[ $(grep -c '^KEEP_BACKUPS=' "$MAINT_CONF") -eq 1 ]]

# 6. Administration key: root only, stable, and only its hash is printed.
hash1=$(admin_key_hash)
[[ $(stat -c '%U %a' "$ADMIN_KEY_FILE") == "root 600" ]]
[[ ${#hash1} -eq 64 && $hash1 == "$(admin_key_hash)" ]]
[[ $hash1 == "$(printf '%s' "$(cat "$ADMIN_KEY_FILE")" | sha256sum | cut -d' ' -f1)" ]]
[[ $hash1 != "$(cat "$ADMIN_KEY_FILE")" ]]
chmod 644 "$ADMIN_KEY_FILE"
! (admin_key_hash) >/dev/null

echo "OK: sauvegardes réservées à root, dossiers existants intacts, clé d'administration protégée"
