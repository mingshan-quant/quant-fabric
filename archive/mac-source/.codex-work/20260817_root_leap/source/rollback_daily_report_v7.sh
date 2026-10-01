#!/usr/bin/env bash
set -euo pipefail
TARGET=/opt/quant-fabric/10_scripts/daily_report_v6.py
BACKUP="${1:?backup path required}"
test -f "$BACKUP"
install -m 0755 "$BACKUP" "$TARGET"
python3 -m py_compile "$TARGET"
sha256sum "$TARGET"
