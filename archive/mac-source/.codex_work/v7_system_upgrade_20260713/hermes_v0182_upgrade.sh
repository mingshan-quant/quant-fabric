#!/usr/bin/env bash
set -Eeuo pipefail

ROOT=/opt/quant-fabric
SERVICES="$ROOT/06_services/hermes"
LIVE="$SERVICES/hermes-agent"
TAG=v2026.7.7.2
COMMIT=9de9c25f620ff7f1ce0fd5457d596052d5159596
OLD_TAG=v2026.7.1
OLD_COMMIT=7c1a029553d87c43ecff8a3821336bc95872213b
STAMP=20260713T055613Z
RELEASE="$SERVICES/hermes-agent-v0.18.2-$STAMP"
RETIRED="$SERVICES/.hermes-agent-v0180-retired-$STAMP"
BACKUP="$ROOT/08_backups/hermes_agent_v0182_upgrade_$STAMP"
REPORT="$ROOT/04_reports/hermes_agent_v0182_upgrade_$STAMP"
UNIT_SOURCE=/tmp/hermes-dashboard-cloud-hub.service
SWAPPED=0
QUIESCED=0

mkdir -p "$BACKUP" "$REPORT"
rm -f "$REPORT/FAILED.txt"

fail_rollback() {
  rc=$?
  set +e
  printf 'upgrade_failed rc=%s at=%s\n' "$rc" "$(date -Is)" > "$REPORT/FAILED.txt"
  if (( SWAPPED == 1 )); then
    systemctl stop hermes-dashboard-cloud-hub.service hermes-gateway-cloud-hub.service
    rm -f "$LIVE"
    mv "$RETIRED" "$LIVE"
    systemctl disable hermes-dashboard-cloud-hub.service >/dev/null 2>&1 || true
    rm -f /etc/systemd/system/hermes-dashboard-cloud-hub.service
    systemctl daemon-reload
    systemctl start hermes-gateway-cloud-hub.service
    nohup "$LIVE/venv/bin/hermes" dashboard --host 127.0.0.1 --port 9119 --no-open --skip-build \
      >>"$ROOT/05_logs/hermes/dashboard.log" 2>>"$ROOT/05_logs/hermes/dashboard.err" </dev/null &
  elif (( QUIESCED == 1 )); then
    systemctl start hermes-gateway-cloud-hub.service
    systemctl start hermes-dashboard-cloud-hub.service
  fi
  exit "$rc"
}
trap fail_rollback ERR

test -d "$LIVE/.git"
test "$(git -C "$LIVE" rev-parse HEAD)" = "$OLD_COMMIT"
test "$(git -C "$LIVE" diff --name-only | tr -d '\r')" = "gateway/platforms/qqbot/adapter.py"
test -f "$UNIT_SOURCE"

git -C "$LIVE" status --short --branch > "$BACKUP/git_status.before.txt"
git -C "$LIVE" diff --binary > "$BACKUP/local_qq_reconnect.patch"
git -C "$LIVE" rev-parse HEAD > "$BACKUP/git_head.before.txt"
git -C "$LIVE" describe --tags --always --dirty > "$BACKUP/git_describe.before.txt"
"$LIVE/venv/bin/hermes" version > "$BACKUP/hermes_version.before.txt"
"$LIVE/venv/bin/pip" freeze > "$BACKUP/pip_freeze.before.txt"
systemctl cat hermes-gateway-cloud-hub.service > "$BACKUP/hermes-gateway-cloud-hub.service.before.txt"
if test -f /etc/systemd/system/hermes-dashboard-cloud-hub.service; then
  cp -a /etc/systemd/system/hermes-dashboard-cloud-hub.service "$BACKUP/"
fi
sha256sum "$LIVE/pyproject.toml" "$LIVE/gateway/platforms/qqbot/adapter.py" \
  "$ROOT/10_scripts/hermes_gateway_cloud_hub_run.sh" > "$BACKUP/SHA256SUMS.before"

if ! test -d "$RELEASE/.git"; then
  git clone --depth 1 --branch "$TAG" https://github.com/NousResearch/hermes-agent.git "$RELEASE"
fi
test "$(git -C "$RELEASE" rev-parse HEAD)" = "$COMMIT"
if git -C "$RELEASE" apply --check "$BACKUP/local_qq_reconnect.patch" 2>/dev/null; then
  git -C "$RELEASE" apply "$BACKUP/local_qq_reconnect.patch"
fi
test "$(git -C "$RELEASE" diff --name-only | tr -d '\r')" = "gateway/platforms/qqbot/adapter.py"

if ! test -x "$RELEASE/venv/bin/python"; then
  "$LIVE/venv/bin/python" -m venv "$RELEASE/venv"
