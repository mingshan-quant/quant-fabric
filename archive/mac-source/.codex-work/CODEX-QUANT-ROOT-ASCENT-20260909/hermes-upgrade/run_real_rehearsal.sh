#!/usr/bin/env bash
set -euo pipefail
umask 077
S=/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/hermes-upgrade
P=/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.0-20260902T003000+0800/venv/bin/python
test "$(hostname)" = cloud-hub-01
test "$(curl -fsS --noproxy '*' --max-time 3 http://100.100.100.200/latest/meta-data/region-id)" = cn-hongkong
test "$(curl -fsS --noproxy '*' --max-time 3 http://100.100.100.200/latest/meta-data/instance-id)" = i-j6c5p1lit9c8w4oq4wlr
test "$(<"$S/final-build.exit")" = 0
test ! -e "$S/realstate"
test ! -e "$S/real-state.started"
date -u +%FT%TZ > "$S/real-state.started"
trap 'code=$?; printf "%s\n" "$code" > "$S/real-state.exit"' EXIT
env -i HOME="$S/build-home" TMPDIR="$S/tmp" PATH=/usr/bin:/bin \
  PYTHONDONTWRITEBYTECODE=1 nice -n 15 ionice -c 3 \
  "$P" -I -B "$S/resource_guard.py" --receipt "$S/real-state-resources.json" \
  --copies "$S/realstate" --seconds 900 -- \
  unshare --mount --net --fork --propagation private \
  "$P" -I -B "$S/real_state_rehearsal.py"
