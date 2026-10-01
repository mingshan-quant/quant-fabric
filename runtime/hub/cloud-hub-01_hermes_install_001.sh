#!/usr/bin/env bash
set -uo pipefail
ROOT="/opt/quant-fabric"
SERVICE_ROOT="$ROOT/06_services/hermes"
INSTALL_DIR="$SERVICE_ROOT/hermes-agent"
CONFIG_DIR="$ROOT/09_configs/hermes"
HERMES_LOG_DIR="$ROOT/05_logs/hermes"
BACKUP_DIR="$ROOT/08_backups/hermes"
LOG="$ROOT/05_logs/cloud-hub-01_hermes_install_001.log"
REPORT="$ROOT/04_reports/cloud-hub-01_hermes_install_001.md"
REPO_URL="https://github.com/NousResearch/hermes-agent.git"
BRANCH="main"
VENV_DIR="$INSTALL_DIR/venv"
mkdir -p "$SERVICE_ROOT" "$CONFIG_DIR" "$HERMES_LOG_DIR" "$BACKUP_DIR" "$ROOT/04_reports" "$ROOT/05_logs"
: > "$LOG"
exec >> "$LOG" 2>&1

log() {
  printf '[%s] %s\n' "$(date -Is)" "$*"
}

run_cmd() {
  log "RUN: $*"
  "$@"
  local rc=$?
  if [ "$rc" -eq 0 ]; then
    log "OK: $*"
  else
    log "FAIL($rc): $*"
  fi
  return "$rc"
}

run_shell() {
  local label="$1"
  local cmd="$2"
  log "RUN[$label]: $cmd"
  bash -lc "$cmd"
  local rc=$?
  if [ "$rc" -eq 0 ]; then
    log "OK[$label]"
  else
    log "FAIL[$label] rc=$rc"
  fi
  return "$rc"
}

capture_output() {
  local label="$1"
  shift
  log "CAPTURE[$label]: $*"
  "$@"
  local rc=$?
  log "CAPTURE_RC[$label]: $rc"
  return "$rc"
}

log "===== cloud-hub-01 hermes install 001 begin ====="
log "Boundary: no Hermes Gateway start, no QQ configuration, no model API key, no Freqtrade, no trading service."
log "Official repo: $REPO_URL"

CLONE_STATUS="not_run"
GIT_REMOTE="unknown"
GIT_BRANCH="unknown"
GIT_COMMIT="unknown"
UV_STATUS="not_run"
PYTHON311_STATUS="not_run"
VENV_STATUS="not_run"
DEPS_STATUS="not_run"
ENTRY_STATUS="missing"
VERSION_STATUS="not_run"
HERMES_VERSION="unknown"
HERMES_ENTRY="$VENV_DIR/bin/hermes"
INSTALL_SUCCESS="no"
TEMPLATES_STATUS="not_run"
NODE_NPM_STATUS="not_run_intentionally"

if [ -d "$INSTALL_DIR/.git" ]; then
  existing_remote="$(git -C "$INSTALL_DIR" remote get-url origin 2>/dev/null || true)"
  log "Existing git checkout detected at $INSTALL_DIR with origin=$existing_remote"
  if [ "$existing_remote" = "$REPO_URL" ] || [ "$existing_remote" = "git@github.com:NousResearch/hermes-agent.git" ]; then
    CLONE_STATUS="existing_official_checkout"
    run_cmd git -C "$INSTALL_DIR" fetch --prune origin || true
    run_cmd git -C "$INSTALL_DIR" checkout "$BRANCH" || true
    run_cmd git -C "$INSTALL_DIR" pull --ff-only origin "$BRANCH" || true
  else
    CLONE_STATUS="failed_existing_non_official_remote:$existing_remote"
    log "Refusing to overwrite existing non-official checkout."
  fi
elif [ -e "$INSTALL_DIR" ] && [ "$(ls -A "$INSTALL_DIR" 2>/dev/null)" ]; then
  CLONE_STATUS="failed_existing_non_empty_non_git_dir"
  log "Refusing to overwrite non-empty non-git directory: $INSTALL_DIR"
