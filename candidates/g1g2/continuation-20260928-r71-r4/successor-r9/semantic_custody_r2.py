"""Append typed custody for one native correction, never authorize resources."""
import copy
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = 'hermes_appended_semantic_correction_v1'
SUPERSEDES = 'c6ed5ffe2b34e51579e4fd6a450c5bd4677bf75231bedaee1803e745ed995af0'


def strict_json(raw):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError('duplicate_json_key:' + key)
            value[key] = item
        return value

    def nonfinite(value):
        raise ValueError('nonfinite:' + value)

    return json.loads(raw, object_pairs_hook=unique, parse_constant=nonfinite)


def projection(result, receipt):
    execution = receipt['execution']
    if not (execution['raw_complete'] is True and
            type(execution['native_exit_code']) is int and execution['native_exit_code'] == 0 and
            type(result['exit_code']) is int and result['exit_code'] == 0 and
            result['session_id'] == receipt['session_id']):
        raise ValueError('native_not_complete_or_identity_mismatch')
    obj = strict_json(result['text'])
    required = {'schema', 'supersedes', 'findings', 'corrected_preconditions',
                'allocation_effect', 'resource_gap', 'receiver', 'next_action',
                'economic_delta', 'not_engineering_acceptance'}
    if not isinstance(obj, dict) or not required <= obj.keys() or obj['schema'] != SCHEMA:
        raise ValueError('unexpected_native_schema')
    if obj['not_engineering_acceptance'] is not True or SUPERSEDES not in json.dumps(obj['supersedes']):
        raise ValueError('acceptance_or_supersede_boundary')
    delta = obj['economic_delta']
    if isinstance(delta, dict):
        if set(delta) != {'value', 'basis', 'not_pnl'} or not all(
                isinstance(delta[k], str) and delta[k] for k in ('basis', 'not_pnl')):
            raise ValueError('unexpected_delta_object')
        value = delta['value']
    else:
        value = delta
    if type(value) is not int or value != 0:
        raise ValueError('unexpected_economic_delta')
    return {'native_schema': obj['schema'], 'economic_evidence_delta': value,
            'native_correction': copy.deepcopy(obj),
            'resource_registration': False, 'engineering_acceptance': False,
            'registry_acceptance': False, 'economic_execution_authorized': False,
            'accounting_scope_note': 'Native zero-model wording does not erase this governance call; '
                                     'raw provider usage is recorded separately from research tickets.',
            'native_usage': result.get('tokens'),
            'native_duration_ms': result.get('duration_ms')}


def main(directory):
    directory = Path(directory).resolve()
    old = strict_json((directory / 'receiving.json').read_bytes())
    sources = old['sources']
    for source in sources:
        path = (directory / source['member']).resolve()
        if not path.is_relative_to(directory):
            raise ValueError('source_path_escape')
        raw = path.read_bytes()
        if len(raw) != source['bytes'] or hashlib.sha256(raw).hexdigest() != source['sha256']:
            raise ValueError('source_integrity_mismatch')
    result_sources = [s for s in sources if s['member'].endswith('/result.jsonl')]
    receipt_sources = [s for s in sources if s['member'].endswith('/receipt.json')]
    if len(result_sources) != 1 or len(receipt_sources) != 1:
        raise ValueError('ambiguous_native_identity')
    result_source, receipt_source = result_sources[0], receipt_sources[0]
    result = strict_json((directory / result_source['member']).read_bytes())
    receipt = strict_json((directory / receipt_source['member']).read_bytes())
    if receipt['result_slice']['sha256'] != result_source['sha256']:
        raise ValueError('result_receipt_mismatch')
    parsed = projection(result, receipt)
    record = {'schema': 'native_semantic_correction_custody_v2',
              'received_at_utc': datetime.now(timezone.utc).isoformat(),
              'receiver': 'CODEX_MAIN_INTEGRATOR',
              'scope': 'same-contract semantic repair intake; not approval or production gate',
              'native_session_id': result['session_id'],
              'source_result': result_source, 'source_receipt': receipt_source,
              'supersedes_only_receiver_parse_failure': {
                  'path': 'receiving.json',
                  'sha256': hashlib.sha256((directory / 'receiving.json').read_bytes()).hexdigest()},
              'projection': parsed}
    output = directory / 'semantic-receiving-r2.json'
    if output.exists():
        prior = strict_json(output.read_bytes())
        if any(prior[k] != record[k] for k in record if k != 'received_at_utc'):
            raise ValueError('conflicting_receipt_replay')
        print(json.dumps({'status': 'already_received', 'path': str(output)}))
        return
    with output.open('x', encoding='utf-8') as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2)
    print(json.dumps({'status': 'custody_received_not_accepted', 'path': str(output),
                      'sha256': hashlib.sha256(output.read_bytes()).hexdigest()}))


if __name__ == '__main__':
    import sys
    main(sys.argv[1])
