"""Only synthetic roots under this directory; never run the real operator entry."""
import ast
import contextlib
from datetime import datetime, timezone, timedelta
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys

OWN = Path(__file__).resolve().parent
MISSION = OWN.parents[2]
SOURCE = MISSION/'research/close_failed_update106.py'
PIN = 'c101b45fd97db575542bb65e135e2696db69b599c2bfbb74381379618402eb00'
SNAP = OWN.parent/'frozen-c453360f'
RUN = OWN/'run-3'
RUN.mkdir(exist_ok=False)
raw = SOURCE.read_bytes()
assert hashlib.sha256(raw).hexdigest() == PIN
snapshot = OWN/'close_failed_update106.py'
if snapshot.exists():
    assert snapshot.read_bytes()==raw
else:
    with snapshot.open('xb') as handle:
        handle.write(raw)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name,path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


k = load('independent_kernel',SNAP/'v8_canonical_kernel.py')
m = load('independent_helper',SNAP/'maintenance_stage_failure_close.py')
tree = ast.parse((OWN.parent/'probe.py').read_text())
names = {'canonical','digest','when','identities','history','submit','fixture'}
selected = [node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name in names]
assert {node.name for node in selected} == names
rows = []


class TestOS:
    # Bundled macOS Python lacks xattr APIs; only the empty-xattr fixture is
    # substituted. Production Linux metadata preservation is not tested here.
    @staticmethod
    def listxattr(path):
        return []

    def __getattr__(self,name):
        return getattr(os,name)


for scenario in ('normal','result_before_callback','postcommit_projection_error','source_drift_before_install','failure_status_read_error'):
    root = (RUN/scenario).resolve()
    assert root.is_relative_to(OWN.resolve())
    root.mkdir()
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
    # Pure local fixture setup. No host metadata call is allowed in these tests.
    wrapper.host_proof = lambda: {'SYNTHETIC_ONLY':True,'production_identity_verified':False}
    fixture_ns = dict(k=k,m=m,copy=copy,json=json,hashlib=hashlib,
        NOW=datetime.now(timezone.utc),timedelta=timedelta,TID=wrapper.TASK)
    exec(compile(ast.Module(body=selected,type_ignores=[]),'independent_fixture','exec'),fixture_ns)
    seed_submit = fixture_ns['submit']
    def seed(root,command,ledger,row):
        if ledger == 'evidence_index.jsonl':
            row = dict(row,stored_as='synthetic-stage-failed.json')
        return seed_submit(root,command,ledger,row)
    fixture_ns['submit'] = seed
    history, evidence, auth, runtime = fixture_ns['fixture'](root)
    evidence_dir = root/'03_evidence/inbox'
    evidence_dir.mkdir(parents=True)
    (evidence_dir/'synthetic-stage-failed.json').write_bytes(evidence)
    (root/'14_ledgers/latest_node_state.json').write_text(json.dumps({'workers':{'local-01':runtime}}))
    before = [(r['commit_seq'],r['projection_json']) for r in history]
    normal_loader = wrapper.load_module
    def loader(name,path):
        module = normal_loader(name,path)
        if name != 'maintenance_conditional_kernel':
            return module
        if scenario == 'result_before_callback':
            submit_command = module.submit_command
            def result_then_submit(*args,**kwargs):
                seed_submit(root,'synthetic-late-result','results.jsonl',
                    dict(task_id=wrapper.TASK,status='failed',claim_id='synthetic-old-claim'))
                return submit_command(*args,**kwargs)
            module.submit_command = result_then_submit
        if scenario in ('postcommit_projection_error','failure_status_read_error'):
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
    if scenario == 'source_drift_before_install':
        restore_probe = wrapper.restored_kernel_probe
        def probe_then_drift(*args):
            result = restore_probe(*args)
            wrapper.KERNEL.write_bytes((SNAP/'base/v8_canonical_kernel.py').read_bytes()+b'\n# SYNTHETIC_OTHER_WRITER\n')
            return result
        wrapper.restored_kernel_probe = probe_then_drift
    error = None
    with contextlib.redirect_stdout(io.StringIO()):
        try:
            wrapper.apply()
        except Exception as exc:
            error = type(exc).__name__+':'+str(exc)
    after = fixture_ns['history'](root)
    assert before == [(r['commit_seq'],r['projection_json']) for r in after[:len(before)]]
    closed = [r for r in after if r['row'].get('maintenance_closure')]
    results = [r for r in after if r['ledger']=='results.jsonl']
    operations = [p for p in (wrapper.D/'research').glob('maintenance-close106-*') if p.is_dir()]
    assert len(operations) == 1
    operation = operations[0]
    current_sha = wrapper.sha(wrapper.KERNEL.read_bytes())
    detail = dict(scenario=scenario,error=error,closure_count=len(closed),result_count=len(results),
                  kernel_sha256=current_sha,prior_history_unchanged=True)
    if scenario == 'failure_status_read_error':
        assert error and 'SYNTHETIC_DB_STATUS_UNAVAILABLE' in error
        detail.update(met=current_sha==wrapper.BASE,
            failure_receipt_present=(operation/'FAILURE.json').exists(),
            expected='restore exact original kernel even if post-error canonical status is unavailable',
            observed='status-query exception bypasses restoration and failure receipt')
        rows.append(detail)
        print(json.dumps(detail),flush=True)
        continue
    if scenario == 'normal':
        assert error is None and len(closed)==1 and not results and current_sha==wrapper.NEW, detail
        receipt = json.loads((operation/'RECEIPT.json').read_text())
        assert receipt['status']=='MAINTENANCE_LIFECYCLE_COMMITTED_WAITING_REAL_RELEASE'
    else:
        assert error
        receipt = json.loads((operation/'FAILURE.json').read_text())
        if scenario == 'source_drift_before_install':
            assert not closed and not results and b'SYNTHETIC_OTHER_WRITER' in wrapper.KERNEL.read_bytes()
            assert not receipt['code_restored']
        else:
            assert current_sha==wrapper.BASE and receipt['code_restored']
            assert receipt['restored_behavior']['status']=='PASS'
        if scenario == 'result_before_callback':
            assert 'result_already_exists' in error and not closed and len(results)==1
        if scenario == 'postcommit_projection_error':
            assert 'v8_projection_failed' in error and len(closed)==1 and not results
            assert receipt['rollback_does_not_undo_canonical_history']
            detail['limitation']='APPLY_FAILED can coexist with a committed closure; query canonical journal before further action'
    detail.update(met=True,receipt_status=receipt['status'])
    if scenario == 'postcommit_projection_error':
        assert receipt['canonical_command_after_failure']
        detail['canonical_command_after_failure']=receipt['canonical_command_after_failure']
    rows.append(detail)
    print(json.dumps(detail),flush=True)

assert hashlib.sha256(SOURCE.read_bytes()).hexdigest()==PIN
result = dict(wrapper_sha256=PIN,groups_met=sum(row['met'] for row in rows),groups_total=5,
    no_production_calls=True,host_proof_stubbed=True,real_raw_read=False,
    linux_xattr_not_tested=True,empty_xattr_fixture_stub=True,
    source_unchanged=True,formal_acceptance=False,results=rows)
with (OWN/'RESULTS.json').open('x') as handle:
    json.dump(result,handle,indent=2,sort_keys=True)