else
  rm -rf "$INSTALL_DIR"
  if run_cmd git clone --branch "$BRANCH" "$REPO_URL" "$INSTALL_DIR"; then
    CLONE_STATUS="cloned"
  else
    CLONE_STATUS="failed_clone"
  fi
fi

if [ -d "$INSTALL_DIR/.git" ]; then
  GIT_REMOTE="$(git -C "$INSTALL_DIR" remote get-url origin 2>/dev/null || echo unknown)"
  GIT_BRANCH="$(git -C "$INSTALL_DIR" branch --show-current 2>/dev/null || echo unknown)"
  GIT_COMMIT="$(git -C "$INSTALL_DIR" rev-parse HEAD 2>/dev/null || echo unknown)"
fi
log "GIT_REMOTE=$GIT_REMOTE"
log "GIT_BRANCH=$GIT_BRANCH"
log "GIT_COMMIT=$GIT_COMMIT"

export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
UV_BIN=""
if command -v uv >/dev/null 2>&1; then
  UV_BIN="$(command -v uv)"
  UV_STATUS="existing:$UV_BIN"
elif [ -x "$HOME/.local/bin/uv" ]; then
  UV_BIN="$HOME/.local/bin/uv"
  UV_STATUS="existing:$UV_BIN"
elif [ -x "$HOME/.cargo/bin/uv" ]; then
  UV_BIN="$HOME/.cargo/bin/uv"
  UV_STATUS="existing:$UV_BIN"
else
  UV_INSTALLER="/tmp/hermes_uv_install_001.sh"
  if run_cmd curl -fsSL https://astral.sh/uv/install.sh -o "$UV_INSTALLER"; then
    if run_cmd sh "$UV_INSTALLER"; then
      export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
      if command -v uv >/dev/null 2>&1; then
        UV_BIN="$(command -v uv)"
        UV_STATUS="installed:$UV_BIN"
      elif [ -x "$HOME/.local/bin/uv" ]; then
        UV_BIN="$HOME/.local/bin/uv"
        UV_STATUS="installed:$UV_BIN"
      elif [ -x "$HOME/.cargo/bin/uv" ]; then
        UV_BIN="$HOME/.cargo/bin/uv"
        UV_STATUS="installed:$UV_BIN"
      else
        UV_STATUS="failed_binary_not_found_after_install"
      fi
    else
      UV_STATUS="failed_installer_run"
    fi
  else
    UV_STATUS="failed_installer_download"
  fi
fi
if [ -n "$UV_BIN" ]; then
  capture_output "uv_version" "$UV_BIN" --version || true
fi
log "UV_STATUS=$UV_STATUS"

if [ -n "$UV_BIN" ] && [ -d "$INSTALL_DIR/.git" ]; then
  if "$UV_BIN" python find 3.11 >/tmp/hermes_uv_py311_path.txt 2>>"$LOG"; then
    PYTHON311_STATUS="existing:$((cat /tmp/hermes_uv_py311_path.txt) 2>/dev/null)"
  else
    if run_cmd "$UV_BIN" python install 3.11; then
      PY311_PATH="$($UV_BIN python find 3.11 2>/dev/null || true)"
      PYTHON311_STATUS="installed:${PY311_PATH:-unknown}"
    else
      PYTHON311_STATUS="failed_install_python_3.11"
    fi
  fi
else
  PYTHON311_STATUS="skipped_uv_or_repo_missing"
fi
log "PYTHON311_STATUS=$PYTHON311_STATUS"

if [ -n "$UV_BIN" ] && [ -d "$INSTALL_DIR/.git" ]; then
  if [ -x "$VENV_DIR/bin/python" ]; then
    VENV_STATUS="existing:$VENV_DIR"
  else
    if run_cmd "$UV_BIN" venv "$VENV_DIR" --python 3.11; then
      VENV_STATUS="created:$VENV_DIR"
    else
      VENV_STATUS="failed_create_venv"
    fi
  fi
fi
log "VENV_STATUS=$VENV_STATUS"
if [ -x "$VENV_DIR/bin/python" ]; then
  capture_output "venv_python_version" "$VENV_DIR/bin/python" --version || true
fi

