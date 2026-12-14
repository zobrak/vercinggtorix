#!/usr/bin/env bash
# Upgrade: the installed version is read from the installed core, else from the installed interface (versions before
# the split of the core and the interface), else unknown; the changelog shows the versions after the installed one.
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
fn() { sed -n "/^$1() {\$/,/^}\$/p" vercinggtorix.sh; }
source <(fn installed_version; fn show_upgrade_changelog)
HERE="$PWD"; VERSION=0.27.2; LIB_DIR="$tmp/lib"; TUI="$tmp/tui"
info() { printf '%s\n' "$*"; }
mkdir -p "$LIB_DIR/vercinggtorix_core"
core="$LIB_DIR/vercinggtorix_core/config.py"

printf 'VERSION = "0.27.0"  # stamped\n' > "$core"; printf 'VERSION = "0.20.0"\n' > "$TUI"
[[ $(installed_version) == 0.27.0 ]] || { echo "ECHEC : la version du cœur installé prime"; exit 1; }
rm "$core"
[[ $(installed_version) == 0.20.0 ]] || { echo "ECHEC : repli sur l'interface installée (avant la séparation)"; exit 1; }
printf 'VERSION = "0.27.0"\n' > "$TUI"
output=$(show_upgrade_changelog)
grep -Fq '## [0.27.2]' <<< "$output"
grep -Fq '## [0.27.1]' <<< "$output"
! grep -Fq '## [0.27.0]' <<< "$output"
printf 'VERSION = "0.27.2"\n' > "$TUI"
output=$(show_upgrade_changelog)
grep -Fq '## [0.27.2]' <<< "$output"
! grep -Fq '## [0.27.1]' <<< "$output"
rm "$TUI"
[[ -z $(installed_version) ]] || { echo "ECHEC : version inconnue attendue vide"; exit 1; }
output=$(show_upgrade_changelog)
grep -Fq 'version installée inconnue' <<< "$output"
grep -Fq '## [0.27.2]' <<< "$output"
echo 'OK : version installée (cœur, interface, inconnue) ; changelog des versions intermédiaires, même version, version inconnue'
