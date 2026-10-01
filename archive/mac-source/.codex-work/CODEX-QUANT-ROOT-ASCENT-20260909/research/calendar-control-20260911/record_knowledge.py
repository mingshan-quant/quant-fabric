"""Record this one-shot settlement in the existing knowledge index, not Acceptance."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

M = 'CODEX-QUANT-ROOT-ASCENT-20260909'
H = Path('/opt/quant-fabric/04_reports') / M
D = H / 'research/calendar-control-20260911'
K = H / 'knowledge-closure-20260911-calendar-control'
sys.path[:0] = [str(D.parent), '/opt/quant-fabric/10_scripts']
from deploy_api_pin_guard import host_identity, install, metadata, sha
from build_frozen_program import freeze

host = host_identity()
K.mkdir(exist_ok=True)
source = (D / 'OWNER_GRANT.txt').read_bytes()
if not (K / 'source.txt').exists():
    with (K / 'source.txt').open('xb') as f:
        f.write(source)
assert (K / 'source.txt').read_bytes() == source
receipt_path = K / 'receipt.json'
if not receipt_path.exists():
    settlement = json.loads((D / 'settlement.json').read_bytes())
    assert settlement['remaining'] == 0 and settlement['automatic_retry'] is False
    evidence_names = ['OWNER_GRANT.txt', 'design.json', 'freeze.json', 'allocation.json',
                      'registration-receipt.json', 'builder-checks.json', 'settlement.json',
                      'settlement-intent.json', 'observation-20260910T163907Z.json']
    refs = [{'path': str((D / name).relative_to(H)),
             'sha256': sha((D / name).read_bytes())} for name in evidence_names]
    freeze(receipt_path, {
        'mission': M, 'receipt_kind': 'ONE_SHOT_ALLOCATION_SETTLEMENT_NOT_ACCEPTANCE',
        'recorded_at': datetime.now(timezone.utc).isoformat(), 'host': host,
        'owner_source_sha256': sha(source), 'allocation_effective': True,
        'settlement': settlement, 'evidence': refs,
        'worker_execution_truth': 'Hub granted a claim; Windows receipt, engine start and result are unproven. Heartbeat is not execution proof.',
        'research_judgment': 'No result exists to evaluate calendar attribution. Not zero-trade, not economic Reject, not independent Evidence.',
        'knowledge': {'source_saved': True, 'session_upload': 'NOT_YET_RECORDED',
                      'unattended_publication': 'CHECK_EXISTING_CONSUMER_SEPARATELY',
                      'mac_mirror': 'CHECK_EXISTING_PULL_READBACK_SEPARATELY'},
        'hermes_native_approval': 'STOPPED_NO_NEW_SESSION',
        'research_retry': 'NOT_AUTHORIZED', 'canonical_acceptance': False})
index_path = H / 'knowledge/delivery-checkpoint.json'
raw = index_path.read_bytes()
index = json.loads(raw)
assert index['schema'] == 'mission-knowledge-index/v1' and index['mission'] == M
roles = [('source_record', K / 'source.txt'), ('coordination', receipt_path)]
if (K / 'cloud-custody.json').exists():
    roles.append(('google_upload', K / 'cloud-custody.json'))
for role, path in roles:
    entry = {'role': role, 'path': str(path.relative_to(H)), 'sha256': sha(path.read_bytes()),
             'recorded_at': json.loads((path if role == 'google_upload' else receipt_path).read_bytes())['recorded_at']}
    index['entries'] = [e for e in index['entries'] if e['role'] != role] + [entry]
updated = (json.dumps(index, indent=2, sort_keys=True) + '\n').encode()
if raw != updated:
    pre = K / 'index.preimage.json'
    if not pre.exists():
        with pre.open('xb') as f:
            f.write(raw)
    install(index_path, updated, metadata(index_path), expected_sha256=sha(raw))
print(json.dumps({'receipt_path': str(receipt_path), 'receipt_sha256': sha(receipt_path.read_bytes()),
                  'index_sha256': sha(index_path.read_bytes())}))
