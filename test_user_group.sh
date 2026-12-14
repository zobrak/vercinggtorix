#!/usr/bin/env bash
# 0.33.4: reinstalling after an uninstall: a group left behind is reused (useradd -g), a missing one is created
# with the account (--user-group); uninstall removes a group nobody belongs to any more.
set -euo pipefail
cd "$(dirname "$0")"
warn() { :; }
GROUPS_PRESENT=""; CALLS=""
getent() { case "$1" in group) [[ " $GROUPS_PRESENT " == *" ${2:-} "* ]] && echo "${2:-}:x:900:${MEMBERS:-}" || return 2 ;; passwd) return 0 ;; esac; }
useradd() { CALLS="$*"; }
groupdel() { DELETED="$1"; }
gpasswd() { MEMBERS="${MEMBERS//$2/}"; MEMBERS="${MEMBERS//,,/,}"; MEMBERS="${MEMBERS#,}"; MEMBERS="${MEMBERS%,}"; REMOVED="${REMOVED:-} $2"; }
# shellcheck disable=SC1090
source <(sed -n '/^useradd_group() {/,/^}/p;/^remove_empty_group() {/,/^}/p;/^release_group() {/,/^}/p' vercinggtorix.sh)
GROUPS_PRESENT=""
useradd_group svc --system --shell /bin/false
[[ $CALLS == "--user-group --system --shell /bin/false svc" ]] || { echo "new group: $CALLS" >&2; exit 1; }
GROUPS_PRESENT="svc"
useradd_group svc --system --shell /bin/false
[[ $CALLS == "-g svc --system --shell /bin/false svc" ]] || { echo "existing group: $CALLS" >&2; exit 1; }
DELETED=""; MEMBERS=""
remove_empty_group svc
[[ $DELETED == svc ]] || { echo "empty group kept" >&2; exit 1; }
DELETED=""; MEMBERS="someone"
remove_empty_group svc
[[ -z $DELETED ]] || { echo "group with a member removed" >&2; exit 1; }
DELETED=""; GROUPS_PRESENT=""
remove_empty_group svc
[[ -z $DELETED ]] || { echo "absent group" >&2; exit 1; }
# The group of the service holds the account of the interface (the real case): it leaves, then the group goes.
GROUPS_PRESENT="svc"; MEMBERS="vcgui"; DELETED=""; REMOVED=""
release_group svc
[[ $REMOVED == " vcgui" && $DELETED == svc ]] || { echo "release: [$REMOVED] [$DELETED]" >&2; exit 1; }
echo "Compte et groupe (0.33.4) : OK"
