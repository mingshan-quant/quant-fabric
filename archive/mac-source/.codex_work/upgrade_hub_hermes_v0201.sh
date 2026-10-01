#!/usr/bin/env bash
set -Eeuo pipefail

STAMP="${1:?stamp required}"
ROOT=/opt/quant-fabric
BASE="$ROOT/06_services/hermes"
LINK="$BASE/hermes-agent"
TAG=v2026.8.13
EXPECTED_COMMIT=f80f453ae0679347e38abc917c7f94f717bf96c5
TARGET="$BASE/hermes-agent-v0.20.1-$STAMP"
BACKUP="$ROOT/08_backups/CODEX-HUB-HERMES-UPGRADE-$STAMP"
LOG="$ROOT/05_logs/hermes/hermes_upgrade_$STAMP.log"

mkdir -p "$BACKUP/preimage" "$BACKUP/postimage"
exec > >(tee -a "$LOG") 2>&1

echo "START $(date -Is)"
echo "target=$TARGET tag=$TAG expected_commit=$EXPECTED_COMMIT"

if [[ ! -L "$LINK" ]]; then
  echo "FAIL hermes-agent link is not a symlink"
  exit 20
fi
OLD_TARGET=$(readlink -f "$LINK")
OLD_HEAD=$(git -C "$OLD_TARGET" rev-parse HEAD)
OLD_DESC=$(git -C "$OLD_TARGET" describe --tags --always)
OLD_STATUS=$(git -C "$OLD_TARGET" status --porcelain)
if [[ -n "$OLD_STATUS" ]]; then
  echo "FAIL old checkout dirty"
  printf '%s\n' "$OLD_STATUS"
  exit 21
fi

{
  echo "captured_at=$(date -Is)"
  echo "link=$LINK"
  echo "old_target=$OLD_TARGET"
  echo "old_head=$OLD_HEAD"
  echo "old_desc=$OLD_DESC"
  echo "old_status=clean"
  systemctl show -p MainPID,ExecMainStartTimestamp,ActiveState,SubState hermes-gateway-cloud-hub.service hermes-dashboard-cloud-hub.service
  sha256sum /etc/systemd/system/hermes-gateway-cloud-hub.service /etc/systemd/system/hermes-dashboard-cloud-hub.service /opt/quant-fabric/10_scripts/hermes_gateway_cloud_hub_run.sh
  git -C "$OLD_TARGET" remote -v
} > "$BACKUP/preimage/runtime_identity.txt"

if [[ -e "$TARGET" ]]; then
  echo "FAIL target already exists"
  exit 22
fi

FAILED_CLONE="$BASE/hermes-agent-v0.20.1-20260816T061200Z"
if [[ -d "$FAILED_CLONE" ]]; then
  mv "$FAILED_CLONE" "$BACKUP/failed_clone_quarantine"
fi
git -C "$OLD_TARGET" worktree add --detach "$TARGET" "$TAG"
ACTUAL_COMMIT=$(git -C "$TARGET" rev-parse HEAD)
if [[ "$ACTUAL_COMMIT" != "$EXPECTED_COMMIT" ]]; then
  echo "FAIL official commit mismatch actual=$ACTUAL_COMMIT expected=$EXPECTED_COMMIT"
  exit 23
fi

"$OLD_TARGET/venv/bin/python" -m venv "$TARGET/venv"
pushd "$TARGET" >/dev/null
"$TARGET/venv/bin/python" -m pip install --upgrade pip
"$TARGET/venv/bin/python" -m pip install -e '.[all]'

"$TARGET/venv/bin/hermes" version
for source_dir in hermes_cli gateway agent; do
  if [[ -d "$TARGET/$source_dir" ]]; then
    "$TARGET/venv/bin/python" -m compileall -q "$TARGET/$source_dir"
  fi
done
popd >/dev/null

ln -s "$TARGET" "$BASE/.hermes-agent.next-$STAMP"
systemctl stop hermes-dashboard-cloud-hub.service hermes-gateway-cloud-hub.service
mv -Tf "$BASE/.hermes-agent.next-$STAMP" "$LINK"
systemctl daemon-reload
systemctl start hermes-gateway-cloud-hub.service hermes-dashboard-cloud-hub.service
systemctl is-active --quiet hermes-gateway-cloud-hub.service
systemctl is-active --quiet hermes-dashboard-cloud-hub.service

sleep 5
curl -ksS --fail --max-time 10 https://127.0.0.1:18443/health > "$BACKUP/postimage/api_health.json"
"$OLD_TARGET/venv/bin/python" "$ROOT/10_scripts/qq_soul_healthcheck.py" > "$BACKUP/postimage/qq_health.json"
systemctl show -p MainPID,ExecMainStartTimestamp,ActiveState,SubState hermes-gateway-cloud-hub.service hermes-dashboard-cloud-hub.service > "$BACKUP/postimage/service_state.txt"
readlink -f "$LINK" > "$BACKUP/postimage/active_target.txt"
git -C "$TARGET" rev-parse HEAD > "$BACKUP/postimage/commit.txt"
sha256sum "$BACKUP/preimage/runtime_identity.txt" "$BACKUP/postimage/api_health.json" "$BACKUP/postimage/qq_health.json" "$BACKUP/postimage/service_state.txt" "$BACKUP/postimage/active_target.txt" "$BACKUP/postimage/commit.txt" > "$BACKUP/SHA256SUMS"
echo "SUCCESS $(date -Is)"
