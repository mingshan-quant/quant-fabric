#!/usr/bin/env bash
set -uo pipefail
ROOT="/opt/quant-fabric"
LOG="$ROOT/05_logs/cloud-hub-01_hermes_model_qq_001.log"
REPORT="$ROOT/04_reports/cloud-hub-01_hermes_model_qq_001.md"
CONFIG_DIR="$ROOT/09_configs/hermes"
ENV_PATH="$CONFIG_DIR/.env"
CONFIG_PATH="$CONFIG_DIR/config.yaml"
INSTALL_DIR="$ROOT/06_services/hermes/hermes-agent"
HERMES="$INSTALL_DIR/venv/bin/hermes"
HERMES_LOG_DIR="$ROOT/05_logs/hermes"
RUNNER="$ROOT/10_scripts/hermes_gateway_cloud_hub_run.sh"
SERVICE_NAME="hermes-gateway-cloud-hub.service"
SERVICE_FILE="/etc/systemd/system/$SERVICE_NAME"
mkdir -p "$ROOT/05_logs" "$ROOT/04_reports" "$HERMES_LOG_DIR"
exec >> "$LOG" 2>&1
redact_stream() {
  sed -E 's/(sk-)[A-Za-z0-9_-]+/\1[REDACTED]/g; s/(QQ_CLIENT_SECRET=).+/\1[REDACTED]/g; s/(Authorization: Bearer )[A-Za-z0-9._-]+/\1[REDACTED]/g; s/(api[_-]?key[=: ]+)[A-Za-z0-9._-]+/\1[REDACTED]/Ig; s/(client[_-]?secret[=: ]+)[A-Za-z0-9._-]+/\1[REDACTED]/Ig'
}
log(){ printf '[%s] %s\n' "$(date -Is)" "$*"; }
run_capture(){ label="$1"; shift; log "RUN[$label]: $*"; "$@" 2>&1 | redact_stream; rc=${PIPESTATUS[0]}; log "RC[$label]=$rc"; return "$rc"; }
log "===== hermes model qq configure/start begin ====="
log "Secret status: DEEPSEEK_API_KEY=$(grep -q '^DEEPSEEK_API_KEY=.' "$ENV_PATH" && echo '[SET]' || echo '[MISSING]'), QQ_APP_ID=$(grep -q '^QQ_APP_ID=.' "$ENV_PATH" && echo '[SET]' || echo '[MISSING]'), QQ_CLIENT_SECRET=$(grep -q '^QQ_CLIENT_SECRET=.' "$ENV_PATH" && echo '[SET]' || echo '[MISSING]')"
chmod 600 "$ENV_PATH"
ENV_MODE="$(stat -c %a "$ENV_PATH" 2>/dev/null || echo missing)"
HERMES_VERSION="$(HERMES_HOME="$CONFIG_DIR" "$HERMES" --version 2>/dev/null | head -1 || true)"
run_capture hermes_status_before env HERMES_HOME="$CONFIG_DIR" "$HERMES" status --all || true
MODEL_TEST_SUCCESS="no"
MODEL_TEST_ERROR=""
set -a
. "$ENV_PATH"
set +a
MODEL_TEST_OUT="$("$INSTALL_DIR/venv/bin/python" - <<'PY' 2>&1
import os, sys
from openai import OpenAI
key = os.environ.get('DEEPSEEK_API_KEY', '').strip()
base_url = os.environ.get('DEEPSEEK_BASE_URL', 'https://api.deepseek.com').strip()
model = os.environ.get('HERMES_MODEL', 'deepseek-v4-pro').strip()
if not key:
    print('MODEL_TEST_MISSING_KEY')
    sys.exit(2)
try:
    client = OpenAI(api_key=key, base_url=base_url, timeout=45.0)
    resp = client.chat.completions.create(
        model=model,
        messages=[{'role': 'user', 'content': 'ping'}],
        max_tokens=8,
        temperature=0,
    )
    text = (resp.choices[0].message.content or '').strip()
    print('MODEL_TEST_OK response_len=%d' % len(text))
except Exception as exc:
    print('MODEL_TEST_FAIL %s: %s' % (exc.__class__.__name__, str(exc)[:240]))
    sys.exit(1)
