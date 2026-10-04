"""Read-only association candidate; neither resource admission nor acceptance issuer.

The caller supplies the source-pinned existing Registry. Its real contract check
and canonical projection remain mandatory. Tests double that authority boundary.
No native import, claim, reservation, signature, queue or process occurs here.
"""
import hashlib
import json
from datetime import datetime
from pathlib import Path


def require(value, reason):
    if not value:
        raise ValueError('engineering_result:' + reason)


def timestamp(value):
    t = datetime.fromisoformat(value.replace('Z', '+00:00'))
    require(t.tzinfo is not None, 'timestamp_timezone')
    return t


def checked(root, ref, prefix):
    require(type(ref) is dict and set(ref) == {'path', 'sha256'}, 'reference_shape')
    name = Path(ref['path'])
    require(not name.is_absolute() and '..' not in name.parts, 'relative_path')
    path = (root / name).resolve()
    require(path.is_relative_to((root / prefix).resolve()) and path.is_relative_to(root), 'physical_location')
    data = path.read_bytes()
    require(len(data) <= 262144 and hashlib.sha256(data).hexdigest() == ref['sha256'], 'reference_pin')
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, 'duplicate_json_key')
            result[key] = value
        return result
    value = json.loads(data, object_pairs_hook=pairs)
    require(type(value) is dict, 'object_required')
    return path, value


def associate(root, registry, request, record):
    """Return verified association metadata, never mutate a claim or issue authority.

    A future entry must call under its existing claim lock and persist via its
    original CAS. Repeated calls are read-only; there is no reserve/start path.
    """
    if record['phase'] not in ('CAPTURED_AWAITING_ACCEPTANCE', 'ACCEPTED'):
        return None
    root = Path(root).resolve()
    capture_ref = {k: record['capture_receipt'][k] for k in ('path', 'sha256')}
    _, capture = checked(root, capture_ref, '04_reports')
    e = capture['execution']
    require(e.get('origin') == 'observed_process' and e.get('reason') == 'exited'
            and type(e.get('native_exit_code')) is int and e['native_exit_code'] == 0
            and e.get('raw_complete') is True and capture.get('result_available') is True
            and record.get('native_start_observed') is True, 'capture_not_normal')
    require(all(capture['binding'].get(k) == expected for k, expected in (
        ('task_id', request['task_id']), ('source_id', request['source_id']),
        ('run_id', record['native_review_id']))), 'capture_identity')
    target = request['target_manifest']
    target_path, _ = checked(root, target, '04_reports')
    current_root = registry.root_sha256()
    expected = {
        'schema': 'quant-fabric/engineering-review-result-link/1',
        'task_id': request['task_id'], 'source_id': request['source_id'],
        'claim_id': record['claim_id'], 'native_run_id': record['native_review_id'],
        'target_manifest': target, 'capture_receipt': capture_ref,
    }
    for row in registry.refresh().get('canonical_accepted', []):
        if not (row.get('canonical_accepted') is True
                and row.get('source') == 'signed_hub_acceptance_v3'
                and row.get('manifest_sha256') == target['sha256']
                and Path(row.get('manifest_path', '')) == target_path):
            continue
        ap = Path(row.get('acceptance_evidence_path', ''))
        require(ap.is_absolute() and ap.is_relative_to(root / '15_hub_acceptance'), 'acceptance_location')
        ref = {'path': str(ap.relative_to(root)), 'sha256': row['acceptance_evidence_sha256']}
        _, sig = checked(root, ref, '15_hub_acceptance')
        require(not registry.acceptance_contract_errors(sig), 'existing_signature_contract')
        require(sig.get('manifest_sha256') == target['sha256']
                and Path(sig.get('manifest_path', '')) == target_path
                and sig.get('active_root_sha256') == row.get('active_root_sha256') == current_root
                and timestamp(sig['reviewed_at']) >= timestamp(record['claimed_at']), 'acceptance_identity')
        p2path = Path(sig['p2_snapshot_path'])
        require(p2path.is_absolute() and p2path.is_relative_to(root / '15_hub_acceptance/review_snapshots'), 'p2_location')
        _, p2 = checked(root, {'path': str(p2path.relative_to(root)), 'sha256': sig['p2_snapshot_sha256']},
                        '15_hub_acceptance/review_snapshots')
        # review_id is the acceptor's UUID. Link identity is signed via P2's hash.
        if p2.get('engineering_review_result_link') != expected:
            continue
        return {'acceptance_evidence_path': str(ap), 'acceptance_evidence_sha256': ref['sha256'],
                'canonical_review_id': sig.get('review_id'), 'native_run_id': record['native_review_id']}
    return None
