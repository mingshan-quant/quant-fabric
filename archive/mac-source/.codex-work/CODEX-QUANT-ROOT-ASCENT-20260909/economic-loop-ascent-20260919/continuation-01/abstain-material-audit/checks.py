"""Read-only local reproductions. No model, dispatch, file writes or backtest."""
import ast
import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
C = Path(__file__).resolve().parent.parent
B = C.parent


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def main():
    packet = C / 'chain-evidence/20260920T014635921094Z.json'
    assert sha(packet.read_bytes()) == '59bbe7abede4fb10f6dd4d55c09e0a5bfb49e293f9a5c56c35fc8477cbeb5a0e'
    data = json.loads(packet.read_bytes())
    round_ = next(x for x in data['rounds'] if 'repair4' in x['request_reference']['path'])
    request = round_['request']
    q = request['task']['params']
    raw_ref = next(x for x in data['evidence'] if x['reference']['sha256'] ==
                   '0d6047ff897a26b80d79fc723906f3391a800a491c717ee3ecdedb4f97f94c67')
    raw = raw_ref['value']
    artifact = raw['research_artifact']
    contract_path = C / 'grammar-r6/revision-01/candidate/research_development_supply_contract.py'
    assert sha(contract_path.read_bytes()) == '11130514fca4971fb3c7371354320557279f9786ff7aade657e3e5f1c8d48a1f'
    contract = module(contract_path, 'audit_supply_contract')
    assert sha(contract.encoded(request)) == round_['request_reference']['sha256']
    assert q['input_artifact'] == raw['input_artifact']
    worker_input = {
        'task_id': request['task']['task_id'], 'research_request': q['research_request'],
        'input_artifact': q['input_artifact'], 'freqtrade_reference': q['freqtrade_reference'],
        'challenge_nonce': q['challenge_nonce'],
    }
    # The actual Windows Path.write_text uses CRLF, unlike this Mac replay.
    input_bytes = json.dumps(worker_input, ensure_ascii=False, indent=2).replace('\n', '\r\n').encode()
    assert sha(input_bytes) == artifact['input_request_sha256']
    helper = C / 'worker-publication/targets/v130/stage-v130/deepseek_harness_canary.py'
    assert sha(helper.read_bytes()) == '095abae0334a3be5690023143c20dddbfaf967f0a53bfec0f339ab3cca9828a8'
    fn = next(n for n in ast.parse(helper.read_bytes()).body
              if isinstance(n, ast.FunctionDef) and n.name == 'real_research')
    rhs = next(n.value for n in fn.body if isinstance(n, ast.Assign)
               and any(isinstance(t, ast.Name) and t.id == 'prompt' for t in n.targets))

    def prompt(value):
        return eval(compile(ast.Expression(rhs), '<pinned-helper-prompt-expression>', 'eval'), {
            '__builtins__': {}, 'json': json, 'request': q, 'artifact': value,
            'observations': value['observations'], 'research_request': q['research_request'].strip(),
            'nonce': q['challenge_nonce'], 'request_sha': artifact['input_request_sha256'],
        })

    original = prompt(q['input_artifact'])
    assert sha(original.encode()) == artifact['prompt_sha256'] == artifact['transport_prompt_sha256']
    projection = q['research_request'].split(
        'If essential context is omitted, abstain with a specific limitation. ', 1)[1]
    projected = json.loads(projection)
    assert 'omitted_text_ref' not in projection
    assert projected['development_results'] == request['context']['development_results']
    assert projected['feedback_projection']['full_context_sha256'] == contract.digest(request['context'])
    template_path = C / 'supply-inputs/template.json'
    assert sha(template_path.read_bytes()) == '4b464dd735aaa217ab22335aaafff401e421d1f719aa6a749d57302c0d9aeb06'
    template = json.loads(template_path.read_bytes())
    bundle = B / 'research-input/correction-r1/package' / template['market_input']['path']
    assert sha(bundle.read_bytes()) == template['market_input']['sha256']
    manifest = json.loads(bundle.with_suffix('.json').read_bytes())
    components = []
    with zipfile.ZipFile(bundle) as z:
        assert z.read('manifest.json') == bundle.with_suffix('.json').read_bytes()
        for component in manifest['components']:
            payload = z.read(component['artifact_path'])
            assert sha(payload) == component['sha256']
            rows = json.loads(payload)
            timestamps = [r[0] for r in rows]
            assert len(timestamps) == len(set(timestamps))
            assert all(b - a == component['expected_cadence_ms'] for a, b in zip(timestamps, timestamps[1:]))
            assert timestamps[0] == component['coverage']['start_inclusive_ms']
            assert timestamps[-1] + component['expected_cadence_ms'] == component['coverage']['end_exclusive_ms']
            components.append({'component': component['component'], 'sha256': sha(payload),
                               'rows': len(rows), 'cadence_ms': component['expected_cadence_ms'],
                               'first_ms': timestamps[0], 'last_ms': timestamps[-1]})
            if component['component'] == 'ohlcv':
                candles = rows
    assert components[0]['sha256'] == q['input_artifact']['observations'][0]['source_sha256']

    def must_not_validate(_):
        raise AssertionError('ABSTAIN must not validate/materialize its accompanying draft')

    abstain = contract.normalize_proposal(artifact['parsed_response'], prior_keys=set(), validate_dsl=must_not_validate)
    assert abstain['abstain'] is True
    rounds = [{'sequence': 1, 'decision': {'status': 'HONEST_ABSTAIN', 'reopen_if': abstain['reopen_if']}}]
    policy = json.loads((C / 'supply-inputs/policy.json').read_bytes())
    policy['budget']['max_proposals'] = 2
    now = datetime(2026, 9, 20, 2, 0, tzinfo=timezone.utc)
    old = contract.decision(policy, rounds, 'PROGRAM_COMPLETE', now)
    assert old['status'] == 'WAIT_MATERIAL_INPUT_OR_GOVERNANCE'
    revised_policy = copy.deepcopy(policy)
    revised_policy['template']['sha256'] = 'f' * 64
    # In-memory policy mutation is a control-flow diagnostic, not a valid new input.
    assert contract.decision(revised_policy, rounds, 'PROGRAM_COMPLETE', now) == old
    assert contract.decision(policy, rounds, 'PROGRAM_COMPLETE', now) == old

    sizes = []
    original_quote = len(subprocess.list2cmdline([original]).encode('utf-16-le')) // 2
    for n in (48, 241):
        value = copy.deepcopy(q['input_artifact'])
        value['observations'].append({
            'kind': 'size_analysis_only_not_a_prepared_request',
            'selector': 'last_n_contiguous_bars_of_already_exposed_frozen_member',
            'n': n, 'source_sha256': components[0]['sha256'],
            'columns': ['timestamp_ms', 'open', 'high', 'low', 'close', 'volume'],
            'rows': candles[-n:], 'not_whole_history': True, 'no_protected_outcomes': True,
        })
        proposed_prompt = prompt(value)
        quote = len(subprocess.list2cmdline([proposed_prompt]).encode('utf-16-le')) // 2
        units = artifact['prompt_transport']['argv_utf16_units'] + quote - original_quote
        chars = len(q['research_request']) + len(json.dumps(value, separators=(',', ':')))
        assert chars > 6200 and units < 30000
        sizes.append({'rows': n, 'combined_chars': chars, 'same_path_estimated_argv_utf16': units,
                      'first_ms': candles[-n][0], 'last_ms': candles[-1][0]})
    output = {
        'classification': 'MODEL_FREE_DIAGNOSTIC_NOT_FORMAL_ACCEPTANCE',
        'packet_sha256': sha(packet.read_bytes()), 'raw_reference': raw_ref['reference'],
        'checks': {
            'request_exact_bytes': True, 'windows_crlf_input_exact_bytes': True,
            'full_prompt_hash_match': True, 'parent_development_feedback_preserved': True,
            'omitted_text_ref_count': 0, 'market_member_hash_and_grid_checks': True,
            'abstain_preempts_draft': True, 'replay_wait_stable': True,
            'changed_template_pointer_alone_does_not_reopen': True,
        },
        'input_sha256': sha(input_bytes), 'prompt_sha256': sha(original.encode()),
        'full_prompt_chars': len(original), 'current_combined_chars': len(q['research_request']) + len(json.dumps(q['input_artifact'], separators=(',', ':'))),
        'actual_argv_utf16': artifact['prompt_transport']['argv_utf16_units'],
        'worker_argv_limit': artifact['prompt_transport']['argv_utf16_limit'],
        'components': components, 'counterfactual_sizes_not_published': sizes,
        'new_model_calls': 0, 'new_economic_runs': 0, 'production_writes': 0,
        'scope_caveat': 'Input visibility and transport capacity do not prove a valuable proposal or economic advantage.',
    }
    print(json.dumps(output, sort_keys=True, indent=2))


if __name__ == '__main__':
    main()
