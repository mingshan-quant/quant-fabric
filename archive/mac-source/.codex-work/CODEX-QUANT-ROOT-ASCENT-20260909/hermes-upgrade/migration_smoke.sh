#!/usr/bin/env bash
# Synthetic 26 -> 30 migration and rollback. Never points at the production DB.
set -euo pipefail
umask 077
STAGE=/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/hermes-upgrade
OLD=/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.0-20260902T003000+0800/venv/bin/python
NEW="$STAGE/candidate/venv/bin/python"
if test "${1:-}" != --inside; then
    test "$(hostname)" = cloud-hub-01
    test "$(curl -fsS --noproxy '*' --max-time 3 http://100.100.100.200/latest/meta-data/instance-id)" = i-j6c5p1lit9c8w4oq4wlr
    test "$(realpath "$STAGE")" = "$STAGE"
    exec unshare --net --fork env -i PATH=/usr/bin:/bin \
      HOME="$STAGE/smoke-home" TMPDIR="$STAGE/tmp" \
      PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 \
      HERMES_DISABLE_LAZY_INSTALLS=1 AWS_EC2_METADATA_DISABLED=true TIRITH_ENABLED=false \
      nice -n 15 timeout -k 5 90 bash "$STAGE/migration_smoke.sh" --inside
fi
cd "$STAGE"
F=$(mktemp -d "$STAGE/migration-XXXXXX")
export HOME="$F/home" HERMES_HOME="$F/hermes"
mkdir -p "$HOME" "$HERMES_HOME"
"$OLD" -B "$STAGE/db_fixture.py" create
"$NEW" -B "$STAGE/state_preimage.py" snapshot --home "$HERMES_HOME" \
  --preimage "$F/preimage" --confirm-all-writers-quiesced
"$NEW" -B "$STAGE/db_fixture.py" migrate
"$NEW" -B "$STAGE/state_preimage.py" restore --home "$HERMES_HOME" \
  --preimage "$F/preimage" --quarantine "$F/quarantine" \
  --confirm-all-writers-quiesced --confirm-no-post-switch-business-writes
"$OLD" -B "$STAGE/db_fixture.py" restored
printf 'SYNTHETIC_MIGRATION_AND_ROLLBACK_PASS; NOT_LIVE_DB_ACCEPTANCE\n'
