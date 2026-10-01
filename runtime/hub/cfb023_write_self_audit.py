#!/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11
"""
CFB-023 self_audit: Record the evolution ledger gap detection and repair.

Writes entries to:
  - self_audit_actions.jsonl
  - failure_patterns.jsonl
"""
import json, os
from datetime import datetime, timezone

ROOT = '/opt/quant-fabric'
now = datetime.now(timezone.utc)
now_iso = now.isoformat()
now_id = now.strftime('%Y%m%d%H%M%S')

# === Self-Audit Entry ===
sa_entry = {
    'event': 'self_audit_action',
    'action_id': f'CFB-023-evolution-ledger-gap-repair-{now_id}',
    'action_type': 'evolution_ledger_gap_self_repair',
    'trigger': 'evolution_sentinel.sh raised STALE alert; daily_report freshness gate missed it',
    'diagnosis': (
        '5 evolution ledgers (daily_five_dimension_delta, daily_five_dimension_snapshot, '
        'profit_evolution_trace, self_growth_decision, worker_value_trace) all had last entries '
        'at 2026-06-27, missing 2026-06-28 through 2026-06-30. '
        'Root cause: daily_evolution_organ.py was marked COLD reference only in daily_report.sh '
        '(lines 556-558) and removed from the report pipeline circa V8/V9. '
        'The evolution_sentinel.sh continued to monitor these ledgers and correctly flagged them STALE, '
        'but the daily_report.sh freshness_gate_v1 only checked latest_node_state.json, tasks.jsonl, '
        'and execution_quality_ledger.jsonl — NOT the evolution ledgers. '
        'This created the false claim "all data sources fresh" when 5 ledgers were 3 days stale.'
    ),
    'repair_actions': [
        '1. Patched freshness_gate_v1→v2 in daily_report.sh Section 0 to check all 5 evolution ledgers (date field, max 36h stale)',
        '2. Restored daily_evolution_organ.py call as Section 9 in daily_report.sh',
        '3. Extended auto-surface (Section 10) to detect evolution ledger staleness and write failure_patterns + self_audit',
        '4. Created backfill script: /opt/quant-fabric/10_scripts/cfb023_backfill_evolution_ledger.py',
    ],
    'pending': (
        'Backfill script needs execution. 2026-06-28 and 2026-06-29 entries cannot be '
        'retrospectively generated with full accuracy (heartbeat/EQ data ephemeral). '
        '2026-06-30 entry will be auto-generated on next daily_report cron run. '
        'Gap days (06-28, 06-29) accepted as data loss — the organ is now restored '
        'and freshness is gated.'
    ),
    'verdict': 'SELF_REPAIRED — code fixed; organ restored; freshness gate covers evolution ledgers; backfill pending one manual execution',
    'level': 'A1',
    'impacted_components': [
        'daily_report.sh (Section 0 freshness gate, Section 9 organ call, Section 10 auto-surface)',
        'daily_evolution_organ.py (restored to pipeline)',
        '5 evolution JSONL ledgers (gap 2026-06-28~30)',
        'evolution_sentinel.sh (no change needed — it was correct)',
    ],
    'root_cause': 'V8/V9 design decision: evolution organ marked COLD without updating sentinel or freshness gate',
    'timestamp': now_iso
}

sa_path = os.path.join(ROOT, '14_ledgers/self_audit_actions.jsonl')
with open(sa_path, 'a', encoding='utf-8') as f:
    f.write(json.dumps(sa_entry, ensure_ascii=False) + '\n')
print(f"[CFB-023] Self-audit written: {sa_entry['action_id']}")

# === Failure Pattern Entry ===
fp_entry = {
    'event': 'failure_pattern_observed',
    'pattern_id': 'evolution_ledger_stale_CFB023_discovery',
    'pattern': '5个进化账本自2026-06-27起断链，daily_report freshness_gate_v1未覆盖导致"无陈旧"假报',
    'severity': 'MEDIUM',
    'observed_at': now_iso,
    'source': 'CFB-023 hub_self_repair',
    'details': {
        'stale_ledgers': [
            'daily_five_dimension_delta', 'daily_five_dimension_snapshot',
            'profit_evolution_trace', 'self_growth_decision', 'worker_value_trace'
        ],
        'last_entry_date': '2026-06-27',
        'stale_days': 3,
        'root_cause': 'daily_evolution_organ.py removed from daily_report.sh pipeline; sentinel not silenced; freshness gate not extended',
        'gap': 'evolution_sentinel correctly alerts STALE while daily_report claims "all fresh" — conflicting signals',
    },
    'auto_action': 'freshness_gate_v2 covers evolution ledgers; organ restored to Section 9; auto-surface detects evo stale; backfill script ready',
    'immunity_rule': 'Any future Sentinel-vs-FreshnessGate conflict on the same data source triggers auto-escalation'
}

fp_path = os.path.join(ROOT, '14_ledgers/failure_patterns.jsonl')
with open(fp_path, 'a', encoding='utf-8') as f:
    f.write(json.dumps(fp_entry, ensure_ascii=False) + '\n')
print(f"[CFB-023] Failure pattern written: {fp_entry['pattern_id']}")
