#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/CODEX-V81-BLIND-HYPOTHESIS-20260822T134500BJT/preimage_v81"
PACKAGES="$ROOT/11_packages"
SCRIPTS="$ROOT/10_scripts"

test -d "$BACKUP/local-worker-client_windows_v1"
test -f "$BACKUP/local-worker-client_windows_v1.zip"
test -f "$BACKUP/local-worker-client_windows_v1_manifest.json"
test -f "$BACKUP/observer_candidate_bridge.py"
test -f "$BACKUP/v81_information_gain_controller.py"

install -d -m 0755 "$PACKAGES/local-worker-client_windows_v1"
cp -a "$BACKUP/local-worker-client_windows_v1/." "$PACKAGES/local-worker-client_windows_v1/"
install -m 0644 "$BACKUP/local-worker-client_windows_v1.zip" "$PACKAGES/local-worker-client_windows_v1.zip"
install -m 0644 "$BACKUP/local-worker-client_windows_v1_manifest.json" "$PACKAGES/local-worker-client_windows_v1_manifest.json"
install -m 0755 "$BACKUP/observer_candidate_bridge.py" "$SCRIPTS/observer_candidate_bridge.py"
install -m 0755 "$BACKUP/v81_information_gain_controller.py" "$SCRIPTS/v81_information_gain_controller.py"

cmp "$BACKUP/local-worker-client_windows_v1.zip" "$PACKAGES/local-worker-client_windows_v1.zip"
cmp "$BACKUP/local-worker-client_windows_v1_manifest.json" "$PACKAGES/local-worker-client_windows_v1_manifest.json"
for file in "$BACKUP/local-worker-client_windows_v1"/*; do
  test -f "$file" || continue
  cmp "$file" "$PACKAGES/local-worker-client_windows_v1/$(basename "$file")"
done
cmp "$BACKUP/observer_candidate_bridge.py" "$SCRIPTS/observer_candidate_bridge.py"
cmp "$BACKUP/v81_information_gain_controller.py" "$SCRIPTS/v81_information_gain_controller.py"
echo "V81_TO_V80_ROLLBACK_PREIMAGE_RESTORED"
