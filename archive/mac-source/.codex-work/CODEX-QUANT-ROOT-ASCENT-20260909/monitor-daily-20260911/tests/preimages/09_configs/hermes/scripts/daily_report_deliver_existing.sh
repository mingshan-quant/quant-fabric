#!/bin/bash
# Hermes 06:05 delivery path: read-only, never regenerates the report.
set -u

ROOT=/opt/quant-fabric
DATE=$(TZ=Asia/Shanghai date +%Y%m%d)
REPORT="$ROOT/04_reports/daily_report_${DATE}.md"

if [ ! -s "$REPORT" ]; then
    echo "V6 日报投递失败：06:00 主报不存在或为空。path=$REPORT"
    exit 1
fi

AGE=$(( $(date +%s) - $(stat -c %Y "$REPORT") ))
if [ "$AGE" -gt 7200 ]; then
    echo "V6 日报投递失败：主报超过 2 小时，拒绝发送旧快照。path=$REPORT age_seconds=$AGE"
    exit 1
fi

cat "$REPORT"
