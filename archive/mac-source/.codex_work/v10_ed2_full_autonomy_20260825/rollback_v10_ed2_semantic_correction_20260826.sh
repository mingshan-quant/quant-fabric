#!/bin/sh
set -eu

ROOT=/opt/quant-fabric
CORRECTION="$ROOT/08_backups/CODEX-V10-ED2-NARROW-CORRECTION-20260826"

if [ "$(id -u)" -ne 0 ]; then
  echo "root_required" >&2
  exit 1
fi

# Emergency rollback removes only the ED_2 active surface. It preserves both
# the original ED_2 delivery and this correction package as audit history and
# never restores the rejected false-independence surface.
rm -f \
  "$ROOT/10_scripts/v10_ed2_authority_boundary.py" \
  "$ROOT/10_scripts/v10_ed2_capability_issuer.py" \
  "$ROOT/10_scripts/v10_ed2_acceptor_sign.py" \
  "$ROOT/04_reports/v10_ed2_builder_retest_20260826.json"
rm -rf \
  "$ROOT/09_configs/v10_ed2" \
  "$ROOT/15_v10_shadow_authority" \
  "$ROOT/16_v10_shadow_builder"
rm -f /etc/sudoers.d/qf-ed2-builder

for user in qf-ed2-builder qf-ed2-authority qf-ed2-capability-issuer qf-ed2-acceptor; do
  if id "$user" >/dev/null 2>&1; then
    userdel "$user"
  fi
done

visudo -cf /etc/sudoers >/dev/null
printf '%s\n' '{"status":"V10_ED2_SEMANTIC_CORRECTION_ROLLED_BACK","v9_untouched":true,"historical_correction_preserved":true}'
