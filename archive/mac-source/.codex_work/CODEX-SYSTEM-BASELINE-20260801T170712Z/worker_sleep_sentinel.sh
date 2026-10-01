#!/bin/bash
set -euo pipefail

PY=/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11
exec "$PY" /opt/quant-fabric/10_scripts/autonomy_sleep_wake.py
