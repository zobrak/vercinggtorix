#!/usr/bin/env bash
# check_code.py: accepts the sources, and refuses a missing annotation, a missing docstring and a syntax error.
set -euo pipefail
cd "$(dirname "$0")"
python3 check_code.py >/dev/null
tmp=$(mktemp -d); trap 'rm -rf -- "${tmp:?}"' EXIT
fresh() { rm -rf "${tmp:?}/w"; mkdir "$tmp/w"; cp check_code.py "$tmp/w/"; mkdir "$tmp/w/vercinggtorix_core"; : > "$tmp/w/vercinggtorix_core/__init__.py"; printf '%s\n' '"""Module."""' > "$tmp/w/vercinggtorix"; }
expect_failure() { if python3 "$tmp/w/check_code.py" >/dev/null 2>&1; then echo "ÉCHEC : l'écart « $1 » n'est pas détecté"; exit 1; fi; }
fresh; printf '%s\n' 'def f(x):' '    """Doc."""' '    return x' >> "$tmp/w/vercinggtorix"; expect_failure "annotation absente"
fresh; printf '%s\n' 'def f(x: int) -> int:' '    return x' >> "$tmp/w/vercinggtorix"; expect_failure "docstring absente"
fresh; printf '%s\n' 'def f(:' >> "$tmp/w/vercinggtorix"; expect_failure "erreur de syntaxe"
fresh; printf '%s\n' 'def f(x: int) -> int:' '    """Doc."""' '    return x' >> "$tmp/w/vercinggtorix"; python3 "$tmp/w/check_code.py" >/dev/null
echo "OK: contrôle du code — écarts détectés, code conforme accepté"
