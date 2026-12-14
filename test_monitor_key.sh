#!/usr/bin/env bash
# monitor_key_from_input: hex, npub and nprofile give the public key; anything else gives nothing.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
a=$(grep -n '^monitor_key_from_input() {' "$here/vercinggtorix.sh" | cut -d: -f1)
b=$(awk -v a="$a" 'NR>a && /^}$/{print NR; exit}' "$here/vercinggtorix.sh")
sed -n "${a},${b}p" "$here/vercinggtorix.sh" > "$tmp/f.sh"
# shellcheck disable=SC1091
. "$tmp/f.sh"
hex=7e7e9c42a91bfef19fa929e5fda1b72e0ebc1a4c1141673e2794234d86addf4e
[[ $(monitor_key_from_input "npub10elfcs4fr0l0r8af98jlmgdh9c8tcxjvz9qkw038js35mp4dma8qzvjptg") == "$hex" ]]   # NIP-19 reference vector
[[ $(monitor_key_from_input "nostr:npub10elfcs4fr0l0r8af98jlmgdh9c8tcxjvz9qkw038js35mp4dma8qzvjptg") == "$hex" ]]
[[ $(monitor_key_from_input "${hex^^}") == "$hex" ]]
[[ $(monitor_key_from_input "nprofile1qqsfhwacghjmdjp3c2tcnyq8dxzr4dpmk5z840nf0pcvk59kljdljgcpqdskyccv67dl5") == 9bbbb845e5b6c831c29789900769843ab43bb5047abe697870cb50b6fc9bf923 ]]
[[ -z $(monitor_key_from_input "npub10elfcs4fr0l0r8af98jlmgdh9c8tcxjvz9qkw038js35mp4dma8qzvjptx") ]]    # bad checksum
[[ -z $(monitor_key_from_input "nsec1xx") && -z $(monitor_key_from_input "zz") && -z $(monitor_key_from_input "") ]]
echo "OK: monitor_key_from_input"
