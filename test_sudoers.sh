#!/usr/bin/env bash
# The sudo rule lists one exact command per root operation of the interface.
set -euo pipefail
cd "$(dirname "$0")"
VERSION=test; TUI=/usr/local/bin/vercinggtorix
eval "$(grep -E '^readonly ADMIN_OPS=' vercinggtorix.sh | sed 's/^readonly //')"
source <(sed -n '/^sudoers_text() {/,/^}/p' vercinggtorix.sh)
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
sudoers_text alice no > "$tmp"
for op in $ADMIN_OPS; do grep -Eq "^(Cmnd_Alias VCGGTX_ADMIN = |    )$TUI --admin $op(, \\\\)?$" "$tmp" || { echo "opération absente : $op"; exit 1; }; done
[[ $(grep -c -- '--admin' "$tmp") -eq $(wc -w <<< "$ADMIN_OPS") ]]
grep -qx 'alice ALL=(root) VCGGTX_ADMIN' "$tmp"
! grep -q 'NOPASSWD\|\*' "$tmp"
sudoers_text alice yes | grep -qx 'alice ALL=(root) NOPASSWD: VCGGTX_ADMIN'
# Same list as the interface.
python3 -I - "$ADMIN_OPS" <<'PY'
import ast,sys
from pathlib import Path
ns={}
tree=ast.parse(Path("vercinggtorix_core/config.py").read_text())
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.Assign) and getattr(n.targets[0],"id","") in {"ADMIN_MAINTENANCE","ADMIN_OPERATIONS"}],type_ignores=[]),"t","exec"),ns)
assert list(ns["ADMIN_OPERATIONS"])==sys.argv[1].split(),"listes différentes entre le script et l'interface"
PY
if command -v visudo >/dev/null 2>&1; then visudo -cf "$tmp" >/dev/null; echo "OK: règle sudo fixe, validée par visudo"; else echo "OK: règle sudo fixe (visudo absent, syntaxe non contrôlée)"; fi
