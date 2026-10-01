#!/bin/bash
# wrapper for daily_evolution_organ.py — ensures correct Python 3.11 is used
exec /root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11 /opt/quant-fabric/10_scripts/daily_evolution_organ.py
