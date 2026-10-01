"""Offline post-custody replay of Main's authenticated original capsule.

The three custody reads below are replaced only by their retained, hash-bound
Main outputs. This is not a fresh Hub authentication or a new economic run.
"""
import base64
import copy
import json
from pathlib import Path
from unittest.mock import patch

from test_recovered_consumer import HERE, N, consumer, custody, native, cashflow, controller


def main():
    source = N / 'native-export-recovery'
    authentication_path = source / 'authenticated-recovered.json'
    authentication = json.loads(authentication_path.read_bytes())
    request_path = source / 'custody-probe-085643.json'
    request = json.loads(request_path.read_bytes())['request']
    original_path = N / 'native-recovery-original-custody.json'
    rows = json.loads(original_path.read_bytes())['rows']
    task = dict(request['original_task'], status=request['hub_result']['status'])
    index = next(row['body'] for row in rows if row['ledger'].endswith('/evidence_index.jsonl')
                 and row['body'].get('content_sha256') == request['hub_evidence']['sha256'])
    index = dict(index, kernel_commit_seq=request['hub_evidence']['commit_seq'])
    original_raw = base64.b64decode(request['original_evidence_base64'], validate=True)
    if native.sha(original_raw) != '85248ced79b860ab9341da34c397b4354caab011ba81a2af3de513be221e9ba1':
        raise ValueError('original_pin')
    evidence = json.loads(original_raw)
    capsule_path = source / 'received' / (
        '2026-09-20T06-05-51_local-01_0fb8e305d224_native_source_recovery_'
        'ff522adcfddab51f75e9462b44b0e9c1889b53c4f54723153f74075471609b90.zip')
    capsule = capsule_path.read_bytes()
    if native.sha(capsule) != authentication['capsule_sha256'] or native.sha(capsule) != \
            'ff522adcfddab51f75e9462b44b0e9c1889b53c4f54723153f74075471609b90':
        raise ValueError('capsule_pin')
    _, parts = native.read_capsule(capsule)
    if native.sha(parts['stats.json']) != '15a12675c1ffb735d7e3c071bfaa3d35a5877bdf84fc29ec6094fdb321bc4f34':
        raise ValueError('stats_pin')
    program_path = N / ('version-binding-correction/preimage/11_packages/research_supply/'
        'economic-loop-c01-governed-r9-child-01/requests/001/materialized/11_packages/research_programs/'
        'economic-loop-c01-governed-r9-child-01-run-01/program.json')
    program = json.loads(program_path.read_bytes())
    publication_dir = N / ('version-binding-correction/preimage/11_packages/research_supply/'
        'economic-loop-c01-governed-r9-child-01/requests/001')
    package_path = publication_dir/'materialized/package-manifest.json'
    supply_request_path = publication_dir/'request.json'
    intent_path = publication_dir/'publication-intent.json'
    intent = json.loads(intent_path.read_bytes())
    # Exact existing publisher transform, verified against BOTH frozen bindings.
    program.update(enabled=True, registered=True,
        supply_request_task_id=json.loads(supply_request_path.read_bytes())['task']['task_id'],
        package_manifest_sha256=native.sha(package_path.read_bytes()))
    encoded = (json.dumps(program, ensure_ascii=True, sort_keys=True, indent=2)+'\n').encode()
    if native.sha(encoded) != intent['program']['sha256'] or consumer.digest(program) != task['params']['research_program_sha256']:
        raise ValueError('reconstructed_published_program_pin')
    root = Path('/opt/quant-fabric')
    rid = custody.task_id_for(request)
    args = (root, task['task_id'], index['content_sha256'])
    def request_read(*actual):
        if actual != args:
            raise ValueError('unexpected_custody_read')
        value = copy.deepcopy(request)
        value['operation'] = 'inventory'
        return value
    def history_read(*actual):
        if actual != (root, rid):
            raise ValueError('unexpected_history_read')
        return [(str(root/'14_ledgers/tasks.jsonl'), {'status': 'success'})]
    def recovered_read(*actual):
        if actual != args:
            raise ValueError('unexpected_recovered_read')
        return capsule, copy.deepcopy(authentication['body']), copy.deepcopy(authentication['index'])
    before = {str(p): native.sha(p.read_bytes()) for p in (
        authentication_path, request_path, original_path, capsule_path, program_path,
        package_path, supply_request_path, intent_path)}
    with patch.object(custody, 'request_for', request_read), patch.object(custody, 'history', history_read), \
            patch.object(custody, 'recovered_sources', recovered_read):
        cash, reference = consumer.recovered_outcome(program, task, index, evidence, root)
        tasks = [dict(row['body'], _v8_commit_seq=row['commit']) for row in rows
                 if row['ledger'].endswith('/tasks.jsonl') and row['body'].get('task_id') == task['task_id']]
        original_file = root/'03_evidence/inbox'/index['stored_as']
        def resolve_read(name, inbox):
            if name != index['stored_as'] or inbox != root/'03_evidence/inbox':
                raise ValueError('unexpected_controller_path')
            return original_file
        def load_read(path):
            if path != original_file:
                raise ValueError('unexpected_controller_load')
            return copy.deepcopy(evidence)
        def hash_read(path):
            if path != original_file:
                raise ValueError('unexpected_controller_hash')
            return native.sha(original_raw)
        with patch.object(controller, 'canonical_program_rows', return_value=(tasks, [index])), \
                patch.object(controller, 'resolve', resolve_read), patch.object(controller, 'load', load_read), \
                patch.object(controller, 'file_sha', hash_read):
            selection, runtime_refs = controller.program_runtime(program, root)
        if len(runtime_refs) != 1 or runtime_refs[task['params']['research_program_trial_id']] != reference:
            raise ValueError('actual_runtime_projection_mismatch')
    if any(native.sha(Path(p).read_bytes()) != digest for p, digest in before.items()):
        raise ValueError('input_mutation')
    result = dict(passed=True, classification='OFFLINE_ACTUAL_POST_CUSTODY_PROJECTION_NOT_NEW_HUB_AUTHENTICATION',
        custody_authority='Main authenticated-recovered.json; read-only API outputs substituted locally',
        inputs=[dict(path=p, sha256=digest) for p, digest in before.items()],
        parser_version=cashflow.IMPLEMENTATION_VERSION,
        parser_sha256=native.sha(Path(cashflow.__file__).read_bytes()),
        consumer_sha256=native.sha((HERE/'normal_run_recovered_consumer.py').read_bytes()),
        capsule_sha256=native.sha(capsule), stats_sha256=native.sha(parts['stats.json']),
        cashflow_status=cash['status'], count=cash['count'], cashflow_sha256=cash['canonical_sha256'],
        native_checks=reference['native_execution_conformance']['report']['checks'],
        program_runtime_selection=selection, program_runtime_references=runtime_refs,
        program_reconstruction={'scope':'exact existing publisher transform from frozen inputs',
            'published_file_sha256':native.sha(encoded), 'task_bound_canonical_sha256':consumer.digest(program)},
        reference=reference, original_status_preserved=evidence['result_status'],
        economic_runs=0, production_changes=0, acceptance=False)
    target = HERE/'actual-projection.json'
    target.write_text(json.dumps(result, sort_keys=True, indent=2)+'\n')
    print(json.dumps({k: result[k] for k in ('passed', 'parser_version', 'cashflow_status', 'count',
                     'cashflow_sha256', 'native_checks', 'original_status_preserved')}, indent=2))


if __name__ == '__main__':
    main()
