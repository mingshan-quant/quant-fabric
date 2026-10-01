"""CAS-register one reviewed followup; existing observer alone owns enqueue."""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

ROOT = Path('/opt/quant-fabric')
REPORT = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
OLD = 'carry-cashflow-development-20260909-v7'
NEW = 'carry-cashflow-development-20260909-v8'
REG = ROOT / '09_configs/research_programs_v1.json'
OLD_SHA = '5a55a3629e95e11b9b714983ac9310a215d30bcf80f9a0bf139693cf3a5882bb'
NEW_SHA = '50b2f5f18c33aa4102b7a87f35b5e48902a8f57b3fea2f6f1cd12fa5fa78caf6'
REG_SHA = 'f5d1634428845bf8b53d2e73b42234d1ab20838fc13f7cfcc53aecc05b6b1a36'
OLD_PATH = '11_packages/research_programs/' + OLD + '/program.json'
NEW_PATH = '11_packages/research_programs/' + NEW + '/program.json'
HELPER = REPORT / 'research/v7-activation-v6/enable_v7.py'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def candidate(raw):
    d = json.loads(raw)
    active = [r for r in d['programs'] if r.get('enabled')]
    assert len(active) == 1 and active[0]['path'] == OLD_PATH and active[0]['sha256'] == OLD_SHA
    assert not any(r['path'] == NEW_PATH for r in d['programs'])
    r = copy.deepcopy(d)
    for row in r['programs']:
        if row.get('enabled'):
            row.update(enabled=False, completed_followed_by={'path':NEW_PATH,'sha256':NEW_SHA},
                       historical_economic_result_preserved=True)
    r['programs'].append({'enabled':True,'path':NEW_PATH,'sha256':NEW_SHA})
    return r


