#!/usr/bin/env bash
set -uo pipefail
ROOT="/opt/quant-fabric"
LOG="$ROOT/05_logs/cloud-hub-01_base_env_001.log"
REPORT="$ROOT/04_reports/cloud-hub-01_base_env_001.md"
mkdir -p "$ROOT/05_logs" "$ROOT/04_reports"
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

capture_cmd() {
  local label="$1"
  shift
  log "CAPTURE: $label -> $*"
  "$@"
  local rc=$?
  log "CAPTURE_RC($label): $rc"
  return "$rc"
}

log "===== cloud-hub-01 base env 001 begin ====="
log "No Hermes, QQ communication, model API, Freqtrade, or trading services will be installed."

if command -v dnf >/dev/null 2>&1; then
  PM="dnf"
elif command -v yum >/dev/null 2>&1; then
  PM="yum"
else
  PM=""
fi
log "PACKAGE_MANAGER=${PM:-missing}"

CACHE_STATUS="not_run"
if [ -n "$PM" ]; then
  if [ "$PM" = "dnf" ]; then
    run_cmd dnf -y makecache --refresh
    rc=$?
  else
    run_cmd yum -y makecache
    rc=$?
  fi
  if [ "$rc" -eq 0 ]; then CACHE_STATUS="success"; else CACHE_STATUS="failed_rc_$rc"; fi
else
  CACHE_STATUS="failed_no_package_manager"
fi
log "CACHE_STATUS=$CACHE_STATUS"

REQUESTED_PACKAGES=(
  git
  curl
  wget
  python3
  python3-pip
  nodejs
  npm
  docker
  tmux
  unzip
  tar
  sqlite
  sqlite-devel
  gcc
  gcc-c++
  make
  openssl-devel
  libffi-devel
  zlib-devel
  bzip2-devel
  readline-devel
  systemd-devel
)

INSTALL_OK=()
INSTALL_FAILED=()
if [ -n "$PM" ]; then
  for pkg in "${REQUESTED_PACKAGES[@]}"; do
    log "INSTALL_PACKAGE_BEGIN $pkg"
    if run_cmd "$PM" -y install "$pkg"; then
      INSTALL_OK+=("$pkg")
      log "INSTALL_PACKAGE_OK $pkg"
    else
      rc=$?
      INSTALL_FAILED+=("$pkg(rc=$rc)")
      log "INSTALL_PACKAGE_FAILED $pkg rc=$rc"
    fi
  done
else
  for pkg in "${REQUESTED_PACKAGES[@]}"; do
    INSTALL_FAILED+=("$pkg(no_package_manager)")
  done
fi

DOCKER_ACTIVE="no"
DOCKER_ENABLE_STATUS="not_run"
DOCKER_START_STATUS="not_run"
if command -v docker >/dev/null 2>&1; then
  if run_cmd systemctl enable docker; then DOCKER_ENABLE_STATUS="success"; else DOCKER_ENABLE_STATUS="failed"; fi
  if run_cmd systemctl start docker; then DOCKER_START_STATUS="success"; else DOCKER_START_STATUS="failed"; fi
  if systemctl is-active --quiet docker; then DOCKER_ACTIVE="yes"; else DOCKER_ACTIVE="no"; fi
  capture_cmd "docker_version" docker --version || true
  capture_cmd "docker_status" systemctl status docker --no-pager || true
else
  DOCKER_ENABLE_STATUS="skipped_docker_command_missing"
  DOCKER_START_STATUS="skipped_docker_command_missing"
  log "Docker command missing; skipped systemctl enable/start docker."
fi
log "DOCKER_ACTIVE=$DOCKER_ACTIVE"

SWAP_STATUS="unknown"
SWAP_NOTE=""
if swapon --show --noheadings | grep -q .; then
  SWAP_STATUS="already_enabled"
  SWAP_NOTE="Existing active swap detected; no new swapfile created."
  log "$SWAP_NOTE"
else
  if [ -e /swapfile ]; then
    if file /swapfile 2>/dev/null | grep -qi 'swap'; then
      chmod 600 /swapfile || true
      if ! grep -Eq '^[[:space:]]*/swapfile[[:space:]]+' /etc/fstab; then
        printf '/swapfile none swap sw 0 0\n' >> /etc/fstab
        log "Added /swapfile to /etc/fstab"
      else
        log "/swapfile already present in /etc/fstab"
      fi
      if run_cmd swapon /swapfile; then
        SWAP_STATUS="enabled_existing_swapfile"
      else
        SWAP_STATUS="failed_enable_existing_swapfile"
      fi
    else
      SWAP_STATUS="failed_existing_non_swap_swapfile"
      SWAP_NOTE="/swapfile exists but is not recognized as a swap file; not overwritten."
      log "$SWAP_NOTE"
    fi
  else
    if run_cmd fallocate -l 2G /swapfile; then
      :
    else
      log "fallocate failed; trying dd once."
      run_cmd dd if=/dev/zero of=/swapfile bs=1M count=2048 status=none || true
    fi
    if [ -f /swapfile ]; then
      chmod 600 /swapfile
      if run_cmd mkswap /swapfile; then
        if ! grep -Eq '^[[:space:]]*/swapfile[[:space:]]+' /etc/fstab; then
          printf '/swapfile none swap sw 0 0\n' >> /etc/fstab
          log "Added /swapfile to /etc/fstab"
        else
          log "/swapfile already present in /etc/fstab"
        fi
        if run_cmd swapon /swapfile; then
          SWAP_STATUS="created_and_enabled"
        else
          SWAP_STATUS="failed_swapon_new_swapfile"
        fi
      else
        SWAP_STATUS="failed_mkswap"
      fi
    else
      SWAP_STATUS="failed_create_swapfile"
    fi
  fi
