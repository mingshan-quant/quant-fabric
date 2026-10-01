#!/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11
"""
append_only_guard.py — CFB-024
Append-only ledger protection:
  1. Registry of all append-only JSONL ledgers
  2. Integrity check (SHA256 + line count)
  3. Safe append function
  4. Violation detection

Usage:
  python3 append_only_guard.py check    → integrity check all ledgers
  python3 append_only_guard.py snapshot → save integrity snapshot
  python3 append_only_guard.py list     → list protected ledgers
"""
# LEDGER_READER_MODE: streaming_compactor
import fcntl
import json, os, sys, hashlib
from datetime import datetime, timezone
from pathlib import Path

ROOT = os.environ.get('QF_ROOT', '/opt/quant-fabric')
LEDGER_DIR = os.path.join(ROOT, '14_ledgers')
SNAPSHOT_DIR = os.path.join(ROOT, '08_backups', 'ledger_integrity_snapshots')
SNAPSHOT_FILE = os.path.join(SNAPSHOT_DIR, 'append_only_integrity_snapshot.json')
VIOLATION_LOG = os.path.join(LEDGER_DIR, 'append_only_violations.jsonl')
GUARD_VERSION = 'CFB-024-v2-rolling-prefix'

# ═══════════════════════════════════════
# APPEND-ONLY LEDGER REGISTRY
# Every JSONL in this list MUST only be appended — NEVER write_file / overwrite / truncate
# ═══════════════════════════════════════
APPEND_ONLY_LEDGERS = [
    # Core operational
    'heartbeats.jsonl',
    'tasks.jsonl',
    'results.jsonl',
    'nodes.jsonl',
    'worker_state.jsonl',
    'worker_utilization.jsonl',
    'task_generation.jsonl',
    
    # Evidence & quality
    'evidence_index.jsonl',
    'execution_quality_ledger.jsonl',
    'structured_backtest_results.jsonl',
    'execution_boundary_ledger.jsonl',
    
    # Self-audit & governance
    'self_audit_actions.jsonl',        # ⚠️ CFB-024: was overwritten by write_file
    'self_audit_organs.jsonl',
    'self_audit_alerts.jsonl',
    'rule_self_audit.jsonl',
    'failure_patterns.jsonl',
    'append_only_violations.jsonl',     # ⚠️ this file itself
    
    # Five-dimension & evolution
    'five_dimension_metrics.jsonl',
    'five_dimension_metrics_v2.jsonl',
    'five_dimension_self_question.jsonl',
    'daily_five_dimension_delta.jsonl',
    'daily_five_dimension_snapshot.jsonl',
    'daily_five_dimension_canonical.jsonl',
    'profit_evolution_trace.jsonl',
    'self_growth_decision.jsonl',
    'worker_value_trace.jsonl',
    
    # Strategy pool & ranking
    'strategy_pool.jsonl',
    'dry_run_lifecycle_absorption_manifest.jsonl',
    'parameter_matrix_absorption_manifest.jsonl',
    'bnb_min_backtest_absorption_manifest.jsonl',
    'bnb_exploration_decisions.jsonl',
    'strategy_family_proposals.jsonl',
    'strategy_artifact_materialization_receipts.jsonl',
    'strategy_failure_memory.jsonl',
    'research_trial_ledger.jsonl',
    
    # Risk & trading
    'futures_risk_ledger.jsonl',
    'live_canary_ledger.jsonl',
    'live_small_readiness_ledger.jsonl',
    'data_coverage_ledger.jsonl',
    'opportunity_density_ledger.jsonl',
    
    # Engineering & infra
    'engineering_manifest.jsonl',
    'codex_followup_backlog.jsonl',
    'compaction_manifest.jsonl',
    'l02_capability_decisions.jsonl',
    'cron_stderr_audit.jsonl',
    'safe_task_ingestion_manifest.jsonl',
    'hub_observations.jsonl',
    
    # Model routing
    'model_routing_ledger.jsonl',
    'model_value_ledger.jsonl',
    'model_usage_log.jsonl',
    
    # Regime
    'regime_playbook.jsonl',
    
    # Staging & recovery
    'tripartite_absorption_events_staging.jsonl',
    'tasks_bnb_recovery.jsonl',
    'l02_param_absorption_interactive_write_20260623.jsonl',
]

