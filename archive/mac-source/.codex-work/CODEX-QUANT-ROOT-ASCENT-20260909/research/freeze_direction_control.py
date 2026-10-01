"""Freeze one outcome-disclosed directional control; no admission or task write."""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path('/opt/quant-fabric')
MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'
REPORT = ROOT / '04_reports' / MISSION
OLD = 'carry-cashflow-development-20260909-v7'
NEW = 'carry-cashflow-development-20260909-v8'
TRIAL = 'direction_control'
CID = NEW + '-' + TRIAL
CLASS = 'QFCarryDevelopmentDirectionControl'
OLD_HASH = '5a55a3629e95e11b9b714983ac9310a215d30bcf80f9a0bf139693cf3a5882bb'
RESULT = ROOT / '03_evidence/inbox/2026-09-09T16-36-12_local-01_50be4e609282_freqtrade_min_backtest_local-01_20260909T163611Z.json'
RESULT_HASH = '1d5ea8291c3248107a34900bc40219abf8b9b89435f468a6e8e03f7106a83b0c'
REASON = ('Observed v7 exposed-development short control has 7 trades: price PnL 15.2522 USDT, '
          'funding 0.333407392934745679, trading fees 0.6718919. Test directional exposure by '
          'one long-only weekly control at unchanged window, schedule, hold, stop and costs. '
          'No independent-mechanism/OOS claim; do not optimize or repeat based on outcome.')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def derive(program, task, contract, source, stamp):
    """Pure specification delta. All economic settings but side remain unchanged."""
    assert program['program_id'] == OLD and len(program['trials']) == 1
    assert task['task_id'] == 'root-ascent-20260909-v7-baseline-001'
    assert sha(source.encode()) == task['params']['strategy_file_sha256']
    assert source.count('class QFCarryDevelopmentBaseline(') == 1
    assert source.count('["enter_short", "enter_tag"]] = (1, "unconditional_weekly_short_control")') == 1
    new_source = source.replace('class QFCarryDevelopmentBaseline(', 'class ' + CLASS + '(')
    new_source = new_source.replace('["enter_short", "enter_tag"]] = (1, "unconditional_weekly_short_control")',
                                   '["enter_long", "enter_tag"]] = (1, "unconditional_weekly_long_control")')
    assert 'MODE = "baseline"' in new_source
    compile(new_source, CLASS + '.py', 'exec')
    new_contract = copy.deepcopy(contract)
    new_contract.update(candidate_id=CID, hypothesis_id=CID, research_program_id=NEW,
                        strategy_class=CLASS, artifact_file=CLASS + '.py', artifact_sha256=sha(new_source.encode()),
                        knowledge_cutoff=stamp, fresh_reason=REASON,
                        parent_lineage=OLD + '-baseline')
    new_contract['direction_control'] = {'version': 'exposed_direction_control_v1', 'side': 'long',
        'parent_side': 'short', 'parent_result_sha256': RESULT_HASH,
        'outcome_exposed_before_design': True, 'paired_round_trip_times_guaranteed': False,
        'stoploss_can_produce_different_execution_times': True}
    new_task = copy.deepcopy(task)
    new_task['task_id'] = 'root-ascent-20260909-v8-direction-control-001'
    p = new_task['params']
    p.update(candidate_id=CID, strategy=CLASS, strategy_class=CLASS, strategy_file_name=CLASS + '.py',
             strategy_file_content=new_source, strategy_file_sha256=sha(new_source.encode()),
             strategy_artifact_sha256=sha(new_source.encode()), strategy_artifact_id=CID,
             knowledge_cutoff=stamp, parameter_set={'mode': 'direction_control_long', 'holding_hours': 168},
             outcome_exposure={'sample': 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS',
                               'parent_result_sha256': RESULT_HASH, 'reason': REASON})
    p['cashflow_evidence_contract']['preregistered_stress']['registration_id'] = NEW
    new_program = copy.deepcopy(program)
    new_program.update(program_id=NEW, created_at=stamp,
        result_driven_parent={'program_id': OLD, 'program_sha256': OLD_HASH,
                              'task_id': task['task_id'], 'result_path': str(RESULT), 'result_sha256': RESULT_HASH,
                              'relationship': 'FOLLOWUP_NOT_SUPERSEDE_ECONOMIC_RESULT'},
        selection_protocol=REASON,
        success_criteria='Trade-level native cashflow reconciliation and directional attribution at identical costs; no profitability threshold.')
    new_program['continuation_lineage'].update(parent_program_path='11_packages/research_programs/' + OLD + '/program.json',
        parent_program_sha256=OLD_HASH, old_attempts_charged=4, future_slots_unallocated=1)
    trial = new_program['trials'][0]
    trial.update(trial_id=TRIAL, experiment_kind='EVALUATOR_CALIBRATION', parent_lineage=OLD + '-baseline', fresh_reason=REASON)
    trial['research_identity']['intervention'] = {'mode': 'direction_control_long', 'holding_hours': 168,
                                                'entry_side': 'long', 'parent_side': 'short'}
    return new_program, new_task, new_contract, new_source


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--recompute-sha256', required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(REPORT / 'research'), str(ROOT / '10_scripts')]
    from build_frozen_program import freeze, publish_once, digest
    from deploy_api_pin_guard import host_identity
    host = host_identity()
    parent = ROOT / '11_packages/research_programs' / OLD
    assert sha((parent / 'program.json').read_bytes()) == OLD_HASH
    assert sha(RESULT.read_bytes()) == RESULT_HASH
    recompute_path = REPORT / 'research/v7-economic-recompute/EVIDENCE.json'
    assert sha(recompute_path.read_bytes()) == args.recompute_sha256
    recompute = json.loads(recompute_path.read_bytes())
    assert recompute['checks'].startswith('PASS:') and recompute['native_identity']['task_id'] == 'root-ascent-20260909-v7-baseline-001'
    assert recompute['formal_hermes_acceptance'] is False and recompute['totals']['price_pnl'] == '15.2522'
    assert recompute['inputs']['summary']['sha256'] == RESULT_HASH
    program = json.loads((parent / 'program.json').read_bytes())
    old_trial = program['trials'][0]
    task_path = ROOT / old_trial['task_payload_path']
    contract_path = ROOT / old_trial['strategy_contract_path']
    assert sha(task_path.read_bytes()) == old_trial['task_payload_sha256']
    assert sha(contract_path.read_bytes()) == old_trial['strategy_contract_sha256']
    old_task, old_contract = json.loads(task_path.read_bytes()), json.loads(contract_path.read_bytes())
    source = (parent / old_contract['artifact_file']).read_text()
    destination = ROOT / '11_packages/research_programs' / NEW
    stamp_file = destination / 'design.json'
    stamp = json.loads(stamp_file.read_bytes())['designed_at'] if stamp_file.exists() else datetime.now(timezone.utc).isoformat()
    new_program, task, contract, source = derive(program, old_task, old_contract, source, stamp)
    if not args.apply:
        print(json.dumps({'status':'PURE_DERIVATION_PREVIEW', 'new_program':new_program, 'contract':contract,
                          'task_id':task['task_id'], 'registry_written':False, 'task_written':False}))
        return
    freeze(stamp_file, {'designed_at':stamp, 'outcome_exposed':True, 'recompute_sha256':args.recompute_sha256,
                        'host':host, 'mission':MISSION, 'program':NEW})
    freeze(destination / (CLASS + '.py'), source)
    contract_path = destination / (CID + '.contract.json')
    freeze(contract_path, contract)
    from deterministic_validator_metadata_artifact_producer import ensure_contracts
    from safe_task_ingestion import lookup_deterministic_validator_metadata_contract
    import research_artifact_revision_producer as producer
    rows = [{'candidate_id':CID, 'contract_path':str(contract_path), 'loadable_contract':True,
             'market_type':'futures', 'execution_asset':'BNB/USDT:USDT',
             'stage':'GOVERNED_DEVELOPMENT_PROGRAM', 'candidate_stage':'discovery'}]
    metadata_result = ensure_contracts(rows, write=True)
    out = REPORT / 'research/direction-control-v8'
    freeze(out / ('metadata-' + digest(metadata_result)[:12] + '.json'), metadata_result)
    metadata = lookup_deterministic_validator_metadata_contract(CID, sha(contract_path.read_bytes()))
    assert metadata, 'metadata_publication_required'
    bindings = json.loads((ROOT / '09_configs/research_artifact_bindings_v1.json').read_bytes())
    templates = [b for b in bindings['bindings'] if b['binding_id'] == 'n1-cross-asset-funding-price-20260831']
    assert len(templates) == 1
    binding = copy.deepcopy(templates[0])
    binding.update(binding_id=CID, artifact_id=CID, candidate_id=CID,
        research_identity={'candidate_id':CID, 'execution_contract_sha256':metadata['execution_contract_sha256'],
         'pair':'BNB/USDT:USDT', 'pairs':['BNB/USDT:USDT'], 'strategy_artifact_sha256':sha(source.encode()),
         'strategy_contract_sha256':sha(contract_path.read_bytes()), 'timeframe':'1h', 'timerange':'20260401-20260701'},
        requested_window={'start_inclusive_ms':1773532800000, 'end_exclusive_ms':1782864000000,
                          'research_timerange':'20260401-20260701', 'startup_history_included':True})
    binding.pop('current_run_protection', None)
    publication = publish_once(producer, binding)
    assert publication.get('status') in {'PUBLISHED','UNCHANGED'} and publication.get('latest'), 'artifact_publication_required'
    spec = publication['latest']
    # New research identity has a new envelope, but the frozen raw input bytes
    # must remain the same; publication timestamps are not market observations.
    def data_members(bundle):
        with zipfile.ZipFile(bundle) as z:
            assert len(z.infolist()) <= 30 and len(set(z.namelist())) == len(z.namelist())
            assert sum(i.file_size for i in z.infolist()) <= 10 * 1024 * 1024
            result = {n:sha(z.read(n)) for n in z.namelist() if n.startswith('data/') and not n.endswith('/')}
            assert len(result) == 3, 'exact_existing_ohlcv_mark_funding_inputs'
            return result
    old_spec = old_task['params']['research_input_artifact']
    def bundle_path(spec):
        name = spec['bundle_filename']
        assert Path(name).name == name and name.endswith('.zip'), 'plain_bundle_filename_required'
        path = ROOT / '11_packages/research_artifacts' / name
        assert path.resolve() == path and path.stat().st_size <= 10 * 1024 * 1024
        assert sha(path.read_bytes()) == spec['bundle_sha256'], 'input_bundle_hash_mismatch'
        return path
    old_bundle, new_bundle = bundle_path(old_spec), bundle_path(spec)
    assert data_members(old_bundle) == data_members(new_bundle), 'raw_input_revision_changed_control_not_comparable'
    freeze(out / ('artifact-' + digest(publication)[:12] + '.json'), publication)
    p = task['params']
    p.update(candidate_contract_path=str(contract_path), strategy_contract_sha256=sha(contract_path.read_bytes()),
             deterministic_validator_metadata=metadata, execution_contract_sha256=metadata['execution_contract_sha256'],
             research_input_artifact=spec, data_fingerprint=spec['bundle_sha256'])
    task_path = destination / (TRIAL + '.task.json')
    freeze(task_path, task)
    new_program['trials'][0].update(task_payload_path=str(task_path.relative_to(ROOT)),
        task_payload_sha256=sha(task_path.read_bytes()), strategy_contract_path=str(contract_path.relative_to(ROOT)),
        strategy_contract_sha256=sha(contract_path.read_bytes()))
    from research_program_controller import validate_program, build_task, digest as semantic_digest
    validate_program(new_program, datetime.now(timezone.utc))
    trial = new_program['trials'][0]
    built = build_task(new_program, {'trial':trial,'research_semantic_sha256':semantic_digest(trial['research_identity'])}, ROOT)
    assert built['params']['outcome_exposure']['parent_result_sha256'] == RESULT_HASH
    freeze(destination / 'program.json', new_program)
    freeze(out / 'freeze-receipt.json', {'schema':'result_driven_control_freeze_v1','mission':MISSION,
        'program':str(destination / 'program.json'), 'program_sha256':sha((destination / 'program.json').read_bytes()),
        'parent_result_sha256':RESULT_HASH, 'recompute_sha256':args.recompute_sha256,
        'raw_inputs_unchanged':data_members(old_bundle), 'new_bundle_sha256':spec['bundle_sha256'],
        'new_binding_id':CID, 'registry_changed':False, 'task_enqueued':False,
        'formal_acceptance':False, 'independent_mechanism_increment':False,
        'rollback':'Unregistered immutable publication is inert. Preserve for audit; no active owner changed.'})
    print(json.dumps({'status':'FROZEN_NOT_REGISTERED','program_sha256':sha((destination/'program.json').read_bytes()),
                      'receipt':str(out/'freeze-receipt.json'),'receipt_sha256':sha((out/'freeze-receipt.json').read_bytes())}))


if __name__ == '__main__':
    main()