fi
"$RELEASE/venv/bin/python" -m pip install --upgrade pip setuptools wheel
"$RELEASE/venv/bin/python" -m pip install --upgrade -e "$RELEASE[all]" \
  aiohttp==3.14.1 edge-tts==7.2.7 boto3==1.42.89 defusedxml==0.7.1
"$RELEASE/venv/bin/python" -m compileall -q "$RELEASE/hermes_cli" "$RELEASE/gateway"
if ! test -s "$RELEASE/hermes_cli/web_dist/index.html"; then
  (
    cd "$RELEASE"
    npm install --workspace web
    npm run build -w web
  )
fi
test -s "$RELEASE/hermes_cli/web_dist/index.html"
"$RELEASE/venv/bin/python" - <<'PY'
import inspect
import aiohttp
import edge_tts
import googleapiclient
import mcp
from gateway.platforms.qqbot.adapter import QQAdapter
from gateway.platforms.qqbot.adapter import AIOHTTP_AVAILABLE
signature = inspect.signature(QQAdapter.connect)
assert "is_reconnect" in signature.parameters, signature
assert AIOHTTP_AVAILABLE is True
PY
"$RELEASE/venv/bin/hermes" version > "$REPORT/hermes_version.staged.txt"
grep -q 'Hermes Agent v0.18.2' "$REPORT/hermes_version.staged.txt"

old_dashboard_pids="$(pgrep -f "$LIVE/venv/bin/hermes dashboard" || true)"
systemctl stop hermes-dashboard-cloud-hub.service 2>/dev/null || true
QUIESCED=1
if test -n "$old_dashboard_pids"; then
  kill $old_dashboard_pids 2>/dev/null || true
  for _ in $(seq 1 30); do
    pgrep -f "$LIVE/venv/bin/hermes dashboard" >/dev/null || break
    sleep 1
  done
  if pgrep -f "$LIVE/venv/bin/hermes dashboard" >/dev/null; then
    pkill -KILL -f "$LIVE/venv/bin/hermes dashboard"
  fi
fi
systemctl stop hermes-gateway-cloud-hub.service

mv "$LIVE" "$RETIRED"
ln -s "$RELEASE" "$LIVE"
SWAPPED=1

install -m 0644 "$UNIT_SOURCE" /etc/systemd/system/hermes-dashboard-cloud-hub.service
systemctl daemon-reload
systemctl enable hermes-dashboard-cloud-hub.service
systemctl start hermes-gateway-cloud-hub.service
systemctl start hermes-dashboard-cloud-hub.service

for _ in $(seq 1 45); do
  if systemctl is-active --quiet hermes-gateway-cloud-hub.service \
    && systemctl is-active --quiet hermes-dashboard-cloud-hub.service \
    && ss -lnt | grep -q '127.0.0.1:9119'; then
    break
  fi
  sleep 1
done

systemctl is-active --quiet hermes-gateway-cloud-hub.service
systemctl is-active --quiet hermes-dashboard-cloud-hub.service
test "$(git -C "$LIVE" rev-parse HEAD)" = "$COMMIT"
test "$(readlink -f "$LIVE")" = "$RELEASE"
"$LIVE/venv/bin/hermes" version > "$REPORT/hermes_version.after.txt"
grep -q 'Hermes Agent v0.18.2' "$REPORT/hermes_version.after.txt"
"$LIVE/venv/bin/hermes" gateway status > "$REPORT/gateway_status.after.txt" 2>&1 || true
curl -fsS --max-time 10 http://127.0.0.1:9119/ > "$REPORT/dashboard_root.after.html"
"$LIVE/venv/bin/python" - <<'PY'
import json
from pathlib import Path
state = json.loads(Path("/opt/quant-fabric/09_configs/hermes/gateway_state.json").read_text(encoding="utf-8"))
assert state.get("gateway_state") == "running", state
qq = (state.get("platforms") or {}).get("qqbot") or {}
assert qq.get("state") == "connected", qq
PY
"$LIVE/venv/bin/pip" freeze > "$REPORT/pip_freeze.after.txt"
git -C "$LIVE" status --short --branch > "$REPORT/git_status.after.txt"
sha256sum "$LIVE/pyproject.toml" "$LIVE/gateway/platforms/qqbot/adapter.py" \
  "$ROOT/10_scripts/hermes_gateway_cloud_hub_run.sh" > "$REPORT/SHA256SUMS.after"

trap - ERR
printf 'UPGRADE_OK REPORT=%s BACKUP=%s RETIRED=%s\n' "$REPORT" "$BACKUP" "$RETIRED"
