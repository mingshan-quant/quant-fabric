"""Two affected-only independent probes; all writes use local synthetic roots."""
import ast
import contextlib
import copy
from datetime import datetime, timezone, timedelta
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path

OWN = Path(__file__).resolve().parent
PRIOR = OWN.parent/'wrapper-review'
SNAP = OWN.parent/'frozen-c453360f'
SOURCE = OWN.parents[2]/'research/close_failed_update106.py'
PIN = '640883600cad9b57be734ab394fed8dd92ffaa60736eb9c05819991dc9649b67'
raw = SOURCE.read_bytes()
assert hashlib.sha256(raw).hexdigest() == PIN
with (OWN/'close_failed_update106.py').open('xb') as handle:
    handle.write(raw)
assert hashlib.sha256((PRIOR/'FINAL_RECEIPT.json').read_bytes()).hexdigest() == '94162969c8206d6e8bb9dceb3b1bc9c2bc827a19c751e261c32502188edab6d4'


def load(name,path):
    spec = importlib.util.spec_from_file_location(name,path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestOS:
    @staticmethod
    def listxattr(path):
        return []

    def __getattr__(self,name):
        return getattr(os,name)


k = load('independent_kernel',SNAP/'v8_canonical_kernel.py')
m = load('independent_helper',SNAP/'maintenance_stage_failure_close.py')
tree = ast.parse((OWN.parent/'probe.py').read_text())
names = {'canonical','digest','when','identities','history','submit','fixture'}
functions = [node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name in names]
assert {node.name for node in functions} == names
results = []

for scenario in ('failure_status_read_error','postcommit_projection_error'):
    root = (OWN/scenario).resolve()
    assert root.is_relative_to(OWN.resolve())
    root.mkdir(exist_ok=False)
    wrapper = load('independent_wrapper_'+scenario,OWN/'close_failed_update106.py')
    wrapper.os = TestOS()
    wrapper.ROOT = root
    wrapper.D = root/'04_reports/SYNTHETIC-ONLY'
    wrapper.CANDIDATE = wrapper.D/'research/maintenance-close-candidate'
    wrapper.KERNEL = root/'10_scripts/v8_canonical_kernel.py'
    wrapper.CANDIDATE.mkdir(parents=True)
    wrapper.KERNEL.parent.mkdir()
    wrapper.KERNEL.write_bytes((SNAP/'base/v8_canonical_kernel.py').read_bytes())
    for name in ('v8_canonical_kernel.py','maintenance_stage_failure_close.py'):
        (wrapper.CANDIDATE/name).write_bytes((SNAP/name).read_bytes())
    wrapper.host_proof = lambda:{'SYNTHETIC_ONLY':True,'production_identity_verified':False}
    fixture_ns = dict(k=k,m=m,copy=copy,json=json,hashlib=hashlib,
        NOW=datetime.now(timezone.utc),timedelta=timedelta,TID=wrapper.TASK)
    exec(compile(ast.Module(body=functions,type_ignores=[]),'prior_independent_fixture','exec'),fixture_ns)
    seed_submit = fixture_ns['submit']
    def seed(root,command,ledger,row):
        if ledger == 'evidence_index.jsonl':
            row = dict(row,stored_as='synthetic-stage-failed.json')
        return seed_submit(root,command,ledger,row)
    fixture_ns['submit'] = seed
    history,evidence,auth,runtime = fixture_ns['fixture'](root)
    evidence_dir = root/'03_evidence/inbox'
    evidence_dir.mkdir(parents=True)
    (evidence_dir/'synthetic-stage-failed.json').write_bytes(evidence)
    (root/'14_ledgers/latest_node_state.json').write_text(json.dumps({'workers':{'local-01':runtime}}))
    original_rows = [(r['commit_seq'],r['projection_json']) for r in history]
    normal_loader = wrapper.load_module
    def loader(name,path):
        module = normal_loader(name,path)
        if name == 'maintenance_conditional_kernel':
            def fail(*_):
                raise OSError('SYNTHETIC_POSTCOMMIT_PROJECTION_FAILURE')
            module._append_projection = fail
        return module
    wrapper.load_module = loader
    if scenario == 'failure_status_read_error':
        normal_connection = wrapper.connection
        opened = [0]
        def connection():
            opened[0] += 1
            if opened[0] > 1:
                raise OSError('SYNTHETIC_DB_STATUS_UNAVAILABLE')
            return normal_connection()
        wrapper.connection = connection
    error = None
    with contextlib.redirect_stdout(io.StringIO()):
        try:
            wrapper.apply()
        except Exception as exc:
            error = type(exc).__name__+':'+str(exc)
    assert error and error.startswith('RuntimeError:v8_projection_failed:'), error
    after = fixture_ns['history'](root)
    assert original_rows == [(r['commit_seq'],r['projection_json']) for r in after[:len(history)]]
    closed = [r for r in after if r['row'].get('maintenance_closure')]
    assert len(closed)==1 and all(r['ledger']!='results.jsonl' for r in after)
    assert wrapper.sha(wrapper.KERNEL.read_bytes())==wrapper.BASE
    operations = list((wrapper.D/'research').glob('maintenance-close106-*'))
    assert len(operations)==1
    receipt = json.loads((operations[0]/'FAILURE.json').read_text())
    assert receipt['error_class']=='RuntimeError'
    assert receipt['code_restored'] and receipt['restored_behavior']['status']=='PASS'
    assert receipt['restore_error_class'] is None
    assert receipt['rollback_does_not_undo_canonical_history']
    if scenario == 'failure_status_read_error':
        assert receipt['canonical_command_after_failure']=='UNKNOWN'
        assert receipt['canonical_status_error_class']=='OSError'
    else:
        assert receipt['canonical_command_after_failure'][0]==closed[0]['commit_seq']
        assert receipt['canonical_status_error_class'] is None
    result = dict(scenario=scenario,met=True,original_exception_preserved=True,
        failure_receipt_present=True,canonical_command_after_failure=receipt['canonical_command_after_failure'],
        canonical_status_error_class=receipt['canonical_status_error_class'],
        kernel_restored_sha256=wrapper.BASE,restored_behavior='PASS',
        closure_count=1,worker_result_count=0,original_history_unchanged=True)
    results.append(result)
    print(json.dumps(result),flush=True)

assert SOURCE.read_bytes()==raw, 'source drift during affected-only retest'
assert hashlib.sha256((PRIOR/'FINAL_RECEIPT.json').read_bytes()).hexdigest() == '94162969c8206d6e8bb9dceb3b1bc9c2bc827a19c751e261c32502188edab6d4'
summary = dict(schema_version='independent_operator_p1_affected_retest_v1',
    finished_at=datetime.now(timezone.utc).isoformat(),reviewed_source_sha256=PIN,
    predecessor_sha256='f28e1cc08d7378fd273ed506468a6d5682e1bb88741abe55382c0ced90887373',
    p1_status='CLOSED_FOR_REPRODUCED_STATUS_QUERY_FAILURE',groups_met=2,groups_total=2,
    source_unchanged=True,previous_seal_preserved=True,no_new_high_risk_scope_findings=True,
    no_production_calls=True,host_proof_stubbed=True,empty_xattr_fixture_stub=True,
    linux_xattrs_not_tested=True,real_raw_read=False,formal_acceptance=False,
    results=results)
with (OWN/'RESULTS.json').open('x') as handle:
    json.dump(summary,handle,indent=2,sort_keys=True)
