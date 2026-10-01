#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
DELIVERY="$ROOT/04_reports/CODEX-SYSTEM-BASELINE-20260801T170712Z"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"
TASKS="$ROOT/14_ledgers/tasks.jsonl"

task_before="$(stat -c '%i:%s' "$TASKS"):$(sha256sum "$TASKS" | awk '{print $1}')"

"$PY" -m py_compile \
  "$ROOT/06_services/cloud-hub-api/main.py" \
  "$ROOT/10_scripts/worker_dispatch_gate.py" \
  "$ROOT/10_scripts/self_operating_daemon.py" \
  "$ROOT/10_scripts/observer_candidate_bridge.py" \
  "$ROOT/10_scripts/safe_task_ingestion.py" \
  "$ROOT/10_scripts/worker_identity_selfupdate_immunity.py" \
  "$ROOT/10_scripts/v7_market_opportunity_engine.py" \
  "$ROOT/10_scripts/research_opportunity_compiler.py" \
  "$ROOT/10_scripts/worker_security_cutover.py" \
  "$ROOT/10_scripts/autonomy_sleep_wake.py" \
  "$ROOT/10_scripts/hub_cognitive_observer.py" \
  "$ROOT/10_scripts/daily_report_v6.py"

bash -n \
  "$ROOT/10_scripts/worker_sleep_sentinel.sh" \
  "$ROOT/09_configs/hermes/scripts/worker_sleep_sentinel.sh" \
  "$DELIVERY/apply_control_plane_identity_cutover.sh" \
  "$DELIVERY/apply_sleep_wake_owner_convergence.sh" \
  "$DELIVERY/apply_failure_pattern_transition_dedup.sh" \
  "$DELIVERY/apply_legacy_shared_credential_path_retirement.sh" \
  "$ROOT/08_backups/CODEX-SYSTEM-BASELINE-20260801T170712Z/rollback_system_baseline_20260801.sh"

test "$(stat -c '%a' "$ROOT/11_packages/JOIN_LOCAL_01.txt")" = 600
test "$(stat -c '%a' "$ROOT/11_packages/JOIN_LOCAL_02.txt")" = 600
test "$(stat -c '%a' "$ROOT/11_packages/L01_RECOVERY_TEMPLATE.json")" = 600
grep -q 'RETIRED_FAIL_CLOSED' "$ROOT/09_configs/hermes/scripts/credential_delivery.sh"
grep -q 'RETIRED_FAIL_CLOSED' "$ROOT/09_configs/hermes/scripts/l01_delivery_prep.sh"
grep -q 'RETIRED_FAIL_CLOSED' "$ROOT/09_configs/hermes/scripts/local02_final_payload.sh"

"$PY" - <<'PY'
import json
from pathlib import Path

paths = [
    Path('/opt/quant-fabric/04_reports/current_software_baseline.json'),
    Path('/opt/quant-fabric/14_ledgers/autonomy_sleep_wake_state.json'),
    Path('/opt/quant-fabric/14_ledgers/worker_sleep_sentinel_state.json'),
    Path('/opt/quant-fabric/04_reports/CODEX-SYSTEM-BASELINE-20260801T170712Z/source_manifest.json'),
    Path('/opt/quant-fabric/04_reports/CODEX-SYSTEM-BASELINE-20260801T170712Z/final_smoke_20260801.json'),
    Path('/opt/quant-fabric/04_reports/CODEX-SYSTEM-BASELINE-20260801T170712Z/hub_canonical_acceptance_request_20260801.json'),
    Path('/opt/quant-fabric/03_evidence/inbox/codex_system_baseline_autonomy_closure_20260801T193300Z.json'),
]
for path in paths:
    json.loads(path.read_text(encoding='utf-8'))

