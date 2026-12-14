#!/bin/bash
# fences_update: the dump of the measure is written by the service user, never by a root redirection
# (fs.protected_regular refuses root writing a file of another user in /tmp). Stubbed runuser, no root.
set -u
here="$(cd "$(dirname "$0")" && pwd)"
work="$(mktemp -d)"; trap 'rm -rf -- "$work"' EXIT
info(){ :; }; warn(){ printf 'WARN %s\n' "$*"; }
# a runuser that keeps the command line as it is, so that the test sees who redirects
runuser(){ shift 3; "$@"; }
mktemp_calls=0
cat > "$work/vcggtx" <<'X'
#!/bin/bash
[[ $1 == stats ]] && echo '{"annonces":0,"grandeurs":{},"signaux":{}}'
X
chmod +x "$work/vcggtx"
body="$(sed -n '/^fences_update() {/,/^}/p' "$here/vercinggtorix.sh")"
# 1. no redirection of the measure by the calling shell
if grep -n 'stats "\$DB" *> *"\$dump"' <<<"$body"; then echo "redirection faite par root"; exit 1; fi
grep -q "sh -c 'exec \"\$1\" stats \"\$2\" > \"\$3\"'" <<<"$body" || { echo "écriture par l'utilisateur du service absente"; exit 1; }
# 2. it still works end to end with a stub
SVC_USER=x; DB="$work/db"; : > "$DB"; BIN="$work/vcggtx"
db_python(){ cat >/dev/null; echo "called with $2"; }
eval "$body"
out="$(fences_update 2>&1)"
grep -q "called with /" <<<"$out" || { echo "calcul non atteint : $out"; exit 1; }
echo ok
