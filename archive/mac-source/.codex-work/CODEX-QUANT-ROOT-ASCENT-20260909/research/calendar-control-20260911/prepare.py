"""One Owner-granted calendar control via existing publication and task owners."""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path('/opt/quant-fabric')
D = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
OUT = D / 'research/calendar-control-20260911'
NEW = 'carry-cashflow-development-20260909-v10'
OLD = 'carry-cashflow-development-20260909-v9'
DEST = ROOT / '11_packages/research_programs' / NEW
CID = NEW + '-calendar_control'
CLASS = 'QFCarryCalendarLockedLong'
TASK_ID = 'root-ascent-20260909-v10-calendar-control-001'
PROPOSAL = D / 'continuation-20260910-045339/economic-audit/next_comparison.json'
sys.dont_write_bytecode = True
sys.path[:0] = [str(D / 'research'), str(ROOT / '10_scripts')]
from deploy_api_pin_guard import host_identity, install, metadata
from build_frozen_program import freeze, publish_once
import research_program_controller as controller


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load(path, pin=None):
    assert path.resolve() == path and path.is_file()
    raw = path.read_bytes()
    if pin:
        assert sha(raw) == pin, 'identity_mismatch:' + path.name
    return json.loads(raw)


def enc(value):
    return (json.dumps(value, indent=2, sort_keys=True) + '\n').encode()


