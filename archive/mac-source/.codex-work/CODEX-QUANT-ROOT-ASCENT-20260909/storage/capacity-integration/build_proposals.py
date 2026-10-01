#!/usr/bin/env python3
"""Generate review-only diffs against captured live code. Never accesses Main files."""
import ast
import difflib
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE/'proposed'
OUT.mkdir(exist_ok=True)
PATCHES = HERE/'diffs'
PATCHES.mkdir(exist_ok=True)
manifest = []


def replace(text, old, new, count=1):
    assert text.count(old) == count, 'preimage anchor count: '+old[:100]
    return text.replace(old, new)


def emit(name, new):
    old = (HERE/'live'/name).read_text()
    ast.parse(new)
    (OUT/name).write_text(new)
    (PATCHES/(name+'.patch')).write_text(''.join(difflib.unified_diff(
        old.splitlines(True), new.splitlines(True), fromfile='a/10_scripts/'+name,
        tofile='b/10_scripts/'+name)))
    manifest.append({'path': '/opt/quant-fabric/10_scripts/'+name,
                     'old_sha256': hashlib.sha256(old.encode()).hexdigest(),
                     'new_sha256': hashlib.sha256(new.encode()).hexdigest(),
                     'deployment': 'REVIEW_ONLY_NO_LIVE_WRITE'})


name = 'self_operating_daemon.py'
s = (HERE/'live'/name).read_text()
s = replace(s, 'from pathlib import Path\n', 'from pathlib import Path\nfrom capacity_guard import current_policy as capacity_policy\n')
s = replace(s, '    disk = shutil.disk_usage(str(ROOT))\n', '    capacity = capacity_policy(ROOT)\n    disk = capacity.get("sample") or {}\n')
s = replace(s, '"disk_total_mb": round(disk.total / 1024 / 1024, 1),',
            '"disk_total_mb": round(disk.get("total_bytes", 0) / 1024 / 1024, 1),')
s = replace(s, '"disk_free_mb": round(disk.free / 1024 / 1024, 1),',
            '"disk_free_mb": round(capacity.get("available_bytes", 0) / 1024 / 1024, 1),')
s = replace(s, '"disk_percent": round((disk.used / disk.total) * 100, 1),',
            '"disk_percent": capacity.get("usage_percent"),\n        "capacity": capacity,')
s = replace(s, '    disk = resources.get("disk_percent")\n',
            '    disk_blocked = not (resources.get("capacity") or {}).get("admission_allowed", False)\n', 2)
s = replace(s, '(disk is not None and disk > 88)', 'disk_blocked', 2)
emit(name, s)

name = 'research_supply_starvation_detector.py'
s = (HERE/'live'/name).read_text()
s = replace(s, 'from pathlib import Path\n', 'from pathlib import Path\nfrom capacity_guard import current_policy as capacity_policy\n')
s = replace(s, '    disk = shutil.disk_usage(str(root))\n',
            '    # This is bounded review headroom, not permission for an unbounded trial.\n'
            '    capacity = capacity_policy(root, requested_bytes=100*1024, requested_inodes=4)\n')
s = replace(s, '    disk_percent = round(disk.used / disk.total * 100, 1) if disk.total else None\n',
            '    disk_percent = capacity.get("usage_percent")\n')
s = replace(s, '(disk_percent is None or disk_percent < 90.0)', 'capacity.get("admission_allowed", False)')
s = replace(s, '        "disk_percent": disk_percent,\n',
            '        "disk_percent": disk_percent,\n        "capacity": capacity,\n'
            '        "capacity_scope": "BOUNDED_100_KIB_REVIEW_NOT_TRIAL_ADMISSION",\n')
emit(name, s)

name = 'safe_task_ingestion.py'
s = (HERE/'live'/name).read_text()
s = replace(s, "\n                 payload_label='in_process', write_evidence=True):\n",
            "\n                 payload_label='in_process', write_evidence=True, capacity_budget=None):\n")
s = replace(s, 'return _ingest_tasks_locked(raw_tasks, source, protect_hot, dry_run, payload_label, write_evidence)',
            'return _ingest_tasks_locked(raw_tasks, source, protect_hot, dry_run, payload_label, write_evidence, capacity_budget)')
s = replace(s, "\n                         payload_label='in_process', write_evidence=True):\n",
            "\n                         payload_label='in_process', write_evidence=True, capacity_budget=None):\n")
