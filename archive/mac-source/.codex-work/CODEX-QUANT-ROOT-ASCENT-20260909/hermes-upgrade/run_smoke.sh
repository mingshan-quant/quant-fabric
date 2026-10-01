#!/usr/bin/env bash
set -euo pipefail
umask 077
STAGE=/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/hermes-upgrade
test "$(hostname)" = cloud-hub-01
test "$(curl -fsS --noproxy '*' --max-time 3 http://100.100.100.200/latest/meta-data/instance-id)" = i-j6c5p1lit9c8w4oq4wlr
test "$(realpath "$STAGE")" = "$STAGE"
test "$(cat "$STAGE/build.exit")" = 0
cd "$STAGE"
mkdir -p smoke-home smoke-hermes tmp
unshare --net --fork env -i \
  HOME="$STAGE/smoke-home" HERMES_HOME="$STAGE/smoke-hermes" TMPDIR="$STAGE/tmp" \
  PATH="$STAGE/candidate/venv/bin:/usr/bin:/bin" \
  HERMES_DISABLE_LAZY_INSTALLS=1 AWS_EC2_METADATA_DISABLED=true TIRITH_ENABLED=false \
  PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 \
  nice -n 15 timeout -k 5 90 "$STAGE/candidate/venv/bin/python" -B "$STAGE/runtime_smoke.py"
