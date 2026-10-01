#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/codex_v7_research_supply_leap_20260719_preimage"
PYTHON="$ROOT/06_services/cloud-hub-api/venv/bin/python"

restore_file() {
    local relative_path="$1"
    local source="$BACKUP/$relative_path"
    local target="$ROOT/$relative_path"
    local temporary="${target}.codex-rollback.$$"

    test -f "$source"
    install -m "$(stat -c '%a' "$target")" "$source" "$temporary"
    mv -f "$temporary" "$target"
}

restore_file "10_scripts/v7_market_opportunity_engine.py"
restore_file "10_scripts/self_operating_daemon.py"
restore_file "10_scripts/strategy_family_proposer.py"
restore_file "10_scripts/strategy_research_frontend.py"
restore_file "06_services/cloud-hub-api/main.py"
restore_file "10_scripts/observer_candidate_bridge.py"

(
    cd "$ROOT"
    sha256sum --check "$BACKUP/SHA256SUMS.before"
)

"$PYTHON" -m py_compile \
    "$ROOT/10_scripts/v7_market_opportunity_engine.py" \
    "$ROOT/10_scripts/self_operating_daemon.py" \
    "$ROOT/10_scripts/strategy_family_proposer.py" \
    "$ROOT/10_scripts/strategy_research_frontend.py" \
    "$ROOT/06_services/cloud-hub-api/main.py" \
    "$ROOT/10_scripts/observer_candidate_bridge.py"

systemctl restart cloud-hub-api.service
systemctl restart quant-fabric-self-operating-daemon.service

for _ in $(seq 1 30); do
    if curl --fail --silent --max-time 2 http://127.0.0.1:18080/health >/dev/null \
        && systemctl is-active --quiet quant-fabric-self-operating-daemon.service; then
        printf '%s\n' "ROLLBACK_OK"
        exit 0
    fi
    sleep 1
done

printf '%s\n' "ROLLBACK_SMOKE_FAILED" >&2
exit 1