PY
)"
model_rc=$?
printf '%s\n' "$MODEL_TEST_OUT" | redact_stream
if [ "$model_rc" -eq 0 ] && printf '%s' "$MODEL_TEST_OUT" | grep -q 'MODEL_TEST_OK'; then MODEL_TEST_SUCCESS="yes"; else MODEL_TEST_ERROR="$(printf '%s' "$MODEL_TEST_OUT" | redact_stream | tr '\n' ' ' | cut -c1-300)"; fi
cat > "$SERVICE_FILE" <<SERVICE_EOF
[Unit]
Description=Hermes Gateway Cloud Hub
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
WorkingDirectory=$INSTALL_DIR
EnvironmentFile=$ENV_PATH
Environment=HERMES_HOME=$CONFIG_DIR
Environment=HERMES_ACCEPT_HOOKS=1
Environment=PYTHONUNBUFFERED=1
ExecStart=$RUNNER
Restart=always
RestartSec=10
KillSignal=SIGTERM
TimeoutStopSec=30

[Install]
WantedBy=multi-user.target
SERVICE_EOF
chmod 644 "$SERVICE_FILE"
run_capture systemctl_daemon_reload systemctl daemon-reload || true
run_capture systemctl_enable systemctl enable hermes-gateway-cloud-hub || true
run_capture systemctl_start systemctl start hermes-gateway-cloud-hub || true
sleep 12
SYSTEMD_ACTIVE="$(systemctl is-active hermes-gateway-cloud-hub 2>/dev/null || echo inactive)"
run_capture systemctl_status systemctl status hermes-gateway-cloud-hub --no-pager || true
run_capture journal_tail journalctl -u hermes-gateway-cloud-hub -n 100 --no-pager || true
QQ_CONNECTED="no"
QQ_ERROR=""
if grep -Eiq '\[QQBot(:|\])|QQBot:|QQ startup|Connected' "$HERMES_LOG_DIR/gateway.log" "$HERMES_LOG_DIR/gateway.err" 2>/dev/null; then
  if grep -Eiq 'QQBot.*Connected|\[QQBot[^]]*\] Connected' "$HERMES_LOG_DIR/gateway.log" "$HERMES_LOG_DIR/gateway.err" 2>/dev/null; then QQ_CONNECTED="yes"; fi
  QQ_ERROR="$(grep -Eih 'QQ startup failed|qq_connect_error|QQBot.*failed|QQBot.*error' "$HERMES_LOG_DIR/gateway.log" "$HERMES_LOG_DIR/gateway.err" 2>/dev/null | tail -5 | redact_stream | tr '\n' ' ' | cut -c1-500)"
fi
GATEWAY_STARTED="no"
if [ "$SYSTEMD_ACTIVE" = "active" ]; then GATEWAY_STARTED="yes"; fi
run_capture gateway_status env HERMES_HOME="$CONFIG_DIR" "$HERMES" gateway status || true
run_capture hermes_status_after env HERMES_HOME="$CONFIG_DIR" "$HERMES" status --all || true
run_capture service_restart systemctl restart hermes-gateway-cloud-hub || true
sleep 12
SYSTEMD_ACTIVE_AFTER_RESTART="$(systemctl is-active hermes-gateway-cloud-hub 2>/dev/null || echo inactive)"
run_capture systemctl_status_after_restart systemctl status hermes-gateway-cloud-hub --no-pager || true
run_capture journal_tail_after_restart journalctl -u hermes-gateway-cloud-hub -n 100 --no-pager || true
if grep -Eiq 'QQBot.*Connected|\[QQBot[^]]*\] Connected' "$HERMES_LOG_DIR/gateway.log" "$HERMES_LOG_DIR/gateway.err" 2>/dev/null; then QQ_CONNECTED="yes"; fi
if [ "$SYSTEMD_ACTIVE_AFTER_RESTART" = "active" ]; then GATEWAY_STARTED="yes"; else GATEWAY_STARTED="no"; fi
SECRET_LEAKS="no"
if grep -R --exclude='.env' -E 'sk-[A-Za-z0-9_-]{16,}|NhomW3MRJyPcgXAY' "$ROOT/05_logs" "$REPORT" 2>/dev/null | grep -v 'cloud-hub-01_hermes_model_qq_001.log' >/dev/null; then SECRET_LEAKS="yes"; fi
# The main operation log is produced through redaction, but check it too for high confidence.
if grep -E 'sk-[A-Za-z0-9_-]{16,}|NhomW3MRJyPcgXAY' "$LOG" >/dev/null 2>&1; then SECRET_LEAKS="yes"; log "SECRET_LEAK_CHECK=found_sensitive_pattern_in_operation_log"; else log "SECRET_LEAK_CHECK=no_sensitive_pattern_in_operation_log"; fi
DEEPSEEK_STATUS="$(grep -q '^DEEPSEEK_API_KEY=.' "$ENV_PATH" && echo '[SET]' || echo '[MISSING]')"
QQ_APP_ID_STATUS="$(grep -q '^QQ_APP_ID=.' "$ENV_PATH" && echo '[SET]' || echo '[MISSING]')"
QQ_SECRET_STATUS="$(grep -q '^QQ_CLIENT_SECRET=.' "$ENV_PATH" && echo '[SET]' || echo '[MISSING]')"
DEEPSEEK_BASE_URL="$(grep '^DEEPSEEK_BASE_URL=' "$ENV_PATH" | tail -1 | cut -d= -f2-)"
MODEL_NAME="$(grep '^HERMES_MODEL=' "$ENV_PATH" | tail -1 | cut -d= -f2-)"
QQ_MODE="prod (Hermes v0.14.0 QQBot adapter uses official production endpoint; QQ_SANDBOX is metadata only in this runtime)"
OPEN_PORTS="$(ss -tulpen 2>/dev/null || true)"
MEMORY_NOW="$(free -h 2>/dev/null || true)"
DISK_NOW="$(df -h 2>/dev/null || true)"
FAILED_UNITS="$(systemctl --failed --no-pager 2>&1 || true)"
CAN_FREQTRADE="No"
BLOCKER=""
if [ "$MODEL_TEST_SUCCESS" = "yes" ] && [ "$QQ_CONNECTED" = "yes" ] && [ "$SYSTEMD_ACTIVE_AFTER_RESTART" = "active" ] && [ "$SECRET_LEAKS" = "no" ]; then
  CAN_FREQTRADE="Yes"
  BLOCKER="none"
