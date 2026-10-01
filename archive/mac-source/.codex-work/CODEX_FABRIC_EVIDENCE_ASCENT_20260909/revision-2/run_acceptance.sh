#!/usr/bin/env bash
set -euo pipefail
export HERMES_HOME=/opt/quant-fabric/09_configs/hermes
set -a
. /opt/quant-fabric/09_configs/hermes/.env
set +a
BASE=/opt/quant-fabric/04_reports/CODEX_FABRIC_EVIDENCE_ASCENT_20260909/revision-2
exec /opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/hermes \
 --in /opt/quant-fabric --reasoning high --toolsets terminal,file \
 --usage-file "$BASE/hermes_acceptance_usage.json" \
 --oneshot "$(< "$BASE/hermes_acceptance_prompt.md")

Append-only Builder reference erratum, not a criteria change: the natural failure
ledger is /opt/quant-fabric/14_ledgers/failure_patterns.jsonl, not the misspelled
failure_pattern_ledger.jsonl in the frozen builder summary. Verify raw event
timestamp 2026-09-09T01:34:46.894782+00:00 and pattern
V81_INFORMATION_GAIN_CONTROLLER_FAILED. This correction is preserved in
$BASE/reference_correction.json. Old frozen bytes remain unchanged."