def sha256_file(path):
    """Compute SHA256 of a file."""
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def sha256_prefix(path, size):
    """Hash exactly the bytes covered by the previous snapshot."""
    remaining = max(0, int(size or 0))
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while remaining:
            chunk = f.read(min(65536, remaining))
            if not chunk:
                break
            h.update(chunk)
            remaining -= len(chunk)
    if remaining:
        return None
    return h.hexdigest()


def save_snapshot(snapshot):
    os.makedirs(SNAPSHOT_DIR, exist_ok=True)
    tmp = SNAPSHOT_FILE + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(snapshot, f, indent=2, ensure_ascii=False)
        f.write('\n')
    os.replace(tmp, SNAPSHOT_FILE)

def count_lines(path):
    """Count lines in a file."""
    count = 0
    with open(path, 'rb') as f:
        for _ in f:
            count += 1
    return count


def snapshot_file(path):
    """Hash, count, and size the exact same byte prefix in one pass.

    Active heartbeat writers can append between separate hash/count/stat calls.
    A single pass prevents a snapshot whose hash covers N lines while its
    recorded size covers N+1 lines.
    """
    digest = hashlib.sha256()
    size = 0
    lines = 0
    last_byte = b""
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
            size += len(chunk)
            lines += chunk.count(b"\n")
            last_byte = chunk[-1:]
    if size and last_byte != b"\n":
        lines += 1
    return {
        "sha256": digest.hexdigest(),
        "lines": lines,
        "size_bytes": size,
    }

def get_integrity_snapshot():
    """Generate integrity snapshot for all registered ledgers."""
    snapshot = {
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'guard_version': GUARD_VERSION,
        'ledger_dir': LEDGER_DIR,
        'ledgers': {}
    }
    for ledger_name in APPEND_ONLY_LEDGERS:
        path = os.path.join(LEDGER_DIR, ledger_name)
        if os.path.exists(path):
            snapshot['ledgers'][ledger_name] = snapshot_file(path)
        else:
            snapshot['ledgers'][ledger_name] = {
                'exists': False,
            }
    return snapshot

def check_integrity():
    """Check all ledgers against the last snapshot. Returns violation list."""
    if not os.path.exists(SNAPSHOT_FILE):
        print("No snapshot found. Run 'snapshot' first.")
        return []

    with open(SNAPSHOT_FILE) as f:
        prev = json.load(f)

    violations = []
    current = get_integrity_snapshot()
    
    for name, prev_info in prev.get('ledgers', {}).items():
        cur_info = current['ledgers'].get(name, {})
        
        # File deleted
        if prev_info.get('exists', True) and not cur_info.get('exists', True):
            violations.append({
                'ledger': name,
                'violation': 'FILE_DELETED',
                'previous_sha256': prev_info.get('sha256'),
                'previous_lines': prev_info.get('lines'),
                'current': 'MISSING',
            })
            continue
        
        # New file — OK
        if not prev_info.get('exists', True) and cur_info.get('exists', True):
            continue
        
        if not cur_info.get('exists', True):
            continue
        
        # Line count or byte size decrease means truncation/overwrite.
        prev_lines = prev_info.get('lines', 0)
        cur_lines = cur_info.get('lines', 0)
        prev_size = int(prev_info.get('size_bytes') or 0)
        cur_size = int(cur_info.get('size_bytes') or 0)
        if cur_lines < prev_lines or cur_size < prev_size:
            violations.append({
                'ledger': name,
                'violation': 'LEDGER_TRUNCATED',
                'previous_lines': prev_lines,
                'current_lines': cur_lines,
                'delta': cur_lines - prev_lines,
                'previous_size_bytes': prev_size,
                'current_size_bytes': cur_size,
                'severity': 'CRITICAL' if cur_lines < prev_lines * 0.5 else 'HIGH',
            })

        # Appends change the full hash. The old byte prefix must remain exact.
        elif prev_size and sha256_prefix(
            os.path.join(LEDGER_DIR, name), prev_size
        ) != prev_info.get('sha256'):
            violations.append({
                'ledger': name,
                'violation': 'APPEND_ONLY_PREFIX_MODIFIED',
                'previous_lines': prev_lines,
                'current_lines': cur_lines,
                'previous_size_bytes': prev_size,
                'current_size_bytes': cur_size,
                'severity': 'CRITICAL',
            })
    
    return violations

