#!/usr/bin/env bash
set -euo pipefail
if (( $# > 1 )); then
  echo 'Usage: bash install.sh [skills-directory]' >&2
  exit 2
fi
src="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
skills="${1:-${CODEX_HOME:-$HOME/.codex}/skills}"
dst="$skills/finite-state-model"
if [[ -e "$dst" || -L "$dst" ]]; then
  printf 'Already exists, nothing changed: %s\n' "$dst" >&2
  exit 1
fi
mkdir -p -- "$skills"
mkdir -- "$dst"
cp -- "$src/SKILL.md" "$src/LICENSE" "$dst/"
cp -R -- "$src/agents" "$src/assets" "$src/references" "$src/scripts" "$dst/"
printf 'Installed finite-state-model in %s\n' "$dst"
