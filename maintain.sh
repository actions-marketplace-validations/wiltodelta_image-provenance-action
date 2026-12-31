#!/usr/bin/env bash
# Deterministic two-tier quality gate for image-provenance-action.
# Modes:
#   ./maintain.sh            fast commit gate (lint/syntax + unittest suite)
#   ./maintain.sh --release  full release gate (or GATE_RELEASE=1): adds action.yml and Dockerfile checks

set -euo pipefail
cd "$(dirname "$0")"

MODE="commit"
for arg in "$@"; do
  case "$arg" in
    --release) MODE="release" ;;
    *) echo "usage: $0 [--release]" >&2; exit 2 ;;
  esac
done
if [ "${GATE_RELEASE:-0}" = "1" ]; then
  MODE="release"
fi

if command -v uvx >/dev/null 2>&1; then
  uvx ruff check inspect_images.py test_action.py
elif command -v ruff >/dev/null 2>&1; then
  ruff check inspect_images.py test_action.py
fi
python3 -B -c "import ast, pathlib; [ast.parse(pathlib.Path(f).read_text(encoding='utf-8'), filename=f) for f in ('inspect_images.py', 'test_action.py')]"

if command -v remove-ai-watermarks >/dev/null 2>&1; then
  PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest -v test_action.py
elif command -v uv >/dev/null 2>&1; then
  pkg="$(sed -n 's/.*\(remove-ai-watermarks==[^[:space:]]*\).*/\1/p' Dockerfile | head -n 1)"
  test -n "$pkg"
  PYTHONDONTWRITEBYTECODE=1 uv run --no-project --with "$pkg" python -B -m unittest -v test_action.py
else
  echo "error: install remove-ai-watermarks on PATH or install uv" >&2
  exit 1
fi

if [ "$MODE" = "release" ]; then
  python3 -B - <<'PY'
from pathlib import Path

action = Path("action.yml").read_text(encoding="utf-8")
for required in ("name:", "description:", "inputs:", "outputs:", "runs:"):
    assert required in action, f"action.yml missing {required}"
dockerfile = Path("Dockerfile").read_text(encoding="utf-8")
assert "remove-ai-watermarks==" in dockerfile, "Dockerfile must pin remove-ai-watermarks"
print("Release action.yml and Dockerfile checks verified.")
PY
fi
