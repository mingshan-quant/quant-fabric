#!/bin/bash
# P1: evolution_sentinel.sh — 检测五进化账本是否每日有新行
# 路径: /opt/quant-fabric/09_configs/hermes/scripts/evolution_sentinel.sh
# 用法: no_agent cron, deliver to QQ on alert only (empty stdout = silent = no alarm)
# 规则: 五个账本中任意一个最新条目日期 < 昨天 → 上浮告警

ROOT=/opt/quant-fabric
LEDGER=$ROOT/14_ledgers
PYTHON=/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11
ATTENTION_GATE=$ROOT/10_scripts/owner_attention_gate.py
NOW=$(date +%Y-%m-%d)
YESTERDAY=$(date -d "yesterday" +%Y-%m-%d)

# Capture this script's existing alert output, then gate only the QQ delivery
# projection. Ledger reads and the cron execution remain unchanged.
OUTPUT=$(mktemp)
exec 3>&1
exec >"$OUTPUT"
trap 'rm -f "$OUTPUT"' EXIT

# 五个进化账本
LEDGERS=(
  "$LEDGER/daily_five_dimension_delta.jsonl"
  "$LEDGER/daily_five_dimension_snapshot.jsonl"
  "$LEDGER/profit_evolution_trace.jsonl"
  "$LEDGER/self_growth_decision.jsonl"
  "$LEDGER/worker_value_trace.jsonl"
)

MISSING=()
STALE=()

for ledger in "${LEDGERS[@]}"; do
  name=$(basename "$ledger")
  if [ ! -f "$ledger" ]; then
    MISSING+=("$name")
    continue
  fi
  # 取最后一行，提取 date 字段
  last_date=$(tail -1 "$ledger" 2>/dev/null | python3 -c "
import sys, json
try:
    d = json.loads(sys.stdin.read().strip())
    print(d.get('date', ''))
except:
    print('PARSE_ERROR')
" 2>/dev/null)
  
  if [ -z "$last_date" ] || [ "$last_date" = "PARSE_ERROR" ]; then
    STALE+=("$name(parse_error)")
  elif [ "$last_date" != "$NOW" ] && [ "$last_date" != "$YESTERDAY" ]; then
    STALE+=("$name(last=$last_date)")
  fi
done

# 输出告警（非空→QQ推送）
if [ ${#MISSING[@]} -gt 0 ] || [ ${#STALE[@]} -gt 0 ]; then
  echo "⚠️ **进化账本断链告警**"
  echo ""
  if [ ${#MISSING[@]} -gt 0 ]; then
    echo "**缺失**: ${MISSING[*]}"
  fi
  if [ ${#STALE[@]} -gt 0 ]; then
    echo "**陈旧**: ${STALE[*]}"
  fi
  echo ""
  echo "**根因**: daily_evolution_organ.py 未生成 $NOW / $YESTERDAY 的新行"
  echo "**影响**: Section 9 五维进化对比数据陈旧"
  echo "**自修**: Hub需检查 daily_report.sh Section 9 调用是否成功 → 必要时手动运行 daily_evolution_organ.py"
  echo ""
  echo "*归口: evolution_sentinel v1 | $(date -Iseconds)*"
fi

# 静默退出：若所有账本都有 $NOW 或 $YESTERDAY 的新行 → stdout为空 → QQ不推送
exec >&3
if [ -s "$OUTPUT" ]; then
  if "$PYTHON" "$ATTENTION_GATE" --job-id evolution-sentinel-daily --category evolution --text "$(cat "$OUTPUT")"; then
    cat "$OUTPUT"
  else
    status=$?
    if [ "$status" -ne 10 ]; then
      printf 'OWNER_ATTENTION_GATE_FAILED exit=%s\n' "$status" >&2
      exit "$status"
    fi
  fi
fi
