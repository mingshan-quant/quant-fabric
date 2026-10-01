#!/usr/bin/env bash
set -euo pipefail
umask 077
BASE=$(cd -- "$(dirname -- "$0")" && pwd)
EXPECTED=/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/integrated-20260912/hermes-upgrade
test "$BASE" = "$EXPECTED"
OLD=/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.1-2237be355906-20260909
NEW="$BASE/candidate"
"$OLD/venv/bin/python" -B "$BASE/inspect_hub.py" > "$BASE/build-target.json"
test "$(readlink -f /opt/quant-fabric/06_services/hermes/hermes-agent)" = "$OLD"
test "$(git -C "$NEW" rev-parse HEAD)" = 939e45c91d751fadd94dcd1b873ac3cb44846213
mkdir -p "$BASE/build-home" "$BASE/tmp" "$BASE/cache"
export HOME="$BASE/build-home" TMPDIR="$BASE/tmp" UV_CACHE_DIR="$BASE/cache"
export UV_CONCURRENT_BUILDS=1 UV_CONCURRENT_INSTALLS=1 UV_CONCURRENT_DOWNLOADS=1
export UV_LINK_MODE=hardlink PYTHONDONTWRITEBYTECODE=1
UV=/root/.local/bin/uv
if test ! -e "$NEW/venv"; then
  "$UV" venv --no-python-downloads --python "$OLD/venv/bin/python" "$NEW/venv"
else
  test -f "$NEW/venv/pyvenv.cfg"
  "$NEW/venv/bin/python" -I -c 'import sys; from pathlib import Path; assert Path(sys.prefix).resolve()==Path(sys.argv[1]).resolve()' "$NEW/venv"
fi
"$UV" pip install --python "$NEW/venv/bin/python" --strict --only-binary :all: --no-binary hermes-agent -e "$NEW" -r "$BASE/requirements.txt"
"$UV" pip check --python "$NEW/venv/bin/python"
test "$(readlink -f /opt/quant-fabric/06_services/hermes/hermes-agent)" = "$OLD"
test -z "$(git -C "$NEW" status --porcelain=v1 --untracked-files=no)"
printf 'CANDIDATE_ENVIRONMENT_BUILT_NOT_ACTIVATED\n'