def budget(rows, semantic, source, native):
    latest, histories, claims = {}, {}, {}
    for row in rows:
        tid = row['id']
        latest[tid] = row
        histories.setdefault(tid, []).append(row)
        if row.get('claim'):
            claims.setdefault(tid,set()).add(row['claim'])
    lineage = {tid for tid, rs in histories.items() if any(
        str(r.get('program') or '').startswith('carry-cashflow-development-') or
        (tid.startswith('root-ascent-') and r['type'] == 'freqtrade_min_backtest') for r in rs)}
    expected = {'root-ascent-20260909-carry-001','root-ascent-20260909-carry-001-r1',
                'root-ascent-20260909-carry-001-r1-compat1','root-ascent-20260909-v7-baseline-001'}
    assert lineage == expected, 'unreviewed_lineage_attempt_or_missing_history'
    assert latest['root-ascent-20260909-v7-baseline-001']['status'] == 'completed'
    assert all(latest[t]['status'] in native['TERMINAL'] for t in lineage)
    assert not any(r.get('semantic') == semantic or r.get('strategy_sha') == source for r in rows), 'duplicate_semantic_or_strategy'
    consumed = sum(max(1,len(claims.get(t,set()))) for t in lineage)
    assert consumed == 4 and consumed + 1 <= 6, 'lineage_attempt_budget'
    return {'attempts_charged':consumed,'ceiling':6,'allocation':1,'remaining_unallocated':1,
            'tasks':sorted(lineage),'refund':0,'task_metadata_sha256':sha(json.dumps(rows,sort_keys=True).encode())}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--apply',action='store_true')
    p.add_argument('--test-receipt-sha256',required=True)
    args = p.parse_args()
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(REPORT/'research'),str(ROOT/'10_scripts')]
    from deploy_api_pin_guard import host_identity, metadata, install, frozen, record
    host = host_identity()
    assert sha(HELPER.read_bytes()) == '32590f00fc40d9eef5127c9e081f7d769d18c4e7205d65c2a81b89a448a90566'
    spec = importlib.util.spec_from_file_location('prior_activation_io',HELPER)
    old = importlib.util.module_from_spec(spec); spec.loader.exec_module(old)
    pins = json.loads((REPORT/'research/v7-activation-pins.json').read_bytes())
    def check_pins():
        for name, digest in pins.items():
            assert sha((ROOT/'10_scripts'/name).read_bytes()) == digest, 'native_module_drift:' + name
        assert sha((ROOT/OLD_PATH).read_bytes()) == OLD_SHA
        assert sha((ROOT/NEW_PATH).read_bytes()) == NEW_SHA
        assert sha((ROOT/'06_services/cloud-hub-api/main.py').read_bytes()) == '269d37a5c7ea8e32a9f486b01cdea817ee494e7698c20c867540e1d10abd5b92'
        assert sha((ROOT/'00_root_seed/current_root_package.json').read_bytes()) == 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
    check_pins()
    test_path = REPORT/'research/direction-control-tests/TEST_RECEIPT.json'
    assert sha(test_path.read_bytes()) == args.test_receipt_sha256
    tests = json.loads(test_path.read_bytes())
    assert tests['passed'] is True and tests['tests'] >= 12
    import research_program_controller as controller
    import worker_dispatch_gate as dispatch
    import hypothesis_execution_gate as gate
    import safe_task_ingestion as ingestion
    import observer_candidate_bridge as observer
    now = datetime.now(timezone.utc)
    program = controller.validate_program(json.loads((ROOT/NEW_PATH).read_bytes()),now)
    assert len(program['trials']) == 1 and program['budget']['max_executions'] == 1 and not program.get('transport_retry_policy')
    trial = program['trials'][0]
    semantic = controller.digest(trial['research_identity'])
    task = controller.build_task(program,{'trial':trial,'research_semantic_sha256':semantic},ROOT)
    policy_path = ROOT/'10_scripts/task_lifecycle_closure_audit.py'
    native = old.policy(ROOT,sha(policy_path.read_bytes()))
    out = REPORT/'research/direction-control-v8'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    with old.file_lock(Path('/run/lock/quant-fabric-research-observer.lock')):
        before = old.read(REG,REG_SHA)
        new_registry = candidate(before)
        after = old.encoded(new_registry)
        count = budget(old.canonical_rows(ROOT),semantic,task['params']['strategy_file_sha256'],native)
        eligibility = dispatch.evaluate_worker_dispatch('local-01',required_capabilities=task['required_capabilities'],
            required_version=task['require_worker_version'],require_idle=True,root=ROOT,
            task_risk_class='RESEARCH_EXECUTION',task_type=task['task_type'])
        assert eligibility.get('dispatch_eligible') and eligibility['decision'] == 'ALLOW'
        identity = eligibility['canonical_identity']; wanted = task['params']['require_cashflow_worker_identity']
        for key, actual in [('package_hash','package_hash'),('source_hash','runtime_source_hash'),('manifest_identity_hash','manifest_identity_hash')]:
            assert identity[actual] == wanted[key]
        assert 0 <= eligibility['canonical_runtime_age_seconds'] <= 180
        # Private one-process registry view. The exact root-level min-backtest
        # consumes only its fresh artifact, never fee/OOS lineage eligibility.
        old_load, old_refresh = controller.load, gate.load_or_refresh
        controller.load = lambda path: copy.deepcopy(new_registry) if Path(path)==REG else old_load(path)
        try:
            artifacts = [r for r in gate.artifact_rows() if r.get('candidate_id')==task['params']['candidate_id'] and r.get('contract_sha256')==task['params']['strategy_contract_sha256']]
            assert len(artifacts)==1 and task['task_type']=='freqtrade_min_backtest' and not task['params'].get('baseline_lineage_id')
            gate.load_or_refresh = lambda: ({'artifacts':artifacts},{'lineages':[]})
            annotated = copy.deepcopy(task)
            assert gate.annotate_task(annotated)['status']=='PASS'
            preview = ingestion.ingest_tasks([annotated],source='observer_candidate_bridge_v2',protect_hot=True,
                dry_run=True,write_evidence=False,payload_label='direction_control_v8_preview',
                capacity_budget=observer.trusted_program_capacity_budget([annotated]))
            m = preview['manifest']
            assert not m.get('errors') and not m.get('skipped') and not m.get('canonical_transaction')
            assert [r['task_id'] for r in m.get('ingested',[])]==[task['task_id']]
            controller.validate_registered_task(task,ROOT)
        finally:
            controller.load,gate.load_or_refresh=old_load,old_refresh
        try:
            controller.validate_registered_task(task,ROOT)
        except ValueError as e:
            assert str(e)=='program_admission_identity'
        else:
            raise AssertionError('preimage_still_admits_new_control')
        out.mkdir(exist_ok=False)
        frozen(out/'registry.preimage.json',before)
        proof={'host':host,'timestamp':datetime.now(timezone.utc).isoformat(),'program_sha256':NEW_SHA,
            'before_registry_sha256':sha(before),'after_registry_sha256':sha(after),'budget':count,
            'worker_identity':identity,'pre_emit':'PASS','ingestion':'DRY_RUN_PASS','enqueue_by_builder':False,
            'rollback_behavior':'prior_registry_rejects_unregistered_new_program','formal_acceptance':False,
            'test_receipt_sha256':args.test_receipt_sha256,'module_pins':pins}
        record(out/'preview.json',proof)
        if not args.apply:
            print(json.dumps({'status':'PREVIEW_PASS','proof':str(out/'preview.json')})); return
        info=metadata(REG)
        with old.file_lock(ROOT/'14_ledgers/.research_program_admission.lock'),old.canonical_write_fence(ROOT):
            check_pins()
            assert budget(old.canonical_rows(ROOT),semantic,task['params']['strategy_file_sha256'],native)==count
            old.read(REG,REG_SHA)
            record(out/'intent.json',dict(proof,metadata=info,registry_before=str(out/'registry.preimage.json')))
            try:
                install(REG,after,info,expected_sha256=REG_SHA)
                controller.validate_registered_task(task,ROOT)
                assert REG.read_bytes()==after
                proof['status']='REGISTERED_NATIVE_OBSERVER_NO_ENQUEUE'
                record(out/'receipt.json',proof)
            except BaseException:
                if sha(REG.read_bytes())==sha(after):
                    install(REG,before,info,expected_sha256=sha(after))
                proof['status']='FAILED_REGISTRY_RESTORED' if REG.read_bytes()==before else 'FOREIGN_WRITE_PRESERVED'
                record(out/'failure.json',proof)
                raise
        print(json.dumps({'status':proof['status'],'receipt':str(out/'receipt.json'),
                          'sha256':sha((out/'receipt.json').read_bytes())}))


if __name__=='__main__':
    main()
