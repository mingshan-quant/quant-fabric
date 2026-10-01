#!/usr/bin/env bash
set -euo pipefail

ROOT="/opt/quant-fabric"
BASE="$ROOT/06_services/hermes"
STAMP="20260902T003000+0800"
TARGET="$BASE/hermes-agent-v0.21.0-$STAMP"
PYTHON="$ROOT/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python"
UV="$ROOT/09_configs/hermes/bin/uv"
REPORT="$ROOT/04_reports/CODEX-PROFIT-EVIDENCE-ORCHESTRATION-STATE-MACHINE-ROOT-CLOSURE-20260901"
EXPECTED_COMMIT="29112bef099274229cadff79cdff7bf7b99c4b77"

test ! -e "$TARGET"
git clone --depth 1 --branch v2026.8.31 --single-branch \
  https://github.com/NousResearch/hermes-agent.git "$TARGET"
test "$(git -C "$TARGET" rev-parse HEAD)" = "$EXPECTED_COMMIT"
cd "$TARGET"

export UV_PROJECT_ENVIRONMENT="$TARGET/venv"
"$UV" sync --locked --python "$PYTHON" --extra all

test -x "$TARGET/venv/bin/hermes"
"$TARGET/venv/bin/hermes" --version
"$TARGET/venv/bin/python" - <<'PY'
import sys
import hermes_cli.main
print("python", sys.version.split()[0])
print("hermes_import", hermes_cli.main.__file__)
PY

mkdir -p "$REPORT"
{
  printf '%s\n' "release_tag=v2026.8.31"
  printf '%s\n' "release_commit=$(git -C "$TARGET" rev-parse HEAD)"
  printf '%s\n' "pyproject_version=$(grep -m1 '^version' "$TARGET/pyproject.toml")"
  printf '%s\n' "runtime=$("$TARGET/venv/bin/hermes" --version | tr '\n' ' ')"
  printf '%s\n' "target=$TARGET"
  printf '%s\n' "venv=$TARGET/venv"
  printf '%s\n' "uv=$($UV --version | tr '\n' ' ')"
} > "$REPORT/hermes_build_target.txt"
printf 'BUILD_SUCCESS=%s\nTARGET=%s\nVENV=%s\n' "$(date -Is)" "$TARGET" "$TARGET/venv"
