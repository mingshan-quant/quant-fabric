#!/usr/bin/env bash
set -Eeuo pipefail

ROOT=/opt/quant-fabric
SERVICES="$ROOT/06_services/hermes"
LIVE="$SERVICES/hermes-agent"
BACKUP="$ROOT/08_backups/hermes_agent_v0182_upgrade_20260713T055613Z"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
ROLLBACK_RELEASE="$SERVICES/hermes-agent-v0.18.0-rollback-$STAMP"
OLD_TAG=v2026.7.1
OLD_COMMIT=7c1a029553d87c43ecff8a3821336bc95872213b
CURRENT_TARGET="$(readlink -f "$LIVE")"
SWITCHED=0

restore_current() {
  rc=$?
  set +e
  if (( SWITCHED == 1 )); then
    systemctl stop hermes-dashboard-cloud-hub.service hermes-gateway-cloud-hub.service
    rm -f "$LIVE"
    ln -s "$CURRENT_TARGET" "$LIVE"
  fi
  systemctl daemon-reload
  systemctl start hermes-gateway-cloud-hub.service
  systemctl start hermes-dashboard-cloud-hub.service
  exit "$rc"
}
trap restore_current ERR

test -x "$CURRENT_TARGET/venv/bin/python"
test -f "$BACKUP/local_qq_reconnect.patch"
git clone --depth 1 --branch "$OLD_TAG" https://github.com/NousResearch/hermes-agent.git "$ROLLBACK_RELEASE"
test "$(git -C "$ROLLBACK_RELEASE" rev-parse HEAD)" = "$OLD_COMMIT"
git -C "$ROLLBACK_RELEASE" apply "$BACKUP/local_qq_reconnect.patch"
"$CURRENT_TARGET/venv/bin/python" -m venv "$ROLLBACK_RELEASE/venv"
"$ROLLBACK_RELEASE/venv/bin/python" -m pip install --upgrade pip setuptools wheel
"$ROLLBACK_RELEASE/venv/bin/python" -m pip install --upgrade -e "$ROLLBACK_RELEASE[all]" \
  aiohttp==3.14.1 edge-tts==7.2.7 boto3==1.42.89 defusedxml==0.7.1
(
  cd "$ROLLBACK_RELEASE"
  npm install --workspace web
  npm run build -w web
)
test -s "$ROLLBACK_RELEASE/hermes_cli/web_dist/index.html"
"$ROLLBACK_RELEASE/venv/bin/python" -m compileall -q \
  "$ROLLBACK_RELEASE/hermes_cli" "$ROLLBACK_RELEASE/gateway"
"$ROLLBACK_RELEASE/venv/bin/python" - <<'PY'
import inspect
from gateway.platforms.qqbot.adapter import AIOHTTP_AVAILABLE, QQAdapter
assert AIOHTTP_AVAILABLE is True
assert "is_reconnect" in inspect.signature(QQAdapter.connect).parameters
PY

systemctl stop hermes-dashboard-cloud-hub.service hermes-gateway-cloud-hub.service
rm -f "$LIVE"
ln -s "$ROLLBACK_RELEASE" "$LIVE"
SWITCHED=1
systemctl daemon-reload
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
test "$(git -C "$LIVE" rev-parse HEAD)" = "$OLD_COMMIT"
"$LIVE/venv/bin/hermes" version | grep -q 'Hermes Agent v0.18.0'
curl -fsS --max-time 10 http://127.0.0.1:9119/ >/dev/null
"$LIVE/venv/bin/python" - <<'PY'
import json
from pathlib import Path
state = json.loads(Path("/opt/quant-fabric/09_configs/hermes/gateway_state.json").read_text(encoding="utf-8"))
assert state.get("gateway_state") == "running", state
qq = (state.get("platforms") or {}).get("qqbot") or {}
assert qq.get("state") == "connected", qq
PY

trap - ERR
printf 'ROLLBACK_OK release=%s previous_v0182=%s\n' "$ROLLBACK_RELEASE" "$CURRENT_TARGET"
