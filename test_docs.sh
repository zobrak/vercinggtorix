#!/usr/bin/env bash
# Public documentation coherence tests.
set -euo pipefail
cd "$(dirname "$0")"
python3 check_docs.py
# The check must fail on each kind of drift.
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
fresh() { rm -rf "$tmp/w"; mkdir "$tmp/w"; cp check_docs.py vercinggtorix vercinggtorix.sh VERSION.md LIMITES.md CHANGELOG.md README.md "$tmp/w/"; cp -r docs "$tmp/w/docs"; mkdir "$tmp/w/vercinggtorix_core"; cp vercinggtorix_core/registry.py "$tmp/w/vercinggtorix_core/"; }
expect_failure() { if python3 "$tmp/w/check_docs.py" >/dev/null 2>&1; then echo "ÉCHEC : l'écart « $1 » n'est pas détecté"; exit 1; fi; }
fresh; printf '\n## Installation\n' >> "$tmp/w/LIMITES.md"; expect_failure "section en double"
fresh; sed -i '/^## Restitution/,$d' "$tmp/w/LIMITES.md"; echo '## Restitution' >> "$tmp/w/LIMITES.md"; expect_failure "section vide"
fresh; sed -i "s/^## \[$(tr -d '[:space:]' < VERSION.md)\]/## [0.0.0]/" "$tmp/w/CHANGELOG.md"; expect_failure "section CHANGELOG absente"
fresh; sed -i '1s/[0-9].*/0.0.0/' "$tmp/w/LIMITES.md"; expect_failure "version incohérente"
fresh; sed -i 's/| Base de données |/| Entretien |/' "$tmp/w/docs/REFERENCE.md"; expect_failure "tableau des menus périmé"
fresh; sed -i 's/`security/`sécurité/g; s/`db/`base/g' "$tmp/w/docs/REFERENCE.md"; expect_failure "commande absente de la référence"
fresh; sed -i 's|(docs/TUTORIEL.md)|(docs/ABSENT.md)|' "$tmp/w/README.md"; expect_failure "lien relatif brisé"
echo "OK: la cohérence documentaire échoue sur chaque écart"
