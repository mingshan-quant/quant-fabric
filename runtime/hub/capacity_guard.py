"""Shared Hub capacity projection/admission; one existing observer owns sampling."""
import fcntl
import json
import math
import os
from pathlib import Path
import statistics
import tempfile
import time

ROOT = Path('/opt/quant-fabric')
GIB = 1024**3
HISTORY_NAME = 'capacity_history_v1.json'
MAX_HISTORY_BYTES, MAX_HOURS = 65536, 168
SMALL_BYTES, SMALL_INODES = 1024**2, 16


def sample(root=ROOT):
    root = Path(root)
    s = os.statvfs(root)
    largest = max((p.stat().st_size for p in (
        root/'09_configs/hermes/state.db', root/'14_ledgers/v8_canonical_core.sqlite3')
        if p.is_file()), default=0)
    return {'at': time.time(), 'device': root.stat().st_dev,
            'total_bytes': s.f_blocks*s.f_frsize, 'used_bytes': (s.f_blocks-s.f_bfree)*s.f_frsize,
            'available_bytes': s.f_bavail*s.f_frsize, 'inodes': s.f_files, 'free_inodes': s.f_favail,
            'recovery_floor_bytes': max(4*GIB, 2*largest)}


def _valid(row):
    names = ('device', 'total_bytes', 'used_bytes', 'available_bytes', 'inodes', 'free_inodes')
    return (isinstance(row, dict) and all(type(row.get(k)) is int and row[k] >= 0 for k in names)
            and type(row.get('at')) in (int, float) and math.isfinite(row['at']) and row['at'] > 0
            and row['total_bytes'] >= row['used_bytes']+row['available_bytes'] > 0
            and row['inodes'] > 0 and row['free_inodes'] <= row['inodes']
            and all(k not in row or type(row[k]) is int and row[k] >= 0
                    for k in ('peak_used_bytes', 'recovery_floor_bytes')))


def read_history(root=ROOT):
    path = Path(root)/'14_ledgers'/HISTORY_NAME
    try:
        if path.is_symlink() or path.stat().st_size > MAX_HISTORY_BYTES:
            raise ValueError('history_shape')
        with path.open('rb') as f:
            raw = f.read(MAX_HISTORY_BYTES+1)
        if len(raw) > MAX_HISTORY_BYTES:
            raise ValueError('history_size')
        value = json.loads(raw)
        rows = value['samples']
        if value.get('schema') != HISTORY_NAME or not isinstance(rows, list) or len(rows) > MAX_HOURS:
            raise ValueError('history_schema')
        if not all(_valid(row) for row in rows):
            raise ValueError('history_rows')
        return rows, 'AVAILABLE'
    except FileNotFoundError:
        return [], 'UNKNOWN_MISSING'
    except (OSError, ValueError, KeyError, TypeError):
        return [], 'UNKNOWN_UNREADABLE_OR_INVALID'


