#!/usr/bin/env bash
# Idempotent Cursor cloud / local install: skip when uv.lock and pyproject.toml are unchanged.
# Writes only .venv/ (through uv sync) and .cursor/.install-lock-hash, except that when uv is missing it
# installs uv into ~/.local/bin first. No secrets, no git config.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

HASH_FILE="$ROOT/.cursor/.install-lock-hash"
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"

sha256() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum | awk '{print $1}'
  else
    shasum -a 256 | awk '{print $1}'
  fi
}

hash_inputs() {
  local f
  for f in uv.lock pyproject.toml; do
    printf '%s\0' "$f"
    if [[ -f "$f" ]]; then cat "$f"; fi
    printf '\0'
  done | sha256
}

CURRENT="$(hash_inputs)"
if [[ -d "$ROOT/.venv" && -f "$HASH_FILE" ]]; then
  PREV="$(tr -d '[:space:]' <"$HASH_FILE" || true)"
  if [[ -n "$PREV" && "$PREV" == "$CURRENT" ]]; then
    echo "install-deps: skipped (uv.lock and pyproject.toml unchanged and .venv present, hash $CURRENT)"
    exit 0
  fi
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "install-deps: uv not found; installing it" >&2
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

uv sync --locked --group dev

printf '%s\n' "$CURRENT" >"$HASH_FILE"
echo "install-deps: synced (hash $CURRENT)"