s = replace(s, '    transaction = None\n    if not dry_run and accepted_records:\n', '''    capacity = None
    if ingested:
        from capacity_guard import current_policy
        try:
            # Only the trusted caller may attest the whole batch's Hub peak budget.
            # Raw task/payload fields cannot upgrade UNBOUNDED to BOUNDED_SMALL.
            if capacity_budget is not None and not isinstance(capacity_budget, dict):
                raise ValueError('capacity_budget_must_be_trusted_mapping')
            declared = (capacity_budget or {}).get('requested_bytes')
            if declared is not None and (type(declared) is not int or declared <
                    len(json.dumps(raw_tasks, ensure_ascii=True).encode('utf-8'))):
                raise ValueError('capacity_budget_below_existing_payload_bytes')
            capacity = current_policy(ROOT, **(capacity_budget or {}))
        except (TypeError, ValueError) as exc:
            capacity = {'admission_allowed': False, 'blockers': [type(exc).__name__]}
        if not capacity['admission_allowed']:
            errors.append({'error': 'capacity_admission_blocked', 'capacity': capacity})
            accepted_records.clear()
            ingested.clear()
    transaction = None
    if not dry_run and accepted_records:
''')
s = replace(s, '    evidence_path = None\n    if not dry_run:\n',
            "    manifest['capacity_admission'] = capacity\n    evidence_path = None\n    if not dry_run:\n")
emit(name, s)

name = 'observer_candidate_bridge.py'
s = (HERE/'live'/name).read_text()
s = replace(s, 'def main():\n', '''def trusted_program_capacity_budget(tasks):
    # The standing bound applies only after the existing frozen-program validator.
    # 2 x 64 MiB evidence copies + 4 MiB task/receipt overhead; never SMALL.
    if len(tasks) != 1:
        return None
    task = tasks[0]
    params = task.get('params') or {}
    if not params.get('research_program_id'):
        return None
    from research_program_controller import validate_registered_task
    validate_registered_task(task)
    if (task.get('task_type') != 'freqtrade_min_backtest' or task.get('target_node') != 'local-01'
            or params.get('require_trade_cashflows') is not True
            or params.get('research_only') is not True
            or task.get('source_metric') != 'governed_research_program'
            or len(json.dumps(task, ensure_ascii=True).encode('utf-8')) > 1024**2):
        raise ValueError('frozen_program_capacity_envelope_mismatch')
    return {'requested_bytes': 132*1024**2, 'requested_inodes': 256}


def observer_capacity_snapshot(dry_run):
    try:
        from capacity_guard import current_policy, record_observer_sample
        capacity = current_policy() if dry_run else record_observer_sample()
        result = {key: capacity.get(key) for key in (
            'pressure', 'usage_percent', 'inode_usage_percent', 'available_bytes', 'free_inodes',
            'recovery_floor_bytes', 'headroom_to_85_bytes', 'headroom_to_90_bytes', 'maintenance_required')}
        result['growth'] = {key: (capacity.get('growth') or {}).get(key)
                            for key in ('status', 'forecast_72h_bytes', 'sustained_bytes_per_second')}
        result['history_mutation'] = not dry_run
        return result
    except Exception as exc:
        # Sampling failure never skips terminal evidence or result reconciliation.
        print('capacity_sampler_failed:' + type(exc).__name__, file=sys.stderr)
        return {'pressure': 'UNKNOWN', 'sampler_error': type(exc).__name__,
                'history_mutation': False if dry_run else 'UNKNOWN'}


def main():
''')
s = replace(s, "        payload_label='observer_candidate_bridge_in_process',\n        write_evidence=True,\n",
            "        payload_label='observer_candidate_bridge_in_process',\n        write_evidence=True,\n"
            "        capacity_budget=trusted_program_capacity_budget(tasks_to_create),\n")
s = replace(s, "    result = main()\n    if '--dry-run' not in sys.argv:\n",
            "    capacity_snapshot = observer_capacity_snapshot(\n"
            "        dry_run=os.environ.get('OBSERVER_BRIDGE_DRY_RUN') == '1')\n"
            "    result = main()\n    result['capacity'] = capacity_snapshot\n"
            "    if '--dry-run' not in sys.argv:\n")
emit(name, s)

module = (HERE/'capacity_guard.py').read_text()
ast.parse(module)
(PATCHES/'capacity_guard.py.patch').write_text(''.join(difflib.unified_diff(
    [], module.splitlines(True), fromfile='/dev/null', tofile='b/10_scripts/capacity_guard.py')))
manifest.append({'path': '/opt/quant-fabric/10_scripts/capacity_guard.py', 'old_sha256': None,
                 'new_sha256': hashlib.sha256(module.encode()).hexdigest(),
                 'deployment': 'REVIEW_ONLY_NEW_SMALL_SHARED_MODULE_VERIFY_ABSENCE'})
(HERE/'PATCH_MANIFEST.json').write_text(json.dumps({'patches': manifest,
    'sole_sampler': 'existing observer CLI after argument handling; no new scheduler/daemon',
    'live_writes': False, 'main_observer_files_edited': False}, indent=2)+'\n')
print(json.dumps({'review_only_patches': len(manifest), 'manifest': str(HERE/'PATCH_MANIFEST.json')}, indent=2))
