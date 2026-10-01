#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/CODEX-OPEN-RESEARCH-FRONTIER-20260728T152706Z"
STAGING="$BACKUP/staging"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"
LOCK=/run/lock/quant-fabric-research-observer.lock

expected_proposer=6e48a861f2b86bec26cab6214f499c26e6dc0c8e70b2366a3fb440421c155cda
expected_observer=a9253bfc2d06d4fbf9a4c5282a0061fdf05dc8507accef47785fb676662566d1

test "$(sha256sum "$ROOT/10_scripts/strategy_family_proposer.py" | awk '{print $1}')" = "$expected_proposer" || {
  echo "ABORT_DELTA_PREIMAGE_DRIFT:strategy_family_proposer.py" >&2
  exit 30
}
test "$(sha256sum "$ROOT/10_scripts/hub_cognitive_observer.py" | awk '{print $1}')" = "$expected_observer" || {
  echo "ABORT_DELTA_PREIMAGE_DRIFT:hub_cognitive_observer.py" >&2
  exit 31
}

"$PY" -m py_compile \
  "$STAGING/strategy_family_proposer.py" \
  "$STAGING/hub_cognitive_observer.py"

exec 9>"$LOCK"
flock -x 9
for name in strategy_family_proposer.py hub_cognitive_observer.py; do
  install -m 0755 "$STAGING/$name" "$ROOT/10_scripts/.$name.$$.tmp"
  mv -f "$ROOT/10_scripts/.$name.$$.tmp" "$ROOT/10_scripts/$name"
done

"$PY" -m py_compile \
  "$ROOT/10_scripts/strategy_family_proposer.py" \
  "$ROOT/10_scripts/hub_cognitive_observer.py"
sha256sum \
  "$ROOT/10_scripts/strategy_family_proposer.py" \
  "$ROOT/10_scripts/hub_cognitive_observer.py" \
  >"$BACKUP/SHA256SUMS.delta_after"
echo "DELTA_DEPLOYMENT=APPLIED"
