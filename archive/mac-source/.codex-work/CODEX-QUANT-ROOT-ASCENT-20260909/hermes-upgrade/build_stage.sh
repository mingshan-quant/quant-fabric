#!/usr/bin/env bash
# Only a disposable staging build. No symlink, service, or production config writes.
set -euo pipefail
umask 077
STAGE=/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/hermes-upgrade
BASE=/opt/quant-fabric/06_services/hermes/hermes-agent
UV=/root/.local/bin/uv
test "$(hostname)" = cloud-hub-01
test "$(curl -fsS --noproxy '*' --max-time 3 http://100.100.100.200/latest/meta-data/region-id)" = cn-hongkong
test "$(curl -fsS --noproxy '*' --max-time 3 http://100.100.100.200/latest/meta-data/instance-id)" = i-j6c5p1lit9c8w4oq4wlr
test "$(realpath "$STAGE")" = "$STAGE"
cd "$STAGE"
exec 9>build.lock
flock -n 9
test ! -e build.started || { printf 'A build was already attempted; inspect build.log/build.exit.\n'; exit 2; }
test "$(git -C "$BASE" rev-parse HEAD)" = 29112bef099274229cadff79cdff7bf7b99c4b77
test -z "$(GIT_OPTIONAL_LOCKS=0 git -C "$BASE" status --porcelain=v1)"
test "$(awk '/MemAvailable/ {print $2}' /proc/meminfo)" -ge 1572864
test "$(df -Pk "$STAGE" | awk 'NR==2 {print $4}')" -ge 3145728
for p in /proc/[0-9]*/comm; do
    name=$(cat "$p" 2>/dev/null || true)
    case "$name" in uv|pip|pip3) printf 'Another package process is active; stop.\n'; exit 3;; esac
done
date -u +%FT%TZ >build.started
trap 'rc=$?; printf "%s\n" "$rc" > "$STAGE/build.exit"' EXIT
mkdir -p tmp build-home cache
export HOME="$STAGE/build-home" TMPDIR="$STAGE/tmp" UV_CACHE_DIR="$STAGE/cache"
export UV_CONCURRENT_DOWNLOADS=1 UV_CONCURRENT_BUILDS=1 UV_CONCURRENT_INSTALLS=1
export UV_LINK_MODE=copy PYTHONDONTWRITEBYTECODE=1
ulimit -v 1572864
env -i HOME="$HOME" TMPDIR="$TMPDIR" PATH=/usr/bin:/bin \
  UV_CACHE_DIR="$UV_CACHE_DIR" "$UV" venv --no-python-downloads \
  --python "$BASE/venv/bin/python" "$STAGE/candidate/venv"
env -i HOME="$HOME" TMPDIR="$TMPDIR" PATH=/usr/bin:/bin \
  UV_CACHE_DIR="$UV_CACHE_DIR" UV_CONCURRENT_DOWNLOADS=1 UV_CONCURRENT_BUILDS=1 \
  UV_CONCURRENT_INSTALLS=1 UV_LINK_MODE=copy PYTHONDONTWRITEBYTECODE=1 \
  nice -n 15 ionice -c 3 timeout -k 10 600 "$UV" pip install \
  --python "$STAGE/candidate/venv/bin/python" --keyring-provider disabled \
  --no-python-downloads --only-binary :all: --no-binary hermes-agent \
  --strict -e "$STAGE/candidate" -r minimum-requirements.txt
env -i HOME="$HOME" PATH=/usr/bin:/bin UV_CACHE_DIR="$UV_CACHE_DIR" \
  "$UV" pip check --python "$STAGE/candidate/venv/bin/python"
printf 'ISOLATED_BUILD_COMPLETE; NOT_RUNTIME_ACCEPTANCE\n'