else
  BLOCKER="model_test=$MODEL_TEST_SUCCESS; qq_connected=$QQ_CONNECTED; systemd_active=$SYSTEMD_ACTIVE_AFTER_RESTART; secret_leaks=$SECRET_LEAKS; qq_error=${QQ_ERROR:-none}; model_error=${MODEL_TEST_ERROR:-none}"
fi
cat > "$REPORT" <<EOF
# cloud-hub-01 Hermes Model and QQ Report 001

Generated at: $(date -Is)

## Hermes 版本

${HERMES_VERSION:-unknown}

## Hermes 安装路径

$INSTALL_DIR

## Hermes 可执行入口

$HERMES

## config.yaml 路径

$CONFIG_PATH

## .env 路径

$ENV_PATH

## .env 权限是否 600

$([ "$ENV_MODE" = "600" ] && echo Yes || echo No) (mode: $ENV_MODE)

## DeepSeek Base URL

$DEEPSEEK_BASE_URL

## 模型名

$MODEL_NAME

## DeepSeek API Key 状态

$DEEPSEEK_STATUS

## QQ_APP_ID 状态

$QQ_APP_ID_STATUS

## QQ_CLIENT_SECRET 状态

$QQ_SECRET_STATUS

## QQ 模式

$QQ_MODE

## Gateway 服务名

$SERVICE_NAME

## Gateway systemd 状态

$SYSTEMD_ACTIVE_AFTER_RESTART

## 模型最小测试是否成功

$MODEL_TEST_SUCCESS

## QQ 连接测试是否成功

$QQ_CONNECTED

## QQ 连接备注

${QQ_ERROR:-none}

## 当前开放端口

\`\`\`text
$OPEN_PORTS
\`\`\`

## 当前内存状态

\`\`\`text
$MEMORY_NOW
\`\`\`

## 当前磁盘状态

\`\`\`text
$DISK_NOW
\`\`\`

## systemctl failed 状态

\`\`\`text
$FAILED_UNITS
\`\`\`

## 是否可以进入下一阶段：安装量化基础环境 Freqtrade

$CAN_FREQTRADE

## 如果不能进入，卡点是什么

$BLOCKER
EOF
chmod 644 "$REPORT"
log "REPORT_OK=$REPORT"
log "SUMMARY model_test=$MODEL_TEST_SUCCESS qq_connected=$QQ_CONNECTED gateway_started=$GATEWAY_STARTED systemd=$SYSTEMD_ACTIVE_AFTER_RESTART can_freqtrade=$CAN_FREQTRADE"
log "===== hermes model qq configure/start end ====="
