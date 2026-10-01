#!/bin/sh
set -eu

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/CODEX-V10-ED2-FULL-AUTONOMY-20260825"

if [ "$(id -u)" -ne 0 ]; then
  echo "root_required" >&2
  exit 1
fi

rm -f \
  "$ROOT/10_scripts/v10_ed2_authority_boundary.py" \
  "$ROOT/10_scripts/v10_ed2_capability_issuer.py" \
  "$ROOT/04_reports/v10_ed2_builder_test_latest.json"
rm -rf \
  "$ROOT/09_configs/v10_ed2" \
  "$ROOT/15_v10_shadow_authority" \
  "$ROOT/16_v10_shadow_builder"
rm -f /etc/sudoers.d/qf-ed2-builder

for user in qf-ed2-builder qf-ed2-authority qf-ed2-capability-issuer; do
  if id "$user" >/dev/null 2>&1; then
    userdel "$user"
  fi
done

visudo -cf /etc/sudoers >/dev/null
printf '%s\n' '{"status":"V10_ED2_ROLLED_BACK","v9_untouched":true}'