def helper():
    path = D / 'research/v7-activation-v6/enable_v7.py'
    spec = importlib.util.spec_from_file_location('existing_registration_io', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def members(spec):
    path = ROOT / '11_packages/research_artifacts' / spec['bundle_filename']
    assert sha(path.read_bytes()) == spec['bundle_sha256']
    with zipfile.ZipFile(path) as archive:
        assert len(archive.namelist()) == len(set(archive.namelist())) <= 30
        assert sum(i.file_size for i in archive.infolist()) <= 10*1024*1024
        result = {n: sha(archive.read(n)) for n in archive.namelist()
                  if n.startswith('data/') and not n.endswith('/')}
    assert len(result) == 3
    return result


def prepare():
    host = host_identity()
    proposal = load(PROPOSAL)
    assert proposal['comparison_choice'] == 'ONE_CALENDAR_LOCKED_LONG_CONTROL'
    parent = load(ROOT / ('11_packages/research_programs/' + OLD + '/program.json'),
                  '0e37032db1ae7db34088505ec7b13ab59e65677275aa869c0311dda4037be756')
    trial = parent['trials'][0]
    old_task = load(ROOT / trial['task_payload_path'], trial['task_payload_sha256'])
    old_contract = load(ROOT / trial['strategy_contract_path'], trial['strategy_contract_sha256'])
    source = old_task['params']['strategy_file_content']
    assert sha(source.encode()) == '11003a310a2d3705076f96bab7fbec38d06ad7c7ccb9a2923a73f6de13874d3d'
    stamp_path = OUT / 'design.json'
    stamp = load(stamp_path)['created_at'] if stamp_path.exists() else datetime.now(timezone.utc).isoformat()
    grant_sha = sha((OUT / 'OWNER_GRANT.txt').read_bytes())
    freeze(stamp_path, {'created_at': stamp, 'host': host, 'owner_grant_sha256': grant_sha,
                        'proposal_sha256': sha(PROPOSAL.read_bytes()), 'new_execution_allowed': 1})
    slots = proposal['proposed_arm']['allowed_entry_schedule']
    entries = [r['open_timestamp'] for r in slots]
    assert len(entries) == len(set(entries)) == 7 and entries == sorted(entries)
    signals = [x - 3600000 for x in entries]
    for r, signal in zip(slots, signals):
        assert datetime.fromisoformat(r['open_utc']).timestamp()*1000 == r['open_timestamp']
        t = datetime.fromtimestamp(signal/1000, timezone.utc)
        assert t.weekday() == 0 and t.hour == 9
    new_source = source.replace('class QFCarryDevelopmentDirectionControl(', 'class '+CLASS+'(')
    old = 'decision_time = dates.dt.dayofweek.eq(0) & dates.dt.hour.eq(9)'
    assert new_source.count(old) == 1
    new_source = new_source.replace(old, 'decision_time = dates.isin(pd.to_datetime('+repr(signals)+', unit="ms", utc=True))')
    compile(new_source, CLASS+'.py', 'exec')
    freeze(DEST / (CLASS+'.py'), new_source)
    reason = proposal['question'] + ' Exposed outcome-derived calendar; not a deployable signal or blind test.'
    contract = copy.deepcopy(old_contract)
    contract.update(candidate_id=CID, hypothesis_id=CID, research_program_id=NEW,
        strategy_class=CLASS, artifact_file=CLASS+'.py', artifact_sha256=sha(new_source.encode()),
        fresh_reason=reason, parent_lineage=OLD+'-direction_control', knowledge_cutoff=stamp,
        calendar_control={'proposal_sha256':sha(PROPOSAL.read_bytes()), 'allowed_entry_schedule':slots,
            'signal_timestamp_ms':signals, 'outcome_exposed_calendar':True,
            'missing_or_blocked_slot':proposal['proposed_arm']['missing_or_blocked_slot']})
    contract_path = DEST / (CID+'.contract.json')
    freeze(contract_path, contract)
    from deterministic_validator_metadata_artifact_producer import ensure_contracts
    from safe_task_ingestion import lookup_deterministic_validator_metadata_contract
    rows = [{'candidate_id':CID, 'contract_path':str(contract_path), 'loadable_contract':True,
             'market_type':'futures', 'execution_asset':'BNB/USDT:USDT', 'candidate_stage':'discovery',
             'stage':'GOVERNED_DEVELOPMENT_PROGRAM'}]
    ensure_contracts(rows, write=True)
    meta = lookup_deterministic_validator_metadata_contract(CID, sha(contract_path.read_bytes()))
    assert meta and meta['raw_exchange_info_sha256'] == old_task['params']['deterministic_validator_metadata']['raw_exchange_info_sha256']
    import research_artifact_revision_producer as producer
    bindings = load(ROOT / '09_configs/research_artifact_bindings_v1.json')['bindings']
    binding = copy.deepcopy(next(b for b in bindings if b['binding_id']=='n1-cross-asset-funding-price-20260831'))
    identity = copy.deepcopy(old_task['params']['research_input_artifact']['research_identity'])
    identity.update(candidate_id=CID, execution_contract_sha256=meta['execution_contract_sha256'],
        strategy_artifact_sha256=sha(new_source.encode()), strategy_contract_sha256=sha(contract_path.read_bytes()))
    binding.update(binding_id=CID, artifact_id=CID, candidate_id=CID, research_identity=identity,
        requested_window={'start_inclusive_ms':1773532800000, 'end_exclusive_ms':1782864000000,
            'research_timerange':'20260401-20260701', 'startup_history_included':True})
    binding.pop('current_run_protection', None)
    publication = publish_once(producer, binding)
    assert publication['status'] in ('PUBLISHED','UNCHANGED') and publication.get('latest')
    spec = publication['latest']
    assert members(spec) == members(old_task['params']['research_input_artifact']), 'frozen_data_changed'
    task = copy.deepcopy(old_task)
    task['task_id'] = TASK_ID
    p = task['params']
    p.update(candidate_id=CID, strategy=CLASS, strategy_class=CLASS, strategy_file_name=CLASS+'.py',
        strategy_file_content=new_source, strategy_file_sha256=sha(new_source.encode()),
        strategy_artifact_sha256=sha(new_source.encode()), strategy_artifact_id=CID,
        candidate_contract_path=str(contract_path), strategy_contract_sha256=sha(contract_path.read_bytes()),
        execution_contract_sha256=meta['execution_contract_sha256'], deterministic_validator_metadata=meta,
        research_input_artifact=spec, data_fingerprint=spec['bundle_sha256'], knowledge_cutoff=stamp,
        parameter_set={'mode':'calendar_locked_long_control', 'holding_hours':168, 'allowed_signal_timestamp_ms':signals},
        outcome_exposure={'sample':parent['sample_class'], 'reason':reason,
                          'proposal_sha256':sha(PROPOSAL.read_bytes())})
    p['cashflow_evidence_contract']['preregistered_stress']['registration_id'] = NEW
    task_path = DEST / 'calendar_control.task.json'
    freeze(task_path, task)
    program = copy.deepcopy(parent)
    program.pop('engineering_predecessors', None)
    program.pop('transport_retry_policy', None)
    program.pop('input_proof', None)
    program['comparison_controls'] = proposal['controls']
    program['input_proof'] = {'data_members':members(spec), 'proposal_sha256':sha(PROPOSAL.read_bytes())}
    program.update(program_id=NEW, created_at=stamp, selection_protocol=reason,
        success_criteria=proposal['decision_rule'], stop_conditions=proposal['stop_conditions'],
        owner_allocation={'source':str((OUT/'OWNER_GRANT.txt').relative_to(ROOT)), 'sha256':grant_sha,
                          'proposal_sha256':sha(PROPOSAL.read_bytes()), 'max_new_charged_attempts':1,
                          'automatic_retries':0, 'new_external_paid_spend':0},
        continuation_lineage={'parent_program_path':'11_packages/research_programs/'+OLD+'/program.json',
            'parent_program_sha256':sha((ROOT/('11_packages/research_programs/'+OLD+'/program.json')).read_bytes()),
            'old_attempts_charged':6, 'lineage_max_attempts':7, 'this_revision_allocation':1,
            'future_slots_unallocated':0, 'cross_program_counter_enforced_by_this_json':False,
            'requires_main_canonical_admission_budget_check':True, 'historical_result_rebased':False})
    t = program['trials'][0]
    t.update(trial_id='calendar_control', parent_lineage=OLD+'-direction_control', fresh_reason=reason,
        task_payload_path=str(task_path.relative_to(ROOT)), task_payload_sha256=sha(task_path.read_bytes()),
        strategy_contract_path=str(contract_path.relative_to(ROOT)), strategy_contract_sha256=sha(contract_path.read_bytes()))
    t['research_identity']['intervention'] = p['parameter_set']
    controller.validate_program(program, datetime.now(timezone.utc))
    assert program['budget']['max_executions'] == 1 and program['budget']['max_task_seconds'] == 1800
    freeze(DEST / 'program.json', program)
    freeze(OUT / 'freeze.json', {'task_id':TASK_ID, 'proposal_sha256':sha(PROPOSAL.read_bytes()),
        'program_sha256':sha((DEST/'program.json').read_bytes()), 'owner_grant_sha256':grant_sha,
        'data_members':members(spec), 'entry_calendar':slots, 'signal_calendar':signals,
        'source_sha256':sha(new_source.encode()), 'costs_unchanged':True, 'economic_execution':False})
    print(json.dumps({'status':'FROZEN_NOT_REGISTERED', 'path':str(DEST), 'task_id':TASK_ID}))


def register():
    host_identity()
    h = helper()
    registry_path = ROOT / '09_configs/research_programs_v1.json'
    program = load(DEST/'program.json')
    freeze_record = load(OUT/'freeze.json')
    assert sha((DEST/'program.json').read_bytes()) == freeze_record['program_sha256']
    assert sha((OUT/'OWNER_GRANT.txt').read_bytes()) == freeze_record['owner_grant_sha256']
    semantic = controller.digest(program['trials'][0]['research_identity'])
    task = controller.build_task(program, {'trial':program['trials'][0], 'research_semantic_sha256':semantic})
    from worker_dispatch_gate import evaluate_worker_dispatch, classify_task_risk
    import task_lifecycle_closure_audit as lifecycle
    with h.file_lock(Path('/run/lock/quant-fabric-research-observer.lock')), h.file_lock(ROOT/h.ADMISSION_LOCK), h.canonical_write_fence(ROOT):
        before = registry_path.read_bytes()
        registry = json.loads(before)
        if any(r['path']==str((DEST/'program.json').relative_to(ROOT)) for r in registry['programs']):
            print(json.dumps({'status':'ALREADY_REGISTERED_NO_REDISPATCH'})); return
        active = [r for r in registry['programs'] if r.get('enabled')]
        assert len(active)==1 and active[0]['path']=='11_packages/research_programs/'+OLD+'/program.json'
        selection,_ = controller.program_runtime(load(ROOT/active[0]['path']))
        assert selection['status']=='BUDGET_COMPLETE'
        history = h.canonical_rows(ROOT)
        latest, claims = {}, {}
        for r in history:
            latest[r['id']] = r
            if r.get('claim'): claims.setdefault(r['id'],set()).add(r['claim'])
        lineage = {r['id'] for r in history if r['id'].startswith('root-ascent-')
                   and classify_task_risk(r['type'],{})=='RESEARCH_EXECUTION'}
        charged = sum(max(1,len(claims.get(t,set()))) for t in lineage)
        assert charged==6 and TASK_ID not in latest and not any(r.get('semantic')==semantic for r in history)
        assert all(r['status'] in lifecycle.TERMINAL for r in latest.values()
                   if classify_task_risk(r['type'],{})=='RESEARCH_EXECUTION'), 'competing_execution'
        gate = evaluate_worker_dispatch('local-01',required_capabilities=task['required_capabilities'],
            required_version=task['require_worker_version'],require_idle=True,root=ROOT,
            task_risk_class='RESEARCH_EXECUTION',task_type=task['task_type'])
        assert gate['dispatch_eligible'] is True, 'worker_gate:'+str(gate['blockers'])
        freeze(OUT/'registry.preimage.json', before.decode())
        frozen_task = controller.build_task(program, {'trial':program['trials'][0],'research_semantic_sha256':semantic})
        try:
            controller.validate_registered_task(frozen_task)
        except ValueError as error:
            assert str(error)=='program_admission_identity'
        else:
            raise ValueError('unregistered_task_unexpectedly_admitted')
        freeze(OUT/'allocation.json', {'authority':'OWNER_EXPLICIT_ONE_ATTEMPT_GRANT',
            'owner_grant_sha256':freeze_record['owner_grant_sha256'], 'proposal_sha256':freeze_record['proposal_sha256'],
            'program_sha256':freeze_record['program_sha256'], 'task_id':TASK_ID,
            'historical_charges':charged, 'allocation':1, 'lineage_ceiling':7, 'refunds':0,
            'automatic_retries':0, 'max_task_seconds':1800, 'worker_concurrency':1,
            'model_calls':0, 'new_external_paid_spend':0, 'real_funds':False,
            'prior_tasks':sorted(lineage), 'canonical_history_sha256':sha(enc(history))})
        for r in registry['programs']:
            if r.get('enabled'):
                r.update(enabled=False, historical_economic_result_preserved=True,
                         completed_followed_by={'path':str((DEST/'program.json').relative_to(ROOT)), 'sha256':freeze_record['program_sha256']})
        registry['programs'].append({'enabled':True,'path':str((DEST/'program.json').relative_to(ROOT)),
            'sha256':freeze_record['program_sha256']})
        after = enc(registry)
        freeze(OUT/'registration-intent.json', {'before_sha256':sha(before),'after_sha256':sha(after),
            'allocation_sha256':sha((OUT/'allocation.json').read_bytes()),'enqueue':False})
        install(registry_path,after,metadata(registry_path),expected_sha256=sha(before))
        try:
            controller.validate_registered_task(frozen_task)
            freeze(OUT/'registration-receipt.json', {'status':'REGISTERED_NATIVE_OBSERVER_NO_MANUAL_ENQUEUE',
                'at':datetime.now(timezone.utc).isoformat(), 'registry_sha256':sha(after),
                'allocation_sha256':sha((OUT/'allocation.json').read_bytes()), 'worker_gate':gate,
                'task_id':TASK_ID, 'formal_acceptance':False})
        except BaseException:
            assert h.canonical_rows(ROOT)==history
            install(registry_path,before,metadata(registry_path),expected_sha256=sha(after))
            raise
    print(json.dumps({'status':'REGISTERED_NATIVE_OBSERVER_NO_MANUAL_ENQUEUE','task_id':TASK_ID}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['prepare','register'])
    args = parser.parse_args()
    (prepare if args.mode=='prepare' else register)()
