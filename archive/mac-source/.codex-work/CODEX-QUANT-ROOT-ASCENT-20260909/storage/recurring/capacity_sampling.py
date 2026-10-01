#!/usr/bin/env python3
"""Bounded capacity history for existing weekly retention and observer callbacks."""
import fcntl
import json
import math
import os
from pathlib import Path
import time

from capacity_guard import evaluate, sample
from cache_maintenance import durable_json

ROOT = Path('/opt/quant-fabric')
MAX_POINTS, SAMPLE_INTERVAL = 2048, 300


def observer_hook(root=ROOT, requested_bytes=0, pending_bytes=None, planned_inodes=0,
                  transient_peak_bytes=2 * 1024**3, persist=True):
    """Call from an existing observer tick; never dispatch or delete from here.

pending_bytes is remaining *unallocated* package/extract/rollback demand, not
already allocated staging. Unknown reservations block expansion, not monitoring.
"""
    current = sample(root)
    device = os.stat(str(root)).st_dev
    directory = root / '04_reports/maintenance_retention_v2'
    state_path = directory / 'capacity_samples.json'
    history, errors = [], []
    try:
        if state_path.exists():
            if state_path.is_symlink() or state_path.stat().st_size > 1024 * 1024:
                raise ValueError('capacity_state_bound')
            state = json.loads(state_path.read_text())
            if state.get('schema') != 'capacity-samples-v1' or state['device'] != device:
                raise ValueError('capacity_filesystem_identity_changed')
            history = state['samples']
            if not isinstance(history, list) or len(history) > MAX_POINTS:
                raise ValueError('capacity_history_bound')
            last = 0
            for row in history:
                if any(not isinstance(row.get(k), (int, float)) or not math.isfinite(row[k]) or row[k] < 0
                       for k in ('at', 'used_bytes', 'available_bytes', 'total_bytes', 'inodes', 'free_inodes')):
                    raise ValueError('capacity_history_invalid')
                if row['at'] <= last or row['at'] > current['at'] or row['total_bytes'] != current['total_bytes']:
                    raise ValueError('capacity_history_time_or_volume_changed')
                last = row['at']
    except (OSError, ValueError, TypeError, KeyError) as exc:
        history = []
        errors.append('capacity_history:' + type(exc).__name__)
    if persist and not errors:
        directory.mkdir(parents=True, exist_ok=True)
        lock_path = directory / 'capacity_samples.lock'
        fd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            # Do not overwrite a newer writer's history read before acquiring lock.
            if state_path.exists():
                latest = json.loads(state_path.read_text())
                if latest.get('samples') != history:
                    errors.append('capacity_sample_race_retry_next_tick')
            if not errors and (not history or current['at'] - history[-1]['at'] >= SAMPLE_INTERVAL):
                history = [r for r in history if current['at'] - r['at'] <= 7 * 86400]
                durable_json(state_path, {'schema': 'capacity-samples-v1', 'device': device,
                                         'samples': (history + [current])[-MAX_POINTS:]})
        except (OSError, ValueError) as exc:
            errors.append('capacity_sample_unavailable:' + type(exc).__name__)
        finally:
            os.close(fd)
    states = [root / '09_configs/hermes/state.db', root / '14_ledgers/v8_canonical_core.sqlite3']
    sizes = [p.stat().st_size + (Path(str(p) + '-wal').stat().st_size if Path(str(p) + '-wal').is_file() else 0)
             for p in states if p.is_file()]
    points = [r for r in history if current['at'] - 7 * 86400 <= r['at'] < current['at']] + [current]
    rates = [max(0, a['free_inodes'] - b['free_inodes']) / (b['at'] - a['at'])
             for a, b in zip(points, points[1:]) if b['at'] - a['at'] >= 60]
    inode_peak = max(rates) if rates else None
    inode_growth_reserve = math.ceil((inode_peak or 0) * 72 * 3600)
    output = evaluate(current, history, requested_bytes=requested_bytes,
                      pending_bytes=0 if pending_bytes is None else pending_bytes,
                      largest_state_bytes=max(sizes, default=0), transient_peak_bytes=transient_peak_bytes,
                      planned_inodes=planned_inodes + inode_growth_reserve)
    if pending_bytes is None:
        errors.append('pending_recovery_reservation_unknown')
    if not sizes:
        errors.append('live_state_size_unknown')
    output['admission_blockers'] += errors
    output['admission_allowed'] = not output['admission_blockers']
    output.update(sample=current, history_points=len(history), history_limit=MAX_POINTS,
                  observed_peak_inode_growth_per_second=inode_peak,
                  conservative_72h_inode_growth_reserve=inode_growth_reserve,
                  sample_interval_seconds=SAMPLE_INTERVAL, observer_action='GATE_FUTURE_EXPANSION_ONLY',
                  deletion_decision='INDEPENDENT_APPROVED_CACHE_POLICY_AND_FRESHPROOF_REQUIRED')
    return output
