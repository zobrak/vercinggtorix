#!/usr/bin/env bash
# The version is written in one place (VERSION.md): no stale copy elsewhere.
set -euo pipefail
cd "$(dirname "$0")"
version=$(tr -d '[:space:]' < VERSION.md)
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
# The interface announces its real version to metadata providers.
! grep -nE 'VercinGGtoriX/[0-9]+\.[0-9]+' vercinggtorix vercinggtorix_core/*.py
grep -qE '"User-Agent": *"VercinGGtoriX/" *\+ *config.VERSION' vercinggtorix_core/publication.py
# Both public documents must describe the shipped version.
head -n 1 LIMITES.md | grep -qF "version $version"
grep -qF "## [$version]" CHANGELOG.md
# Install instructions do not name the archive of an older version.
! grep -nE 'vercinggtorix-[0-9]+\.[0-9]+\.[0-9]+(-linux-[a-zA-Z0-9]+)?\.tar\.gz' README.md
echo "OK: version $version cohérente (interface, LIMITES, CHANGELOG, README)"
