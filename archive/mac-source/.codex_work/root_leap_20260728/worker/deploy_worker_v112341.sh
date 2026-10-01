#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
DELIVERY=CODEX-OPEN-RESEARCH-FRONTIER-20260728T152706Z
BACKUP="$ROOT/08_backups/$DELIVERY"
STAGING="$BACKUP/staging/worker_v112341"
PREIMAGE="$BACKUP/preimage/worker_package"
LOCK=/run/lock/quant-fabric-worker-package.lock
SOURCE="$ROOT/11_packages/local-worker-client_windows_v1/local_worker_client.py"
ZIP="$ROOT/11_packages/local-worker-client_windows_v1.zip"
MANIFEST="$ROOT/11_packages/local-worker-client_windows_v1_manifest.json"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"

OLD_SOURCE_SHA=de14ed0a115266af188065afded49229627c77a4957c012d8097155fbe5feb4c
OLD_ZIP_SHA=dbb5204aefbd6b067c5c727704b6090feb946f9ea7950a08989192e9dc8bb181
OLD_MANIFEST_SHA=1a5620f00d199b17e03e5ec365a34a992c1307bdf313df61e9367b5c59cc69fa
NEW_SOURCE_SHA=1c12ba8009a6081b9221f865c0b39563e2ce4e6bd73f3ce8a3b4889a3dd5a341
NEW_ZIP_SHA=fa7c9ed2a62054c1f5037a0cbe455c1f4974372f4bebedf23d7e6602859fef9a
NEW_MANIFEST_SHA=02188bf11b41a50c33c3321a811fb05071f78f805c01534b8713fc5d229e757f

sha() { sha256sum "$1" | awk '{print $1}'; }
expect_sha() {
  local path=$1 expected=$2
  [[ "$(sha "$path")" == "$expected" ]] || {
    echo "SHA_MISMATCH path=$path expected=$expected actual=$(sha "$path")" >&2
    exit 23
  }
}

exec 9>"$LOCK"
flock -x 9

for service in cloud-hub-api.service quant-fabric-self-operating-daemon.service hermes-gateway-cloud-hub.service crond.service; do
  [[ "$(systemctl is-active "$service")" == "active" ]] || {
    echo "SERVICE_NOT_ACTIVE service=$service" >&2
    exit 20
  }
done

ACTIVE_COUNTS=$("$PY" - <<'PY'
import json
from pathlib import Path

latest = {}
for line in Path("/opt/quant-fabric/14_ledgers/tasks.jsonl").open("r", encoding="utf-8", errors="replace"):
    try:
        row = json.loads(line)
    except Exception:
        continue
    task_id = str(row.get("task_id") or "")
    if task_id:
        latest[task_id] = str(row.get("status") or "").lower()
print(" ".join(f"{name}={sum(value == name for value in latest.values())}" for name in ("pending", "claimed", "running")))
PY
)
[[ "$ACTIVE_COUNTS" == "pending=0 claimed=0 running=0" ]] || {
  echo "ACTIVE_TASKS_BLOCK_DEPLOY $ACTIVE_COUNTS" >&2
  exit 21
}
echo "PRECHECK services=active $ACTIVE_COUNTS"

expect_sha "$SOURCE" "$OLD_SOURCE_SHA"
expect_sha "$ZIP" "$OLD_ZIP_SHA"
expect_sha "$MANIFEST" "$OLD_MANIFEST_SHA"
expect_sha "$STAGING/local_worker_client.py" "$NEW_SOURCE_SHA"
expect_sha "$STAGING/local-worker-client_windows_v1.zip" "$NEW_ZIP_SHA"
expect_sha "$STAGING/local-worker-client_windows_v1_manifest.json" "$NEW_MANIFEST_SHA"

mkdir -p "$PREIMAGE"
install -m 0644 "$SOURCE" "$PREIMAGE/local_worker_client.py"
install -m 0644 "$ZIP" "$PREIMAGE/local-worker-client_windows_v1.zip"
install -m 0644 "$MANIFEST" "$PREIMAGE/local-worker-client_windows_v1_manifest.json"

install -m 0644 "$STAGING/local_worker_client.py" "${SOURCE}.new.$$"
install -m 0644 "$STAGING/local-worker-client_windows_v1.zip" "${ZIP}.new.$$"
install -m 0644 "$STAGING/local-worker-client_windows_v1_manifest.json" "${MANIFEST}.new.$$"
mv -f "${SOURCE}.new.$$" "$SOURCE"
mv -f "${ZIP}.new.$$" "$ZIP"
mv -f "${MANIFEST}.new.$$" "$MANIFEST"

expect_sha "$SOURCE" "$NEW_SOURCE_SHA"
expect_sha "$ZIP" "$NEW_ZIP_SHA"
expect_sha "$MANIFEST" "$NEW_MANIFEST_SHA"
echo "DEPLOYED worker=V1.1.23.41 source_sha=$NEW_SOURCE_SHA package_sha=$NEW_ZIP_SHA"
