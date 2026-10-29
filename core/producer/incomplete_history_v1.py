"""One pinned Hub result snapshot, never a complete trial-history importer.

No scheduler, credentials, network, transport signing, or production write.
Only Main's separately reviewed maintenance/one-shot caller may install this
data-only capsule. It does not activate history_runtime's complete inventory.
"""
import base64
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import re
import os

HEX = re.compile(r'[0-9a-f]{64}')
ROOT_SCOPE = 'freeze/incomplete_history/R282'
PINS = {
    'ORIGINAL_HISTORY.json': (8034904, '31c8b63d39f6a7695c42c9e4faf26eda91393c70311672bbd59cd1b6c851cbaf'),
    'HISTORY_SEED.json': (1668332, '1ab6c255fce4728eae94f8dcb62469f5896d41bd3d326a014967c3f1a73f2020'),
    'VERIFICATION_RECEIPT.json': (1165, 'c3da21161a866a4998d24979b5d6bc4f13891879a8d36efefec25703fd980611'),
}
OLD_PUBLIC_KEYS = {'local-01-qfthin': '75607c604ad5b866e0a0bb035b05f08fe2d6c81727d646c5a21319d414a5bd26'}
UNKNOWN = 'UNKNOWN_NOT_RESET'


def digest(raw): return hashlib.sha256(raw).hexdigest()
def canonical(value): return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def need(ok, reason):
    if not ok: raise ValueError(reason)


def pairs(items):
    result = {}
    for key, value in items:
        need(key not in result, 'history_duplicate_json_key'); result[key] = value
    return result


def safe(root, name):
    root = Path(root).resolve(); path = root / name
    need(path.resolve().is_relative_to(root), 'history_capsule_path')
    current = path
    while current != root:
        need(not current.is_symlink(), 'history_capsule_symlink'); current = current.parent
    return path


def exact(path, size, pin):
    need(not path.is_symlink() and path.is_file() and path.stat().st_size == size, 'history_original_size')
    raw = path.read_bytes(); need(digest(raw) == pin, 'history_original_sha256'); return raw


def json_value(raw): return json.loads(raw, object_pairs_hook=pairs, parse_constant=lambda _: need(False, 'history_nonfinite'))


def utc(value):
    need(type(value) is str, 'history_original_time')
    try: stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError: raise ValueError('history_original_time') from None
    need(stamp.tzinfo is not None and stamp.utcoffset() == timedelta(0), 'history_original_time'); return stamp


def checked(directory):
    """Check exact already-signature-verified originals and every seed relation.

    The fixed verification-receipt and original-JSON SHA pins are the local
    provenance boundary. This does not reassert signature verification for an
    arbitrary caller-supplied snapshot or infer its old-machine completeness.
    """
    raw = {name: exact(safe(directory, name), *pin) for name, pin in PINS.items()}
    original, seed, verification = [json_value(raw[name]) for name in ('ORIGINAL_HISTORY.json', 'HISTORY_SEED.json', 'VERIFICATION_RECEIPT.json')]
    need(original['schema'] == 'qf.r53.hub-readonly-history.v1' and dict(original['public_producer_keys']) == OLD_PUBLIC_KEYS, 'history_source_scope')
    need(seed['schema'] == 'qf.r53.incomplete-history-seed.v1' and seed['source_sha256'] == digest(raw['ORIGINAL_HISTORY.json']), 'history_seed_source')
    need(seed['old_total_trial_base'] == seed['old_failure_base'] == UNKNOWN
         and seed['unknown_repeats'] == 'RETEST_OR_UNKNOWN_NEVER_FIRST_DISCOVERY', 'history_unknown_base_must_not_reset')
    need(verification['results'] == verification['transports'] == verification['all_signatures_verified'] == 3363
         and verification['complete_old_eight_category_state'] is False and verification['production_or_state_import_performed'] is False,
         'history_verification_scope')
    rows = original['tables']['research_results_v1']['rows']
    need(len(rows) == len(seed['entries']) == 3363, 'history_result_count')
    expected, identities, receipts = [], {}, set()
    for producer, body_hash, receipt, blob, first in rows:
        need(producer in OLD_PUBLIC_KEYS and HEX.fullmatch(body_hash), 'history_result_author')
        body = base64.b64decode(blob['blob_b64'], validate=True)
        need(len(body) == blob['bytes'] and digest(body) == blob['sha256'] == body_hash, 'history_result_body')
        value = json_value(body); utc(first)
        need(canonical(value) == body and receipt == 'research-result-' + digest(canonical([producer, body_hash])), 'history_original_receipt')
        identity = [value[k] for k in ('candidate_sha256', 'input_sha256', 'evaluation_sha256')]
        need(all(type(v) is str and HEX.fullmatch(v) for v in identity) and tuple(identity) not in identities and receipt not in receipts,
             'history_duplicate_semantic_or_receipt')
        entry = {'producer': producer, 'receipt': receipt, 'digest': body_hash, 'first_received_at': first,
                 'identity': identity, 'original_decision': value['original_decision']}
        expected.append(entry); identities[tuple(identity)] = entry; receipts.add(receipt)
    need(seed['entries'] == expected, 'history_seed_exact_original_relation')
    return identities, seed, original['observed_utc'], verification