fi
capture_cmd "free_after_swap" free -h || true
if swapon --show --noheadings | grep -q .; then
  SWAP_ENABLED="yes"
else
  SWAP_ENABLED="no"
fi
log "SWAP_ENABLED=$SWAP_ENABLED SWAP_STATUS=$SWAP_STATUS"

log "VERSION_CHECKS_BEGIN"
capture_cmd "git_version" git --version || true
capture_cmd "python3_version" python3 --version || true
capture_cmd "pip3_version" pip3 --version || true
capture_cmd "node_version" node --version || true
capture_cmd "npm_version" npm --version || true
capture_cmd "docker_version_2" docker --version || true
capture_cmd "tmux_version" tmux -V || true
capture_cmd "sqlite3_version" sqlite3 --version || true
log "CAPTURE: unzip_head -> unzip -v | head -2"
(unzip -v | head -2) || true
log "VERSION_CHECKS_END"

COMMAND_CHECKS=(git curl wget python3 pip3 node npm docker tmux unzip tar sqlite3 gcc g++ make systemctl)
AVAILABLE_COMMANDS=()
MISSING_COMMANDS=()
for cmd in "${COMMAND_CHECKS[@]}"; do
  if command -v "$cmd" >/dev/null 2>&1; then
    AVAILABLE_COMMANDS+=("$cmd")
  else
    MISSING_COMMANDS+=("$cmd")
  fi
done

PACKAGE_PRESENT=()
PACKAGE_MISSING=()
if command -v rpm >/dev/null 2>&1; then
  for pkg in "${REQUESTED_PACKAGES[@]}"; do
    if rpm -q "$pkg" >/dev/null 2>&1; then
      PACKAGE_PRESENT+=("$pkg")
    else
      PACKAGE_MISSING+=("$pkg")
    fi
  done
fi

HOSTNAME_NOW="$(hostname)"
USER_NOW="$(whoami)"
OS_VERSION="unknown"
if [ -r /etc/os-release ]; then
  OS_VERSION="$(. /etc/os-release && printf '%s' "${PRETTY_NAME:-unknown}")"
fi
MEMORY_NOW="$(free -h 2>/dev/null || true)"
DISK_NOW="$(df -h 2>/dev/null || true)"
if command -v ss >/dev/null 2>&1; then
  OPEN_PORTS="$(ss -tulpen 2>/dev/null || ss -tulpen 2>&1 || true)"
else
  OPEN_PORTS="ss command missing; unable to list open ports without installing tools"
fi
FAILED_UNITS="$(systemctl --failed --no-pager 2>&1 || true)"
DOCKER_STATUS_TEXT="$(systemctl is-active docker 2>/dev/null || true)"
SWAP_SHOW="$(swapon --show 2>/dev/null || true)"

CORE_MISSING=()
for cmd in git pip3 node npm docker tmux unzip; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    CORE_MISSING+=("$cmd")
  fi
done
if [ "${#CORE_MISSING[@]}" -eq 0 ] && [ "$DOCKER_ACTIVE" = "yes" ] && [ "$SWAP_ENABLED" = "yes" ]; then
  READY_STEP_3="Yes - base engineering environment is ready for Step 3."
else
  READY_STEP_3="No - unresolved: core_missing=${CORE_MISSING[*]:-none}; docker_active=$DOCKER_ACTIVE; swap_enabled=$SWAP_ENABLED."
fi

cat > "$REPORT" <<EOF
# cloud-hub-01 Base Engineering Environment Report 001

Generated at: $(date -Is)

## Host

- Hostname: $HOSTNAME_NOW
- User: $USER_NOW
- OS: $OS_VERSION
- Public IP: 47.239.19.85
- Package manager: ${PM:-missing}
- Cache update: $CACHE_STATUS

## 安装成功的工具

${AVAILABLE_COMMANDS[*]:-none}

## 仍然缺失的工具

${MISSING_COMMANDS[*]:-none}

## 请求安装的软件包

${REQUESTED_PACKAGES[*]}

## 软件包安装成功记录

${INSTALL_OK[*]:-none}

## 软件包安装失败记录

${INSTALL_FAILED[*]:-none}

## RPM 已存在软件包

${PACKAGE_PRESENT[*]:-none}

## RPM 仍缺失软件包

${PACKAGE_MISSING[*]:-none}

## Docker 是否运行

- systemctl is-active docker: ${DOCKER_STATUS_TEXT:-unknown}
- docker_enable_status: $DOCKER_ENABLE_STATUS
- docker_start_status: $DOCKER_START_STATUS

## Swap 是否已开启

- swap_enabled: $SWAP_ENABLED
- swap_status: $SWAP_STATUS
- note: ${SWAP_NOTE:-none}

\`\`\`text
$SWAP_SHOW
\`\`\`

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

## 是否可以进入第 3 步：安装爱马仕云端中枢

$READY_STEP_3
EOF
chmod 644 "$REPORT"
log "REPORT_OK $REPORT"
log "READY_STEP_3=$READY_STEP_3"
log "===== cloud-hub-01 base env 001 end ====="