state = json.loads(paths[1].read_text(encoding='utf-8'))
assert state['mode'] == 'BLOCKED_EXTERNAL'
assert state['reason'] == 'WORKER_ADMIN_RECOVERY_REQUIRED'
assert state['task_generation_allowed'] is False
assert state['duplicate_task_emission_forbidden'] is True
assert state['worker_dispatch']['local-01']['decision'] == 'ALLOW'
assert state['worker_dispatch']['local-02']['decision'] == 'DEFER_EXTERNAL_BLOCKER'
assert state['hard_gates'] == {
    'current_level': 'L5',
    'forward_candidate': 0,
    'live_small': 'NOT_READY',
    'verified_positive': 0,
}

failure_path = Path('/opt/quant-fabric/14_ledgers/failure_patterns.jsonl')
signature = 'be2ff2e33997128856f1f0044801d916067acbf9cc42190a19972fa6940ae38d'
count = 0
for raw in failure_path.read_text(encoding='utf-8').splitlines():
    if not raw.strip():
        continue
    try:
        row = json.loads(raw)
    except json.JSONDecodeError:
        continue
    if row.get('governance_signature') == signature:
        count += 1
assert count == 1, count

index_path = Path('/opt/quant-fabric/14_ledgers/evidence_index.jsonl')
evidence_hash = 'bfc7b5515f4be4a4ce449e3274372fd511126acdb19f78ca631baf0ed06e3984'
assert sum(
    1 for raw in index_path.read_text(encoding='utf-8').splitlines()
    if raw.strip() and json.loads(raw).get('content_sha256') == evidence_hash
) == 1
security_evidence_hash = '1df9d8785a00075260dff8d0105279dd6db2245cc03c4c289dbd9761d455cc66'
assert sum(
    1 for raw in index_path.read_text(encoding='utf-8').splitlines()
    if raw.strip() and json.loads(raw).get('content_sha256') == security_evidence_hash
) == 1
print('SCHEMA_STATE_AND_IDEMPOTENCY_PASS')
PY

cd "$DELIVERY"
sha256sum -c SHA256SUMS >/dev/null
cd "$ROOT"

"$ROOT/08_backups/CODEX-SYSTEM-BASELINE-20260801T170712Z/rollback_system_baseline_20260801.sh" --check >/dev/null
"$PY" "$ROOT/10_scripts/hermes_qq_patch_guard.py" --check >/dev/null
"$ROOT/06_services/freqtrade/venv/bin/freqtrade" --version | grep -q '2026.7'
"$PY" "$ROOT/10_scripts/autonomy_sleep_wake.py" --plan-only >/dev/null
"$PY" "$ROOT/10_scripts/jsonl_incremental_integrity_guard.py" | grep -q '"status": "pass"'

for service in \
  cloud-hub-api.service \
  cloud-hub-api-tls.service \
  quant-fabric-self-operating-daemon.service \
  hermes-gateway-cloud-hub.service \
  hermes-dashboard-cloud-hub.service \
  crond.service; do
  systemctl is-active --quiet "$service"
done

curl -fsS http://127.0.0.1:18080/health >/dev/null
curl -kfsS https://127.0.0.1:18443/health >/dev/null
grep -q 'ORGAN BRIDGE OWNER: dedicated quant-fabric-research-observer cron' "$ROOT/05_logs/cron/hub_cognitive_observer.log"

"$PY" "$ROOT/10_scripts/worker_dispatch_gate.py" --node local-01 --require-version V1.1.23.46 --heartbeat-fresh-seconds 900 | grep -q '"decision": "ALLOW"'
set +e
local02_gate="$("$PY" "$ROOT/10_scripts/worker_dispatch_gate.py" --node local-02 --require-version V1.1.23.46 --heartbeat-fresh-seconds 900)"
local02_rc=$?
set -e
test "$local02_rc" -ne 0
grep -q '"decision": "DEFER_EXTERNAL_BLOCKER"' <<<"$local02_gate"

task_after="$(stat -c '%i:%s' "$TASKS"):$(sha256sum "$TASKS" | awk '{print $1}')"
test "$task_before" = "$task_after"

echo "FINAL_SMOKE_PASS_WITH_EXTERNAL_BLOCKER"
echo "task_ledger=$task_after"
