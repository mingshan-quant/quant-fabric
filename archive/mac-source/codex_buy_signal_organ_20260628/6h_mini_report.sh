#!/bin/bash
set -euo pipefail

PY=/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
OUT=/opt/quant-fabric/04_reports/6h_mini_report_latest.md
TMP="${OUT}.tmp"

"$PY" /opt/quant-fabric/10_scripts/daily_control_plane.py > "$TMP"
mv "$TMP" "$OUT"
echo "$OUT"
