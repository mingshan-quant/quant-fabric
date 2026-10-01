#!/usr/bin/env bash
set -euo pipefail
umask 077
STAGE=/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/hermes-upgrade
FINAL=/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.1-2237be355906-20260909
OLD=/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.0-20260902T003000+0800
UV=/root/.local/bin/uv
test "$(hostname)" = cloud-hub-01
test "$(curl -fsS --noproxy '*' --max-time 3 http://100.100.100.200/latest/meta-data/region-id)" = cn-hongkong
test "$(curl -fsS --noproxy '*' --max-time 3 http://100.100.100.200/latest/meta-data/instance-id)" = i-j6c5p1lit9c8w4oq4wlr
test "$(readlink -f /opt/quant-fabric/06_services/hermes/hermes-agent)" = "$OLD"
test ! -e "$FINAL"
test ! -e "$STAGE/final-build.started"
date -u +%FT%TZ > "$STAGE/final-build.started"
trap 'code=$?; printf "%s\n" "$code" > "$STAGE/final-build.exit"' EXIT
"$OLD/venv/bin/python" -I -B "$STAGE/unpack_source.py" "$STAGE/candidate.tar.gz" "$FINAL"
bash "$STAGE/bind_revision.sh" "$FINAL" --authorize-final-path
env -i HOME="$STAGE/build-home" TMPDIR="$STAGE/tmp" PATH=/usr/bin:/bin \
  UV_CACHE_DIR="$STAGE/cache" "$UV" venv --no-python-downloads \
  --python "$OLD/venv/bin/python" "$FINAL/venv"
# Only immutable wheels in the owned cache are hardlinked. No old venv is shared.
env -i HOME="$STAGE/build-home" TMPDIR="$STAGE/tmp" PATH=/usr/bin:/bin \
  UV_CACHE_DIR="$STAGE/cache" UV_CONCURRENT_BUILDS=1 UV_CONCURRENT_INSTALLS=1 \
  UV_CONCURRENT_DOWNLOADS=1 UV_LINK_MODE=hardlink PYTHONDONTWRITEBYTECODE=1 \
  "$UV" pip install --offline --python "$FINAL/venv/bin/python" --strict \
  --only-binary :all: --no-binary hermes-agent -e "$FINAL" -r "$STAGE/minimum-requirements.txt"
env -i HOME="$STAGE/build-home" PATH=/usr/bin:/bin UV_CACHE_DIR="$STAGE/cache" \
  "$UV" pip check --python "$FINAL/venv/bin/python"
mkdir -p "$STAGE/final-smoke/home" "$STAGE/final-smoke/hermes"
unshare --net --fork env -i HOME="$STAGE/final-smoke/home" \
  HERMES_HOME="$STAGE/final-smoke/hermes" HERMES_CANDIDATE="$FINAL" \
  HERMES_SMOKE_REPORT="$STAGE/final-runtime-smoke.json" \
  TMPDIR="$STAGE/tmp" PATH="$FINAL/venv/bin:/usr/bin:/bin" \
  PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 HERMES_DISABLE_LAZY_INSTALLS=1 \
  AWS_EC2_METADATA_DISABLED=true TIRITH_ENABLED=false \
  timeout -k 5 90 "$FINAL/venv/bin/python" -B "$STAGE/runtime_smoke.py"
test "$(readlink -f /opt/quant-fabric/06_services/hermes/hermes-agent)" = "$OLD"
test -z "$(GIT_OPTIONAL_LOCKS=0 git -C "$FINAL" status --porcelain=v1)"
printf 'FINAL_DIRECTORY_BUILD_AND_NO_NETWORK_CONTRACTS_PASS\n'
