#!/usr/bin/env bash
# Retained interpreter/dependencies only; no network service or trading entry.
set -euo pipefail
cd /workspace/quant-fabric
test ! -L /workspace/.work
mkdir -p /workspace/.work
export UV_CACHE_DIR=/workspace/.work/uv-cache
export UV_PYTHON_INSTALL_DIR=/workspace/.work/python
uv python install --no-bin 3.11.16
if [ ! -e /workspace/.work/stdlib-venv ]; then
  /workspace/.work/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11 -I -m venv /workspace/.work/stdlib-venv
fi
/workspace/.work/stdlib-venv/bin/python -I -c 'import sys; assert sys.version_info[:3] == (3, 11, 16); print(sys.version)'