def exclusive(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists(): need(path.read_bytes() == raw, 'history_capsule_replay_conflict'); return
    with path.open('xb') as stream: stream.write(raw); stream.flush(); os.fsync(stream.fileno())


def install_verified_capsule(root, source_directory):
    """Create only immutable data references in the caller's isolated root."""
    identities, seed, source_at, verified = checked(Path(source_directory))
    target = safe(root, ROOT_SCOPE)
    for name, pin in PINS.items(): exclusive(safe(target, name), exact(safe(source_directory, name), *pin))
    public = canonical(OLD_PUBLIC_KEYS) + b'\n'; exclusive(safe(target, 'OLD_PUBLIC_KEYS.json'), public)
    capsule = {'schema': 'qf.r53.verified-incomplete-hub-history-capsule.v1', 'scope': 'HUB_RESULT_HISTORY_ONLY',
        'files': {name: {'bytes': pin[0], 'sha256': pin[1]} for name, pin in PINS.items()},
        'old_public_keys_file': {'bytes': len(public), 'sha256': digest(public)},
        'source_at': source_at, 'known_verified_result_documents': len(identities), 'known_verified_transport_envelopes': 3363,
        'old_total_trial_base': UNKNOWN, 'old_failure_base': UNKNOWN, 'complete_old_eight_category_state': False,
        'new_first_discoveries_from_import': 0, 'production_or_state_import_performed': False}
    exclusive(safe(target, 'CAPSULE.json'), canonical(capsule) + b'\n')
    return load(root)


class KnownRetest(ValueError):
    def __init__(self, record): self.record = record; super().__init__('known_retest_no_blind_recompute')


class Snapshot:
    def __init__(self, identities, capsule): self.identities, self.capsule = identities, capsule
    def classify(self, identity):
        need(type(identity) in (tuple, list) and len(identity) == 3
             and all(type(value) is str and HEX.fullmatch(value) for value in identity), 'history_query_semantic_identity')
        prior = self.identities.get(tuple(identity))
        return {'classification': 'RETEST' if prior else 'UNKNOWN', 'semantic_identity': list(identity),
            'old_original': dict(prior) if prior else None, 'first_discovery_countable': False,
            'known_result_documents': len(self.identities), 'old_total_trial_base': UNKNOWN, 'old_failure_base': UNKNOWN,
            'complete_old_eight_category_state': False}
    def require_unseen_for_execution(self, identity):
        record = self.classify(identity)
        if record['classification'] == 'RETEST': raise KnownRetest(record)
        return record


def load(root):
    target = safe(root, ROOT_SCOPE); path = safe(target, 'CAPSULE.json')
    need(path.is_file() and not path.is_symlink() and path.stat().st_size <= 8192, 'history_capsule_missing_or_bound')
    capsule = json_value(path.read_bytes())
    need(set(capsule) == {'schema', 'scope', 'files', 'old_public_keys_file', 'source_at',
        'known_verified_result_documents', 'known_verified_transport_envelopes', 'old_total_trial_base',
        'old_failure_base', 'complete_old_eight_category_state', 'new_first_discoveries_from_import',
        'production_or_state_import_performed'} and capsule['schema'] == 'qf.r53.verified-incomplete-hub-history-capsule.v1'
        and capsule['scope'] == 'HUB_RESULT_HISTORY_ONLY' and capsule['production_or_state_import_performed'] is False,
        'history_capsule_schema')
    identities, seed, source_at, verification = checked(target)
    public = exact(safe(target, 'OLD_PUBLIC_KEYS.json'), capsule['old_public_keys_file']['bytes'], capsule['old_public_keys_file']['sha256'])
    need(json_value(public) == OLD_PUBLIC_KEYS and capsule['files'] == {n: {'bytes': p[0], 'sha256': p[1]} for n, p in PINS.items()}, 'history_capsule_pins')
    need(capsule['old_total_trial_base'] == capsule['old_failure_base'] == UNKNOWN
         and capsule['source_at'] == source_at
         and capsule['known_verified_result_documents'] == capsule['known_verified_transport_envelopes'] == 3363
         and capsule['new_first_discoveries_from_import'] == 0 and capsule['complete_old_eight_category_state'] is False,
         'history_capsule_scope')
    return Snapshot(identities, capsule)


def job_identity(job):
    """Exactly result_delivery.queue's existing three-field identity."""
    return [job['candidate_hash'], digest(canonical(job['data_sha256'])), job['evaluation_sha256']]


def enabled_snapshot(root):
    path = safe(root, 'freeze/incomplete_history_policy.json')
    if not path.exists(): return None
    need(os.environ.get('QF_LOCAL_RESEARCH_ONLY') == '1', 'history_seed_local_stage_only')
    need(safe(root, 'freeze/native_input_bootstrap.json').is_file(), 'history_seed_native_btc_stage_only')
    need(path.stat().st_size <= 2048 and json_value(path.read_bytes()) == {
        'schema_version': 1, 'scope': 'HUB_R282_RESULT_HISTORY_ONLY', 'enabled': True}, 'history_seed_policy')
    return load(root)


def _record_path(root, identity):
    return safe(root, 'records/incomplete_history_retests/' + digest(canonical(identity)) + '.json')


def remember_candidate(root, snapshot, key, binding, evaluation_sha256, row, continuing_plan_id=None):
    """Durable no-execution fact, before any new job or attempt reservation."""
    import supply_core as S
    import historical_research_v1 as Research
    identity = [key, digest(canonical(binding['data_sha256'])), evaluation_sha256]
    classification = snapshot.classify(identity)
    if classification['classification'] != 'RETEST': return False
    need(key == S.digest(binding) and S.semantic_hash(S.render(row, 'FrozenIdentity')) == binding['strategy_semantic_sha256'],
         'history_retest_frozen_candidate_binding')
    path = _record_path(root, identity)
    existing = list(path.parent.glob('*.json'))
    need(len(existing) <= 4096 and (path.exists() or len(existing) < 4096), 'history_retest_record_capacity')
    value = {'schema': 'qf.r53.known-retest-reference.v1', 'semantic_identity': identity,
        'classification': 'RETEST', 'old_original': classification['old_original'],
        'candidate_binding': binding, 'frozen_row': row,
        'mechanism_semantic_sha256': Research.mechanism_semantic_hash(S.render(row, 'FrozenIdentity')),
        'continuing_plan_id': continuing_plan_id, 'first_discovery_countable': False,
        'research_executed': False, 'old_total_trial_base': UNKNOWN, 'old_failure_base': UNKNOWN}
    raw = canonical(value) + b'\n'; need(len(raw) <= 4096, 'history_retest_record_bound')
    if path.exists():
        prior = json_value(path.read_bytes())
        need({k: v for k, v in prior.items() if k != 'continuing_plan_id'} ==
             {k: v for k, v in value.items() if k != 'continuing_plan_id'}, 'history_retest_reference_conflict')
        return True  # Keep the first immutable lineage reference; no repeated effects.
    S.exclusive(path, raw)
    return True


def verified_retests(root, snapshot):
    import supply_core as S
    import historical_research_v1 as Research
    directory = safe(root, 'records/incomplete_history_retests')
    paths = sorted(directory.glob('*.json')); need(len(paths) <= 4096, 'history_retest_record_capacity')
    out = []
    for path in paths:
        need(not path.is_symlink() and path.stat().st_size <= 4096, 'history_retest_record_bound')
        value = json_value(path.read_bytes()); identity = value['semantic_identity']; record = snapshot.classify(identity)
        need(value['schema'] == 'qf.r53.known-retest-reference.v1' and value['classification'] == 'RETEST'
             and value['old_original'] == record['old_original'] and record['classification'] == 'RETEST'
             and path == _record_path(root, identity) and value['research_executed'] is False
             and value['first_discovery_countable'] is False and value['old_total_trial_base'] == value['old_failure_base'] == UNKNOWN,
             'history_retest_reference_changed')
        binding = value['candidate_binding']; row = value['frozen_row']
        need(S.digest(binding) == identity[0] and digest(canonical(binding['data_sha256'])) == identity[1]
             and S.semantic_hash(S.render(row, 'FrozenIdentity')) == binding['strategy_semantic_sha256']
             and Research.mechanism_semantic_hash(S.render(row, 'FrozenIdentity')) == value['mechanism_semantic_sha256'],
             'history_retest_frozen_candidate_binding')
        out.append(value)
    return out


def seen_retests(root, snapshot):
    import historical_research_v1 as Research
    return {Research.candidate_identity_key(Research.PAIRS[0], value['mechanism_semantic_sha256'])
            for value in verified_retests(root, snapshot)}


def terminal_retests(root, snapshot, basis):
    import historical_research_v1 as Research
    return {Research.candidate_identity_key(Research.PAIRS[0], value['mechanism_semantic_sha256'])
        for value in verified_retests(root, snapshot)
        if value['semantic_identity'][1:] == [digest(canonical(basis['data_sha256'])), basis['evaluation_sha256']]
        and value['candidate_binding']['stage'] == 'IS'
        and value['candidate_binding']['timerange'] == basis['timerange']}


def settle_pending(root):
    """The original Loop's startup reconciliation; never touches active/upload jobs."""
    snapshot = enabled_snapshot(root)
    if snapshot is None: return 0
    import supply_core as S
    count = 0
    with S.lock(Path(root) / 'state/.core-write.lock'):
        state = S.state_locked(root); S._finish_intent(root, state)
        for job in state['supply']['jobs']:
            if job['status'] != 'RESERVED' or job.get('attempt_id'):
                continue  # Unknown running attempts/uploads keep their original recovery path.
            classification = snapshot.classify(job_identity(job))
            if classification['classification'] != 'RETEST': continue
            need(not safe(root, 'items/' + job['item'] + '/result.json').exists(), 'history_retest_existing_result_requires_reconciliation')
            need(re.fullmatch(r'B[0-9]+', job['batch_id']) is not None, 'history_retest_batch_identity')
            batch = S.load(safe(root, 'freeze/batch' + job['batch_id'][1:] + '.json'))
            candidates = [c for c in batch['candidates'] if c['candidate_hash'] == job['candidate_hash']]
            need(len(candidates) == 1, 'history_retest_frozen_candidate_missing')
            candidate = candidates[0]
            need(candidate['strategy_sha256'] == job['strategy_sha256']
                 and candidate['binding']['data_sha256'] == job['data_sha256'], 'history_retest_job_binding')
            remember_candidate(root, snapshot, job['candidate_hash'], candidate['binding'], job['evaluation_sha256'],
                               candidate['frozen_row'], job.get('continuing_plan_id'))
            job.update(status='HISTORY_RETEST', historical_dedup='RETEST', first_discovery_countable=False,
                old_original=classification['old_original'], history_retest_ref=str(_record_path(root, job_identity(job)).relative_to(Path(root).resolve())))
            count += 1
        state['incomplete_history'] = {'scope': 'HUB_RESULT_HISTORY_ONLY', 'known_result_documents': len(snapshot.identities),
            'old_total_trial_base': UNKNOWN, 'old_failure_base': UNKNOWN,
            'DSR_PBO': 'NOT_VALID_WITH_INCOMPLETE_OLD_TRIAL_BASE', 'new_first_discoveries': 0,
            'retest_references': len(verified_retests(root, snapshot))}
        S.save_state(root, state)
    return count
