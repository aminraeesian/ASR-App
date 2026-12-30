#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
BASE=https://raw.githubusercontent.com/dkaraush/tinyasr/c2e03f26442ab2e4b9e14c3919a85eede2f86d84/models
hash_file() {
  if command -v sha256sum >/dev/null; then sha256sum "$1" | awk '{print $1}'; else shasum -a 256 "$1" | awk '{print $1}'; fi
}
while read -r hash path; do
  if [[ -f "$path" ]] && [[ "$(hash_file "$path")" == "$hash" ]]; then continue; fi
  echo "Downloading $path..."
  tmp="$path.part"
  if ! curl -fL --retry 2 "$BASE/${path##*/}" -o "$tmp" || [[ "$(hash_file "$tmp")" != "$hash" ]]; then
    rm -f "$tmp"; echo "Download or checksum failed: $path" >&2; exit 1
  fi
  mv -f "$tmp" "$path"
done < assets/models/SHA256SUMS
