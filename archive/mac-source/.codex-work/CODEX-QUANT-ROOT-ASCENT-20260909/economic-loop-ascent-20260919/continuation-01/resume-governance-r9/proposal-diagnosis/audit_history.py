"""Local custody audit; output is confined to this sidecar directory."""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
C = HERE.parents[1]
FRESH = C / 'resume-governance-r9/fresh/20260920T041628901830Z'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, indent=2, allow_nan=False) + '\n').encode()


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(',', ':'), allow_nan=False).encode()


def write(name, value):
    path = HERE / name
    if HERE not in path.resolve().parents or path.is_symlink():
        raise ValueError('sidecar_output_only')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encoded(value))


def inventory():
    raws, requests, decisions, files = {}, {}, {}, []
    def add(table, task, value, ref, path, pointer):
        identity = sha(canonical(value))
        if task in table and table[task]['canonical_value_sha256'] != identity:
            raise ValueError('conflicting_archive:' + task)
        row = table.setdefault(task, {'value': value, 'declared_reference': ref,
                                     'canonical_value_sha256': identity, 'locations': []})
        row['locations'].append({'path': str(path), 'pointer': pointer})
    for path in sorted(C.glob('chain-evidence/*.json')) + sorted(C.glob('material-chain/*.json')):
        raw = path.read_bytes()
        data = json.loads(raw)
        files.append({'path': str(path), 'sha256': sha(raw), 'bytes': len(raw)})
        for group in ('evidence', 'raw'):
            for i, entry in enumerate(data.get(group, [])):
                value = entry.get('value', {})
                if value.get('task_type') != 'deepseek_harness_real_research':
                    continue
                task = value.get('task_id', '')
                if not task.startswith('economic-loop-supply-c01-20260919'):
                    continue
                ref = entry.get('reference') or {k: entry[k] for k in ('path', 'sha256', 'bytes')}
                add(raws, task, value, ref, path, '/' + group + '/' + str(i) + '/value')
        for i, row in enumerate(data.get('rounds', [])):
            request = row.get('request', {})
            task = request.get('task', {}).get('task_id')
            if task:
                add(requests, task, request, row['request_reference'], path, '/rounds/' + str(i) + '/request')
                if row.get('decision.json'):
                    decisions.setdefault(task, []).append({'container': str(path), **row['decision.json']})
        entry = data.get('request')
        if isinstance(entry, dict) and isinstance(entry.get('value'), dict):
            request = entry['value']
            task = request['task']['task_id']
            add(requests, task, request, {k: entry[k] for k in ('path', 'sha256', 'bytes')}, path, '/request/value')
            if data.get('decision'):
                decisions.setdefault(task, []).append({'container': str(path), **data['decision']})
    if set(raws) != set(requests) or len(raws) != 6:
        raise ValueError('expected_six_actual_c01_requests_and_raws')
    return raws, requests, decisions, files


