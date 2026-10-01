#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/CODEX-V81-BLIND-HYPOTHESIS-20260822T134500BJT"
PREIMAGE="$BACKUP/preimage_v81"
DRILL="$BACKUP/rollback_drill_v81_to_v80"
PACKAGES="$ROOT/11_packages"
SCRIPTS="$ROOT/10_scripts"

rm -rf "$DRILL"
install -d -m 0755 "$DRILL/local-worker-client_windows_v1"

before="$DRILL/production_before.sha256"
after="$DRILL/production_after.sha256"
sha256sum \
  "$PACKAGES/local-worker-client_windows_v1.zip" \
  "$PACKAGES/local-worker-client_windows_v1_manifest.json" \
  "$SCRIPTS/observer_candidate_bridge.py" \
  "$SCRIPTS/v81_information_gain_controller.py" > "$before"

cp -a "$PREIMAGE/local-worker-client_windows_v1/." "$DRILL/local-worker-client_windows_v1/"
install -m 0644 "$PREIMAGE/local-worker-client_windows_v1.zip" "$DRILL/local-worker-client_windows_v1.zip"
install -m 0644 "$PREIMAGE/local-worker-client_windows_v1_manifest.json" "$DRILL/local-worker-client_windows_v1_manifest.json"
install -m 0755 "$PREIMAGE/observer_candidate_bridge.py" "$DRILL/observer_candidate_bridge.py"
install -m 0755 "$PREIMAGE/v81_information_gain_controller.py" "$DRILL/v81_information_gain_controller.py"

cmp "$PREIMAGE/local-worker-client_windows_v1.zip" "$DRILL/local-worker-client_windows_v1.zip"
cmp "$PREIMAGE/local-worker-client_windows_v1_manifest.json" "$DRILL/local-worker-client_windows_v1_manifest.json"
cmp "$PREIMAGE/observer_candidate_bridge.py" "$DRILL/observer_candidate_bridge.py"
cmp "$PREIMAGE/v81_information_gain_controller.py" "$DRILL/v81_information_gain_controller.py"

sha256sum \
  "$PACKAGES/local-worker-client_windows_v1.zip" \
  "$PACKAGES/local-worker-client_windows_v1_manifest.json" \
  "$SCRIPTS/observer_candidate_bridge.py" \
  "$SCRIPTS/v81_information_gain_controller.py" > "$after"
cmp "$before" "$after"

python3 - "$DRILL" <<'PY'
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

drill = Path(sys.argv[1])
manifest_path = drill / "local-worker-client_windows_v1_manifest.json"
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

expected = {
    "worker_version": "V1.1.23.80",
    "package_sha256": "3090dab2db8b3a26621093550e1cbc133e0743abff98f8924cf89f69f265a9ef",
    "source_sha256": "c2c506c0ad51e71c81ef90787e4c4f2dfd193f80db875218d3abbf4d377b602d",
    "manifest_identity_hash": "c22d04cffb3bbfc43012ddeb1ad67e2b76e6a04781867a57da52ccbcf6b3ff68",
    "manifest_file_sha256": "09edc441d5db17995900468c34a8eef206c705b89d9703d7473053a6c075e7ed",
}

actual = {
    "worker_version": manifest.get("version") or manifest.get("worker_version"),
    "package_sha256": sha256(drill / "local-worker-client_windows_v1.zip"),
    "source_sha256": manifest.get("source_sha256") or manifest.get("source_hash"),
    "manifest_identity_hash": hashlib.sha256(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest(),
    "manifest_file_sha256": sha256(manifest_path),
}

if actual != expected:
    raise SystemExit("isolated v80 pre-image identity mismatch: " + json.dumps(actual, sort_keys=True))

result = {
    "created_at": datetime.now(timezone.utc).isoformat(),
    "event": "v81_to_v80_non_destructive_rollback_drill",
    **actual,
    "production_mutated": False,
    "status": "PASS",
}
(drill / "result.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(json.dumps(result, separators=(",", ":"), sort_keys=True))
PY