def growth(current, rows):
    unknown = {'status': 'UNKNOWN', 'sustained_bytes_per_second': None, 'forecast_72h_bytes': None}
    if not rows or any(not _valid(r) or r['at'] > current['at'] for r in rows):
        return unknown
    compatible = [r for r in rows if r['device'] == current['device']
                  and r['total_bytes'] == current['total_bytes']
                  and 0 <= current['at']-r['at'] <= MAX_HOURS*3600]
    if not compatible or current['at']-max(r['at'] for r in compatible) > 7200:
        return unknown
    hours = {}
    for row in sorted(compatible+[current], key=lambda r: r['at']):
        hours[int(row['at']//3600)] = row
    points = sorted(hours.values(), key=lambda r: r['at'])[-25:]
    rates = [(b['used_bytes']-a['used_bytes'])/(b['at']-a['at']) for a, b in zip(points, points[1:])
             if 2700 <= b['at']-a['at'] <= 5400]
    if len(rates) < 6 or points[-1]['at']-points[0]['at'] < 6*3600:
        return unknown
    # Signed hourly medians ignore an isolated deploy/release spike; never scale a 100s peak.
    rate = max(0.0, statistics.median(rates))
    return {'status': 'CALIBRATED_HOURLY_MEDIAN', 'sustained_bytes_per_second': rate,
            'forecast_72h_bytes': math.ceil(rate*72*3600), 'hour_intervals': len(rates),
            'sampled_peak_used_bytes': max(r.get('peak_used_bytes', r['used_bytes']) for r in points)}


def evaluate(current, history=(), requested_bytes=None, requested_inodes=None,
             pending_bytes=0, pending_inodes=0):
    bounds = (requested_bytes, requested_inodes, pending_bytes, pending_inodes)
    if any(v is not None and (type(v) is not int or v < 0) for v in bounds):
        raise ValueError('capacity_budget_requires_nonnegative_integer_bounds')
    if pending_bytes is None or pending_inodes is None:
        raise ValueError('pending_capacity_must_be_explicit')
    if not _valid(current):
        return {'pressure': 'UNKNOWN', 'admission_allowed': False, 'blockers': ['filesystem_unknown'],
                'existing_state_and_returns_preserved': True, 'maintenance_required': True}
    effective = current['used_bytes']+current['available_bytes']
    percent = 100*current['used_bytes']/effective
    inode_percent = 100*(current['inodes']-current['free_inodes'])/current['inodes']
    reserve = max(4*GIB, int(current.get('recovery_floor_bytes', 0)))
    inode_floor = max(100000, math.ceil(current['inodes']*.10))
    pressure = ('CRITICAL' if max(percent, inode_percent) >= 90 or current['available_bytes'] <= reserve
                or current['free_inodes'] < inode_floor else 'WARN' if max(percent, inode_percent) >= 85 else 'OK')
    trend = growth(current, list(history))
    bounded = requested_bytes is not None and requested_inodes is not None
    small = bounded and requested_bytes <= SMALL_BYTES and requested_inodes <= SMALL_INODES
    budget = requested_bytes or 0
    nodes = requested_inodes or 0
    remaining = current['available_bytes']-pending_bytes-budget
    remaining_inodes = current['free_inodes']-pending_inodes-nodes
    projected = 100*(current['used_bytes']+pending_bytes+budget)/effective
    projected_inodes = 100*(current['inodes']-remaining_inodes)/current['inodes']
    blockers = []
    if remaining < reserve:
        blockers.append('recovery_byte_reserve')
    if remaining_inodes < inode_floor:
        blockers.append('inode_reserve')
    if not bounded and (pressure != 'OK' or max(projected, projected_inodes) >= 85):
        blockers.append('unbounded_growth_at_pressure')
    if bounded and not small and (pressure == 'CRITICAL' or max(projected, projected_inodes) >= 90):
        blockers.append('new_large_work_at_critical')
    forecast = trend.get('forecast_72h_bytes')
    growth_pressure = forecast is not None and forecast > max(0, remaining-reserve)
    if not small and growth_pressure:
        blockers.append('sustained_growth_headroom')
    return {'pressure': pressure, 'admission_allowed': not blockers, 'blockers': blockers,
            'usage_percent': percent, 'inode_usage_percent': inode_percent, 'sample': current,
            'available_bytes': current['available_bytes'], 'free_inodes': current['free_inodes'],
            'recovery_floor_bytes': reserve, 'inode_floor': inode_floor, 'growth': trend,
            'requested_bytes': requested_bytes, 'requested_inodes': requested_inodes,
            'pending_bytes': pending_bytes, 'pending_inodes': pending_inodes,
            'after_budget_bytes': remaining, 'after_budget_inodes': remaining_inodes,
            'headroom_to_85_bytes': max(0, int(.85*effective-current['used_bytes'])),
            'headroom_to_90_bytes': max(0, int(.90*effective-current['used_bytes'])),
            'work_class': 'BOUNDED_SMALL' if small else 'BOUNDED_LARGE' if bounded else 'UNBOUNDED',
            'maintenance_required': pressure != 'OK' or growth_pressure,
            'existing_state_and_returns_preserved': True, 'automatic_deletion_authorized': False,
            'budget_authority': 'trusted_caller_batch_peak_not_payload_or_atomic_filesystem_quota'}


def current_policy(root=ROOT, **budget):
    history, history_status = read_history(root)
    try:
        current = sample(root)
    except OSError:
        current = {}
    result = evaluate(current, history, **budget)
    result['history_read_status'] = history_status
    return result


def record_observer_sample(root=ROOT):
    """Only the existing observer calls this; other consumers remain read-only."""
    root = Path(root)
    path = root/'14_ledgers'/HISTORY_NAME
    current = sample(root)
    if not _valid(current):
        raise ValueError('invalid_sampler_counters')
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        rows, _ = read_history(root)
        hours = {int(r['at']//3600): r for r in rows if r['device'] == current['device']
                 and r['total_bytes'] == current['total_bytes'] and 0 <= current['at']-r['at'] < MAX_HOURS*3600}
        key = int(current['at']//3600)
        current['peak_used_bytes'] = max(current['used_bytes'], hours.get(key, {}).get('peak_used_bytes', 0))
        hours[key] = current
        rows = [hours[k] for k in sorted(hours)[-MAX_HOURS:]]
        raw = (json.dumps({'schema': HISTORY_NAME, 'samples': rows}, separators=(',', ':'))+'\n').encode()
        if len(raw) > MAX_HISTORY_BYTES:
            raise ValueError('sampler_size_bound')
        fd, temporary = tempfile.mkstemp(prefix='.capacity-', dir=str(path.parent))
        try:
            with os.fdopen(fd, 'wb') as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    return evaluate(current, rows)