def main():
    raws, requests, decisions, files = inventory()
    summaries = []
    for task in sorted(raws):
        raw, req = raws[task], requests[task]
        value, request = raw['value'], req['value']
        q = request['task']['params']
        artifact = value['research_artifact']
        run = artifact.get('run', {})
        proof = run.get('profile_proof', {})
        policy_path = FRESH / '11_packages/research_supply' / task.rsplit('-idea-', 1)[0] / 'policy.json'
        policy_bytes = policy_path.read_bytes()
        policy = json.loads(policy_bytes)
        if sha(canonical(policy)) != request['policy_sha256']:
            raise ValueError('policy_digest_mismatch:' + task)
        if sha(encoded(request)) != req['declared_reference']['sha256']:
            raise ValueError('request_serialization_hash_mismatch:' + task)
        worker_input = {'task_id': task, **{k: q[k] for k in
                        ('research_request', 'input_artifact', 'freqtrade_reference', 'challenge_nonce')}}
        worker_bytes = json.dumps(worker_input, ensure_ascii=False, indent=2).replace('\n', '\r\n').encode()
        if sha(worker_bytes) != artifact['input_request_sha256']:
            raise ValueError('actual_windows_input_hash_mismatch:' + task)
        if q['input_artifact'] != value['input_artifact']:
            raise ValueError('input_artifact_mismatch:' + task)
        model = value.get('model_response', {})
        if model != artifact.get('parsed_response', {}):
            raise ValueError('model_extraction_disagreement:' + task)
        observations = q['input_artifact']['observations']
        material = [x for x in observations if x.get('kind') == 'frozen_material_projection']
        summary = {
            'task_id': task, 'worker_version': request['task']['require_worker_version'],
            'request_reference': req['declared_reference'], 'raw_reference': raw['declared_reference'],
            'raw_value_digest_kind': 'canonical_extraction_not_original_hub_bytes',
            'raw_canonical_sha256': raw['canonical_value_sha256'],
            'raw_locations': raw['locations'], 'request_locations': req['locations'],
            'request_bytes_reconstructed': True, 'windows_input_sha256': sha(worker_bytes),
            'policy_path': str(policy_path), 'policy_file_sha256': sha(policy_bytes),
            'structured_model_present': bool(model), 'abstain': model.get('abstain'),
            'failure_code': artifact.get('failure_code') or proof.get('failure'),
            'model_requests': proof.get('model_requests', 0 if artifact.get('model_process_started') is False else None),
            'duration_ms': run.get('duration_ms'), 'timeout': run.get('timeout'),
            'model_stdout_chars': run.get('stdout_chars'), 'model_stdout_sha256': run.get('stdout_sha256'),
            'recorded_usage': value.get('usage', {}),
            'wire_policy': proof.get('wire_policy'), 'completion_policy': proof.get('completion_policy'),
            'previous_proposal_count': len(request['context'].get('previous_proposals', [])),
            'visible_observation_kinds': [x.get('kind') for x in observations],
            'visible_ohlcv_rows': len(material[0]['projection']['ohlcv']['rows']) if material else 0,
            'literal_omission_markers': q['research_request'].count('omitted_text_ref'),
            'model_output_characters': len(run.get('stdout_tail', '')) if model else 0,
            'historical_decisions': [{'container': x['container'], 'path': x.get('path'),
                                      'sha256': x.get('sha256'), 'status': x.get('value', {}).get('status')}
                                     for x in decisions.get(task, [])],
        }
        fixture = {'classification': 'DERIVED_ARCHIVAL_EXTRACTION_NOT_A_NEW_REQUEST',
                   'request': request, 'raw': value, 'policy': policy, 'custody': summary}
        relative = 'fixtures/' + task + '.json'
        write(relative, fixture)
        summary['extraction_path'] = str(HERE / relative)
        summary['extraction_sha256'] = sha((HERE / relative).read_bytes())
        summaries.append(summary)
    result = {'schema': 'c01_local_causal_inventory_v1', 'role': 'BUILDER_NOT_ACCEPTOR',
              'read_scope': 'all archived chain-evidence and material-chain snapshots; deduplicated actual research tasks',
              'actual_requests': len(summaries), 'actual_model_calls': sum(x['model_requests'] for x in summaries),
              'archive_files': files, 'attempts': summaries,
              'unknowns': ['original Windows session JSONL files not independently read',
                           'original Hub raw byte hashes remain declared custody references',
                           'server-side model identity not proved', 'why literal zero was chosen not observable'],
              'new_model_calls': 0, 'new_economic_executions': 0, 'acceptance': False}
    write('HISTORY.json', result)
    print(json.dumps({'actual_requests': result['actual_requests'], 'actual_model_calls': result['actual_model_calls'],
                      'attempts': [{k: x[k] for k in ('task_id', 'failure_code', 'abstain', 'visible_ohlcv_rows',
                                                   'previous_proposal_count')} for x in summaries]}, indent=2))


if __name__ == '__main__':
    main()
