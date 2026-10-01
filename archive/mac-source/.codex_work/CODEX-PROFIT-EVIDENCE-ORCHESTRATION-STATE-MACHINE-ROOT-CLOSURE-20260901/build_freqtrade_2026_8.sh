#!/usr/bin/env bash
set -euo pipefail

ROOT="/opt/quant-fabric"
BASE="$ROOT/04_reports/CODEX-PROFIT-EVIDENCE-ORCHESTRATION-STATE-MACHINE-ROOT-CLOSURE-20260901"
STAMP="$(date +%Y%m%dT%H%M%S%z)"
BUILD="$ROOT/06_services/freqtrade/freqtrade-2026.8-$STAMP"
VENV="$ROOT/06_services/freqtrade/venv-2026.8-$STAMP"
EXPECTED="9f10e357a93c1dcf10c2a2b367659214d89c073e"
PY="/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11"

mkdir -p "$ROOT/05_logs/maintenance"
printf '%s\n%s\n' "$BUILD" "$VENV" > "$BASE/freqtrade_build_target.txt"
git clone --depth 1 --branch 2026.8 https://github.com/freqtrade/freqtrade.git "$BUILD"
cd "$BUILD"
test "$(git rev-parse HEAD)" = "$EXPECTED"
"$PY" -m venv "$VENV"
PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 "$VENV/bin/python" -m pip install --upgrade pip wheel setuptools
PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 "$VENV/bin/python" -m pip install --upgrade -r requirements.txt -r requirements-hyperopt.txt -r requirements-freqai.txt
PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 "$VENV/bin/python" -m pip install -e .
"$VENV/bin/python" -m pip freeze > "$BASE/freqtrade-2026.8-pip-freeze.txt"
"$VENV/bin/python" -m pip show freqtrade ccxt pandas pyarrow > "$BASE/freqtrade-2026.8-package-show.txt"
"$VENV/bin/freqtrade" --version > "$BASE/freqtrade-2026.8-version.txt"
printf 'BUILD_SUCCESS=%s\nBUILD=%s\nVENV=%s\n' "$(date --iso-8601=seconds)" "$BUILD" "$VENV"