if [ -n "$UV_BIN" ] && [ -x "$VENV_DIR/bin/python" ] && [ -f "$INSTALL_DIR/pyproject.toml" ]; then
  cd "$INSTALL_DIR"
  if run_shell "uv_sync_all_locked" "UV_PROJECT_ENVIRONMENT='$VENV_DIR' '$UV_BIN' sync --extra all --locked"; then
    DEPS_STATUS="success_uv_sync_all_locked"
  else
    DEPS_STATUS="failed_uv_sync_all_locked"
  fi
fi
log "DEPS_STATUS=$DEPS_STATUS"

if [ -x "$HERMES_ENTRY" ]; then
  ENTRY_STATUS="available:$HERMES_ENTRY"
elif [ -x "$INSTALL_DIR/hermes" ]; then
  HERMES_ENTRY="$INSTALL_DIR/hermes"
  ENTRY_STATUS="available:$HERMES_ENTRY"
else
  ENTRY_STATUS="missing"
fi
log "ENTRY_STATUS=$ENTRY_STATUS"

if [ -x "$HERMES_ENTRY" ]; then
  if command -v timeout >/dev/null 2>&1; then
    VERSION_OUTPUT="$(HERMES_HOME="$CONFIG_DIR" timeout 45 "$HERMES_ENTRY" --version 2>&1)"
    version_rc=$?
  else
    VERSION_OUTPUT="$(HERMES_HOME="$CONFIG_DIR" "$HERMES_ENTRY" --version 2>&1)"
    version_rc=$?
  fi
  log "HERMES_VERSION_RC=$version_rc"
  log "HERMES_VERSION_OUTPUT=$VERSION_OUTPUT"
  if [ "$version_rc" -eq 0 ]; then
    VERSION_STATUS="success"
    HERMES_VERSION="$(printf '%s\n' "$VERSION_OUTPUT" | head -1)"
  else
    VERSION_STATUS="failed_rc_$version_rc"
    HERMES_VERSION="unavailable: $(printf '%s' "$VERSION_OUTPUT" | tr '\n' ' ' | cut -c1-240)"
  fi
fi
log "VERSION_STATUS=$VERSION_STATUS"
log "HERMES_VERSION=$HERMES_VERSION"

cat > "$CONFIG_DIR/config.yaml.example" <<'YAML'
node:
  node_id: cloud-hub-01
  role: hub
  project: distributed-quant-fabric

paths:
  hermes_home: /opt/quant-fabric/09_configs/hermes
  hermes_logs: /opt/quant-fabric/05_logs/hermes
  hermes_backups: /opt/quant-fabric/08_backups/hermes

llm:
  provider: ${HERMES_LLM_PROVIDER}
  model: ${HERMES_LLM_MODEL}
  api_key_env: DEEPSEEK_API_KEY
  base_url: ${HERMES_LLM_BASE_URL}

messaging:
  qq:
    enabled: false
    app_id_env: QQ_APP_ID
    app_secret_env: QQ_APP_SECRET
    bot_token_env: QQ_BOT_TOKEN

trading:
  enabled: false
  binance_api_key_env: BINANCE_API_KEY
  binance_api_secret_env: BINANCE_API_SECRET

gateway:
  enabled: false
  bind_host: 127.0.0.1
  port: ${HERMES_GATEWAY_PORT}
YAML

cat > "$CONFIG_DIR/.env.example" <<'ENV'
HERMES_LLM_PROVIDER=REPLACE_WITH_PROVIDER_NAME
HERMES_LLM_MODEL=REPLACE_WITH_MODEL_NAME
HERMES_LLM_BASE_URL=REPLACE_WITH_PROVIDER_BASE_URL
DEEPSEEK_API_KEY=REPLACE_WITH_DEEPSEEK_API_KEY

QQ_APP_ID=REPLACE_WITH_QQ_APP_ID
QQ_APP_SECRET=REPLACE_WITH_QQ_APP_SECRET
QQ_BOT_TOKEN=REPLACE_WITH_QQ_BOT_TOKEN

BINANCE_API_KEY=REPLACE_WITH_BINANCE_API_KEY
BINANCE_API_SECRET=REPLACE_WITH_BINANCE_API_SECRET