def safe_append(path, entry_dict):
    """Safely append a JSON line to an append-only ledger."""
    path_obj = Path(path)
    ledger_name = path_obj.name
    
    if ledger_name in APPEND_ONLY_LEDGERS:
        os.makedirs(path_obj.parent, exist_ok=True)
        line = json.dumps(entry_dict, ensure_ascii=False) + '\n'
        lock_path = path_obj.with_name(path_obj.name + '.lock')
        with open(lock_path, 'a+', encoding='utf-8') as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            with open(path, 'a', encoding='utf-8') as f:
                f.write(line)
                f.flush()
                os.fsync(f.fileno())
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        return True
    else:
        raise ValueError(f"NOT an append-only ledger: {ledger_name}")

def log_violation(violation):
    """Log a violation to the violation ledger (append-only)."""
    entry = {
        'event': 'append_only_violation',
        'detected_at': datetime.now(timezone.utc).isoformat(),
        'guard_version': GUARD_VERSION,
        **violation
    }
    safe_append(VIOLATION_LOG, entry)

# === CLI ===
if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'check'
    
    if cmd == 'snapshot':
        snapshot = get_integrity_snapshot()
        save_snapshot(snapshot)
        count = len([
            value for value in snapshot['ledgers'].values()
            if value.get('exists', True)
        ])
        print(f"Snapshot saved: {count} ledgers → {SNAPSHOT_FILE}")
        
    elif cmd == 'check':
        violations = check_integrity()
        if violations:
            print(f"⚠️ {len(violations)} violation(s) detected:")
            for v in violations:
                print(f"  - {v['ledger']}: {v['violation']} (prev={v.get('previous_lines',0)} now={v.get('current_lines',0)})")
                log_violation(v)
        else:
            save_snapshot(get_integrity_snapshot())
            print("✓ All append-only ledgers pass integrity check; rolling snapshot advanced")
            
    elif cmd == 'list':
        existing = 0
        missing = 0
        for name in sorted(APPEND_ONLY_LEDGERS):
            path = os.path.join(LEDGER_DIR, name)
            if os.path.exists(path):
                lines = count_lines(path)
                print(f"  ✓ {name} ({lines} lines)")
                existing += 1
            else:
                print(f"  ✗ {name} (missing)")
                missing += 1
        print(f"\n{existing} existing, {missing} missing, {len(APPEND_ONLY_LEDGERS)} total")
        
    elif cmd == 'verify_file':
        # Quick check: is a given file in the append-only registry?
        target = sys.argv[2] if len(sys.argv) > 2 else ''
        basename = os.path.basename(target) or target
        if basename in APPEND_ONLY_LEDGERS:
            print(f"⛔ FORBIDDEN: {basename} is append-only → NEVER use write_file on this")
            sys.exit(1)
        else:
            print(f"✓ {basename} not in append-only registry (safe to write_file)")
            
    else:
        print(f"Unknown command: {cmd}")
        print("Usage: append_only_guard.py [check|snapshot|list|verify_file <name>]")
