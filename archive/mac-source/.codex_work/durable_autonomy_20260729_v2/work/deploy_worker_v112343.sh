#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
TRANSFER=/tmp/codex-durable-autonomy-test
SOURCE_DIR="$ROOT/11_packages/local-worker-client_windows_v1"
ZIP="$ROOT/11_packages/local-worker-client_windows_v1.zip"
MANIFEST="$ROOT/11_packages/local-worker-client_windows_v1_manifest.json"
STAGE="$ROOT/11_packages/.local-worker-client_windows_v112343.stage.$$"

OLD_SOURCE=354560814c280a6934d30ae4e1136e3b69c6363f509b3a60a66f3e2f04e8f224
OLD_ZIP=3cc47819d23d32957848bd44dc4521fc9498c3bb53d73c518e4cae69b085fa9f
OLD_MANIFEST=20df3a60080e1909ddb2147d10577a3d6fd50cdce57b69bac45f64d015cf80d1
NEW_SOURCE=fa0d52379367cce08b84101aef5fe4cc4edad8cad7f3536ac64617ce01416bf1
NEW_ZIP=3841352fd0cb9d4e057b6adcdf5066621b92195548e9c7f0cd2a2a8dfc3e80c7
NEW_MANIFEST=8eb59096514ef20e573b11178fb12324ff4b651e2f6008282ed46ffa069cf81e

test "$(sha256sum "$SOURCE_DIR/local_worker_client.py" | awk '{print $1}')" = "$OLD_SOURCE"
test "$(sha256sum "$ZIP" | awk '{print $1}')" = "$OLD_ZIP"
test "$(sha256sum "$MANIFEST" | awk '{print $1}')" = "$OLD_MANIFEST"
test "$(sha256sum "$TRANSFER/work/package_v112343/local_worker_client.py" | awk '{print $1}')" = "$NEW_SOURCE"
test "$(sha256sum "$TRANSFER/work/local-worker-client_windows_v1_v112343.zip" | awk '{print $1}')" = "$NEW_ZIP"
test "$(sha256sum "$TRANSFER/work/local-worker-client_windows_v1_manifest.v112343.json" | awk '{print $1}')" = "$NEW_MANIFEST"

python3 - "$TRANSFER/work/local-worker-client_windows_v1_manifest.v112343.json" "$TRANSFER/work/package_v112343" <<'PY'
import hashlib,json,sys
from pathlib import Path
manifest=json.loads(Path(sys.argv[1]).read_text())
base=Path(sys.argv[2])
assert manifest['worker_version']=='V1.1.23.43'
assert manifest['public_package_credentials'] is False
for row in manifest['files']:
    path=base/row['path']
    assert path.is_file(), row
    assert hashlib.sha256(path.read_bytes()).hexdigest()==row['sha256'], row
assert not (base/'worker_config.local-01.json').exists()
assert not (base/'worker_config.local-02.json').exists()
PY

rm -rf "$STAGE"
install -d -m 0755 "$STAGE"
cp -a "$TRANSFER/work/package_v112343/." "$STAGE/"
find "$STAGE" -type d -name __pycache__ -prune -exec rm -rf {} +
find "$STAGE" -type f -name '*.pyc' -delete

rm -rf "$SOURCE_DIR"
mv "$STAGE" "$SOURCE_DIR"
install -m 0644 "$TRANSFER/work/local-worker-client_windows_v1_v112343.zip" "$ZIP.new"
install -m 0644 "$TRANSFER/work/local-worker-client_windows_v1_manifest.v112343.json" "$MANIFEST.new"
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

printf 'DEPLOYED V1.1.23.43 source=%s package=%s manifest=%s\n' "$NEW_SOURCE" "$NEW_ZIP" "$NEW_MANIFEST"