HERMES_GATEWAY_PORT=REPLACE_WITH_GATEWAY_PORT
ENV
chmod 644 "$CONFIG_DIR/config.yaml.example" "$CONFIG_DIR/.env.example"
if [ -f "$CONFIG_DIR/config.yaml.example" ] && [ -f "$CONFIG_DIR/.env.example" ]; then
  TEMPLATES_STATUS="generated"
else
  TEMPLATES_STATUS="failed"
fi
log "TEMPLATES_STATUS=$TEMPLATES_STATUS"

if [ "$CLONE_STATUS" = "cloned" ] || [ "$CLONE_STATUS" = "existing_official_checkout" ]; then
  clone_ok="yes"
else
  clone_ok="no"
fi
if [ "$DEPS_STATUS" = "success_uv_sync_all_locked" ]; then deps_ok="yes"; else deps_ok="no"; fi
if [[ "$ENTRY_STATUS" == available:* ]]; then entry_ok="yes"; else entry_ok="no"; fi
if [ "$VERSION_STATUS" = "success" ]; then version_ok="yes"; else version_ok="no"; fi
if [ "$TEMPLATES_STATUS" = "generated" ]; then templates_ok="yes"; else templates_ok="no"; fi

if [ "$clone_ok" = "yes" ] && [ "$deps_ok" = "yes" ] && [ "$entry_ok" = "yes" ] && [ "$version_ok" = "yes" ] && [ "$templates_ok" = "yes" ]; then
  INSTALL_SUCCESS="yes"
else
  INSTALL_SUCCESS="no"
fi

if [ "$INSTALL_SUCCESS" = "yes" ]; then
  READY_STEP_4="Yes - Hermes is installed; next configure model API credentials."
  READY_STEP_5="Not yet - configure the model API first, then configure QQ communication."
else
  READY_STEP_4="No - Hermes installation is incomplete."
  READY_STEP_5="No - Hermes installation is incomplete."
fi

OPEN_PORTS="$(ss -tulpen 2>/dev/null || true)"
FAILED_UNITS="$(systemctl --failed --no-pager 2>&1 || true)"
MEMORY_NOW="$(free -h 2>/dev/null || true)"
DISK_NOW="$(df -h 2>/dev/null || true)"

cat > "$REPORT" <<EOF
# cloud-hub-01 Hermes Install Report 001

Generated at: $(date -Is)

## Hermes 是否安装成功

$INSTALL_SUCCESS

## 安装路径

$INSTALL_DIR

## venv 路径

$VENV_DIR

## hermes 可执行入口

$HERMES_ENTRY

Entry status: $ENTRY_STATUS

## hermes 版本

$HERMES_VERSION

Version status: $VERSION_STATUS

## git remote / branch / commit

- remote: $GIT_REMOTE
- branch: $GIT_BRANCH
- commit: $GIT_COMMIT

## 安装状态明细

- clone_status: $CLONE_STATUS
- uv_status: $UV_STATUS
- python_3_11_status: $PYTHON311_STATUS
- venv_status: $VENV_STATUS
- dependency_install_status: $DEPS_STATUS
- node_npm_status: $NODE_NPM_STATUS
- templates_status: $TEMPLATES_STATUS

## 配置模板路径

- $CONFIG_DIR/config.yaml.example
- $CONFIG_DIR/.env.example

## 日志路径

- $LOG
- $HERMES_LOG_DIR

## 当前内存状态

\`\`\`text
$MEMORY_NOW
\`\`\`

## 当前磁盘状态

\`\`\`text
$DISK_NOW
\`\`\`

## 当前开放端口

\`\`\`text
$OPEN_PORTS
\`\`\`

## systemctl failed 状态

\`\`\`text
$FAILED_UNITS
\`\`\`

## 当前是否可以进入第 4 步：配置大模型 API

$READY_STEP_4

## 当前是否可以进入第 5 步：配置 QQ 通讯

$READY_STEP_5
EOF
chmod 644 "$REPORT"
log "REPORT_OK $REPORT"
log "INSTALL_SUCCESS=$INSTALL_SUCCESS"
log "READY_STEP_4=$READY_STEP_4"
log "READY_STEP_5=$READY_STEP_5"
log "===== cloud-hub-01 hermes install 001 end ====="
