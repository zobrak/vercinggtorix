#!/usr/bin/env bash
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cp -r LICENSES "$tmp/"
cp -r docs vercinggtorix_core vercinggtorix_platform vercinggtorix_cli "$tmp/"
cp test_*.py test_*.sh vcgtest.py vcgfix.py explore_menus.py explore_click.py explore_states.py "$tmp/"
cp requirements.txt requirements.in CREDITS.md THIRD_PARTY_NOTICES.md BUILD.md collect_licenses.py check_docs.py check_code.py VERSION.md SOURCE.sha256 README.md CHANGELOG.md LIMITES.md LICENSE SHA256SUMS vercinggtorix.sh vercinggtorix.patch vercinggtorix vercinggtorix.py vercinggtorix.service verifier-decouverte.py triage-quarantaine.py "$tmp/"
sed '$d' vercinggtorix.sh > "$tmp/functions.sh"
(
    source "$tmp/functions.sh"
    verify_release source
    ! binary_current
    printf '#!/bin/sh\nexit 0\n' > "$HERE/$BIN_NAME"
    chmod +x "$HERE/$BIN_NAME"
    ! binary_current
    build_receipt > "$HERE/$BIN_NAME.build"
    binary_current
    package_release "$HERE/staging" amd64
    (cd "$HERE" && sha256sum -c "vercinggtorix-$VERSION-linux-amd64.tar.gz.sha256")
    mkdir "$HERE/deployed"
    tar -xzf "$HERE/vercinggtorix-$VERSION-linux-amd64.tar.gz" -C "$HERE/deployed"
    test ! -e "$HERE/deployed/vercinggtorix.patch"
    for page in README.md LIMITES.md docs/ARCHITECTURE.md docs/EXPLICATION.md docs/REFERENCE.md; do
        cmp "$HERE/$page" "$HERE/deployed/$page"
    done
    sed '$d' "$HERE/deployed/vercinggtorix.sh" > "$HERE/deployed/functions.sh"
    bash -c 'source "$1/functions.sh"; verify_release; binary_current' _ "$HERE/deployed"
    sed -i '1s/.*/version=0.0.0/' "$HERE/$BIN_NAME.build"
    ! binary_current
    build_receipt > "$HERE/$BIN_NAME.build"
    printf 'tampered\n' >> "$HERE/$BIN_NAME"
    ! binary_current
    printf 'tampered\n' >> "$HERE/vercinggtorix"
    if (verify_release source); then exit 1; fi
    echo "OK: manifeste, binaire absent, reçu absent, ancienne version, binaire altéré, source altérée"
)
