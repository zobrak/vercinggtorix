#!/usr/bin/env bash
# The qBittorrent plugin directory is never written by root: symbolic links
# and root-owned targets are refused.
set -euo pipefail
cd "$(dirname "$0")"
warn() { printf 'ATTENTION : %s\n' "$*" >&2; }
runuser() { shift 3; "$@"; }   # test double: runs the command as the current user
source <(sed -n '/^plugin_put() {/,/^}/p' vercinggtorix.sh)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
me="$(id -un)"; other="$me"
if [[ $me == root ]]; then other=nobody; fi
echo data | plugin_put "$other" "$tmp/file" 077
[[ $(cat "$tmp/file") == data ]]
touch "$tmp/target"; ln -s "$tmp/target" "$tmp/link"
! echo evil | plugin_put "$other" "$tmp/link" 077 2>/dev/null
[[ ! -s $tmp/target ]]
mkdir "$tmp/real"; ln -s "$tmp/real" "$tmp/dirlink"
! echo evil | plugin_put "$other" "$tmp/dirlink/file" 077 2>/dev/null
[[ ! -e $tmp/real/file ]]
! echo evil | plugin_put root "$tmp/rootfile" 077 2>/dev/null
! echo evil | plugin_put "" "$tmp/rootfile" 077 2>/dev/null
[[ ! -e $tmp/rootfile ]]
! grep -n 'chown "\$qbt_user"' vercinggtorix.sh
echo 'OK: module qBittorrent jamais écrit par root, liens symboliques refusés'
