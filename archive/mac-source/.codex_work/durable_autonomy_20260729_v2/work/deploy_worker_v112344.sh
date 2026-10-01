#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
TRANSFER=/tmp/codex-durable-autonomy-test
SOURCE_DIR="$ROOT/11_packages/local-worker-client_windows_v1"
ZIP="$ROOT/11_packages/local-worker-client_windows_v1.zip"
MANIFEST="$ROOT/11_packages/local-worker-client_windows_v1_manifest.json"

OLD_SOURCE=fa0d52379367cce08b84101aef5fe4cc4edad8cad7f3536ac64617ce01416bf1
OLD_ZIP=3841352fd0cb9d4e057b6adcdf5066621b92195548e9c7f0cd2a2a8dfc3e80c7
OLD_MANIFEST=8eb59096514ef20e573b11178fb12324ff4b651e2f6008282ed46ffa069cf81e
NEW_SOURCE=b4c8fbfb24a9c129c311fe73240864929924a33aeba3a43ecf0cbb2f9b349a97
NEW_ZIP=a494695d560e616617d5522ad1ce100cdc2d36d2e0075e18ec6060de5ee8a143
NEW_MANIFEST=ae55c772dadf8525659c351e8a3ff7e07081fd11ac1f9b2114dc0634ccb394fa

test "$(sha256sum "$SOURCE_DIR/local_worker_client.py" | awk '{print $1}')" = "$OLD_SOURCE"
test "$(sha256sum "$ZIP" | awk '{print $1}')" = "$OLD_ZIP"
test "$(sha256sum "$MANIFEST" | awk '{print $1}')" = "$OLD_MANIFEST"
test "$(sha256sum "$TRANSFER/work/package_v112344/local_worker_client.py" | awk '{print $1}')" = "$NEW_SOURCE"
test "$(sha256sum "$TRANSFER/work/local-worker-client_windows_v1_v112344.zip" | awk '{print $1}')" = "$NEW_ZIP"
test "$(sha256sum "$TRANSFER/work/local-worker-client_windows_v1_manifest.v112344.json" | awk '{print $1}')" = "$NEW_MANIFEST"

python3 - "$TRANSFER/work/local-worker-client_windows_v1_manifest.v112344.json" "$TRANSFER/work/package_v112344" <<'PY'
import hashlib, json, sys
from pathlib import Path
manifest = json.loads(Path(sys.argv[1]).read_text())
base = Path(sys.argv[2])
assert manifest['worker_version'] == 'V1.1.23.44'
assert manifest['public_package_credentials'] is False
for row in manifest['files']:
    path = base / row['path']
    assert path.is_file(), row
    assert hashlib.sha256(path.read_bytes()).hexdigest() == row['sha256'], row
assert not (base / 'worker_config.local-01.json').exists()
assert not (base / 'worker_config.local-02.json').exists()
PY

install -m 0644 "$TRANSFER/work/local-worker-client_windows_v1_v112344.zip" "$ZIP.new"
install -m 0644 "$TRANSFER/work/local-worker-client_windows_v1_manifest.v112344.json" "$MANIFEST.new"
install -d -m 0755 "$SOURCE_DIR"
cp -a "$TRANSFER/work/package_v112344/." "$SOURCE_DIR/"
find "$SOURCE_DIR" -type f -name '*.pyc' -delete
mv -f "$ZIP.new" "$ZIP"
mv -f "$MANIFEST.new" "$MANIFEST"
sync

test "$(sha256sum "$SOURCE_DIR/local_worker_client.py" | awk '{print $1}')" = "$NEW_SOURCE"
test "$(sha256sum "$ZIP" | awk '{print $1}')" = "$NEW_ZIP"
test "$(sha256sum "$MANIFEST" | awk '{print $1}')" = "$NEW_MANIFEST"
test ! -e "$SOURCE_DIR/worker_config.local-01.json"
test ! -e "$SOURCE_DIR/worker_config.local-02.json"
if unzip -p "$ZIP" | grep -q '"worker_api_token"[[:space:]]*:[[:space:]]*"qf_'; then
    echo "credential pattern found in public ZIP" >&2
    exit 40
fi

printf 'DEPLOYED V1.1.23.44 source=%s package=%s manifest=%s\n' "$NEW_SOURCE" "$NEW_ZIP" "$NEW_MANIFEST"
