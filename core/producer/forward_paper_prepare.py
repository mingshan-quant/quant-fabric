"""Unsigned prepare from explicit originals/model_selection or native registry.
Selection: experiment_id/origin_trial_record_id/as_of/identifier/models.
Each pair: export_path/model_version/native_paths/source_paths. Native bytes are
hashed, never unpickled. Rolling eligibility does not qualify one checkpoint.
Commission observations are caller-supplied existing renderer projections.
An optional execution_commission_path is a current venue original, separate
from the historical comparison's commission_path; it never grants a TTL.
No signer, ledger/outbox write or publication. Caller rechecks before publish.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import base64, copy, gzip, json, os, re, shutil, sqlite3, tempfile
from pathlib import Path
import supply_core as S
from producer import forward_paper_eligibility as E, freqai_frozen_strategy as G, freqai_research as F

PATHS = ('ledger_path','registration_path','start_path','end_path','public_sources_path',
         'commission_path','risk_path','equity_history_path','price_path','funding_history_path')


def _raw(path):
    p=Path(path).absolute()
    if p.name==E.FROZEN_PRICE_FILE:
        _,_,raw=E.price_original(p)
        return p,raw
    E._need(p.resolve()==p and p.is_file(),'prepare_original_path')
    return p,p.read_bytes()


def _verified(path, refs):
    p,raw=_raw(path);expected=[r for r in refs if r.get('path')==str(p)]
    E._need(expected,'prepare_unanalysed_source')
    for r in expected:
        b=raw.splitlines(keepends=True)[r['line']-1]if 'line'in r else raw
        E._need(S.digest(b)==r['sha256']and len(b)==r['bytes'],'prepare_analysis_source_changed')
    return p,raw


def _commission_rates(raw):
    return F._commission_rates(raw, _need=E._need)


def _commission_document(raw):
    return F._commission_document(raw, _need=E._need)


def _commission_utc(value):
    return F._commission_utc(value, _need=E._need)


def execution_commission_projection(raw, template, *, producer, account_scope, reader_source_commit, at):
    """Shared portable projection; preserve the prepare API and MissingOriginal errors."""
    return F.execution_commission_projection(raw, template, producer=producer,
        account_scope=account_scope, reader_source_commit=reader_source_commit, at=at, _need=E._need)


def _execution_commission(path, observations, pairs, at):
    """Verify current execution costs without rewriting historical cost inputs.

    The caller supplies validity; raw GET originals supply observation times
    and rates. Ordinary limit orders do not prove maker fills, so use the
    observed worst fee. These rates are estimates, never filled commissions.
    """
    p,raw=_raw(path);fee_sha=S.digest(raw);rates,observed=_commission_rates(raw)
    E._need(type(observations)is dict and set(observations)==set(pairs),'explicit_commission_projection_required')
    for pair in pairs:
        cost=observations[pair]['60']
        E._need(cost['complete']is True and cost['source_ref'].rsplit('#',1)[-1]==fee_sha
            and E._time(cost['observed_at'])==observed[pair]
            and observed[pair]<=E._time(at)<E._time(cost['valid_until']),'prepare_execution_commission_projection')
        for side in('long','short'):
            E._need(all(E._number(cost[side][k])==rates[pair]for k in('entry_fee_rate','exit_fee_rate')),
                'prepare_execution_commission_rate')
    return p,raw


def runtime_commission_policy(raw, validity, producer):
    """Explicit new-package policy; caller retains the original packet/ref."""
    doc=_commission_document(raw)
    E._need(doc['producer_id']==producer,'prepare_runtime_commission_producer')
    return dict(schema_version=1,mode='ROOT_CURRENT_V1',producer_id=producer,
        account_scope=doc['account_scope'],reader_source_commit=doc['reader_source_commit'],
        model_valid_until=validity)


def _snapshot(account, analysis):
    p=Path(account['active_db_path']).absolute()
    E._need(account['source_kind']=='ACTIVE_NATIVE_SQLITE'and p.resolve()==p and p.is_file(),'prepare_active_db')
    refs=[r for r in analysis['source_refs']if r.get('path')==str(p)and r.get('source_kind')=='ACTIVE_NATIVE_SQLITE']
    E._need(len(refs)==1 and E._time(refs[0]['as_of'])==E._time(analysis['as_of']),'prepare_db_analysis_ref')
    with closing(sqlite3.connect(p.as_uri()+'?mode=ro',uri=True))as db:
        db.row_factory=sqlite3.Row;db.execute('PRAGMA query_only=ON')
        version=db.execute('PRAGMA data_version').fetchone()[0];db.execute('BEGIN')
        writer=E._verified_capture_writer(db, refs[0].get('forward_capture_writer'))
        logical=E._logical(*E._table_rows(db),writer)
        E._need(logical==refs[0]['logical_sha256'],'prepare_db_changed')
        raw=db.serialize();db.execute('ROLLBACK')
        E._need(db.execute('PRAGMA data_version').fetchone()[0]==version,'prepare_db_changed')
    return p,raw,logical


def _native_selection(selection, analysis_path):
    """Read the declared native registry, never select by directory age/name."""
    if type(selection)is not dict or 'registry_path'not in selection:
        return selection,{}
    p,raw=_raw(selection['registry_path']);registry=json.loads(raw);originals={str(p):raw}
    config_path,config_raw=_raw(selection['configuration_path']);config=json.loads(config_raw)
    originals[str(config_path)]=config_raw
    analysis=json.loads(_raw(analysis_path)[1]);pairs=selection['pairs']
    E._need(type(pairs)is list and pairs and len(pairs)==len(set(pairs)),'prepare_selected_pairs')
    models={}
    for pair in pairs:
        chosen=registry[pair];folder=Path(chosen['data_path']);version=chosen['model_filename']
        E._need(folder.is_absolute() and folder.parent.name==config['freqai']['identifier']
            and Path(version).name==version,'prepare_checkpoint_identity')
        export_path=folder/(version+'_qf_affine_export.json');model=json.loads(_raw(export_path)[1])
        E._need(chosen['trained_timestamp']==model['trained_timestamp'],'prepare_checkpoint_identity')
        models[pair]=dict(export_path=str(export_path),model_version=version,
            configuration_path=str(config_path),
            native_paths={role:str(folder/ref['filename'])for role,ref in model['native_files'].items()},
            source_paths={name:str(Path(selection['source_root'])/name)for name in model['sources']})
    return dict(experiment_id=analysis['experiment_id'],origin_trial_record_id=analysis['origin_trial_record_id'],
        as_of=analysis['as_of'],identifier=config['freqai']['identifier'],models=models,
        native_registry_path=str(p)),originals



def _checkpoint(selection, version, strategy_class, costs, execution_probe=None, *, registration_identity=None):
    """Actual exported checkpoint and matching public config, never a path/mtime ID."""
    E._need(type(selection)is dict and type(selection.get('models'))is dict,'explicit_model_selection_required')
    experiment, origin, _ = E._registration(registration_identity)
    E._need(selection.get('experiment_id')==experiment and selection.get('origin_trial_record_id')==origin,
        'prepare_origin')
    identities={};validity={};originals={}
    for pair,chosen in selection['models'].items():
        p,raw=_raw(chosen['export_path']);model=json.loads(raw);originals[str(p)]=raw
        p,raw=_raw(chosen['configuration_path']);config=json.loads(raw);originals[str(p)]=raw
        E._need(G.F.digest(config)==model['configuration_sha256'],'prepare_model_configuration_changed')
        hours=E._number(config['freqai']['expiration_hours'])
        E._need(hours>0 and config['freqai']['identifier']==selection['identifier']==model['identifier'],
            'prepare_model_lifetime_configuration')
        E._need(model['pair']==pair and model['model_version']==chosen['model_version'],'prepare_checkpoint_identity')
        end=datetime.fromtimestamp(model['trained_timestamp'],timezone.utc)+timedelta(hours=hours)
        validity[pair]=end.isoformat().replace('+00:00','Z')
        identities[pair]=dict(export_sha256=S.digest(originals[str(Path(chosen['export_path']).absolute())]),
            configuration_sha256=model['configuration_sha256'],valid_until=validity[pair])
    E._need(identities,'prepare_selected_pairs')
    checkpoint=S.digest([origin,selection['identifier'],identities,version,strategy_class,
        S.digest(Path(G.__file__).read_bytes()),costs])
    if registration_identity is not None:checkpoint=S.digest([checkpoint,registration_identity])
    if execution_probe is not None:
        checkpoint=S.digest([checkpoint,E.probe_scope(execution_probe,registration_identity=registration_identity)])
    return checkpoint,validity,originals


def _completed(root, directory, version, strategy_class, producer, checkpoint, *,
               marker_sha256=None, allow_expired=False, registration_identity=None,
               risk_original_sha256=None, paper_engine=E.LEGACY_CAPTURE_ENGINE):
    if not directory.exists():return None
    E._need(directory.resolve()==directory,'prepare_freeze_path')
    marker=directory/'PREPARED.json'
    E._need(marker.is_file(),'prepare_incomplete_freeze_inspect_required')
    _p,raw=_raw(marker)
    if marker_sha256 is not None:
        E._need(S.digest(raw)==marker_sha256,'prepare_selected_marker_changed')
    record=json.loads(raw);digest=record.pop('body_sha256')
    E._need(S.digest(record)==digest,'prepare_completion_changed')
    kw=record['publish_kwargs'];pid=producer+'-forward-'+checkpoint[:32]
    E._need(record['schema_version']==1 and kw['package_id']==pid and kw['producer_id']==producer
        and kw['package_version']==version and kw['strategy_class']==strategy_class
        and kw['outbox_metadata']['checkpoint_id']==checkpoint,'prepare_completed_identity')
    E._need(record['read_plan_inputs'].get('registration_identity') == registration_identity,
            'prepare_selected_registration_changed')
    originals={}
    for name,ref in record['files'].items():
        E._need(Path(name).name==name,'prepare_completed_filename')
        if name==E.FROZEN_PRICE_FILE:
            p,stored,b=E.price_original(directory/name)
        else:
            p,b=_raw(directory/name);stored=b
        E._need(len(b)==ref['bytes']and S.digest(b)==ref['sha256'],'prepare_completed_file_changed')
        originals[name]=b;S.sync_file(p,stored)
    S.sync_file(marker,raw)
    if not allow_expired and E._time(S.now())>=E._time(kw['not_after']):
        return dict(state='EXPIRED_UNSIGNED',packages=0,missing=['prepare_checkpoint_expired'],
            package_id=pid,publish_kwargs=None,frozen_read_plan_inputs=record['read_plan_inputs'],reused=True)
    inputs=record['read_plan_inputs']
    signed=root/'packages'/pid
    has_package_directory=signed.is_dir() and not signed.is_symlink()
    if not has_package_directory:
        expected_risk = (risk_original_sha256 if risk_original_sha256 is not None
                         else inputs.get('risk_original_sha256'))
        if 'prereg.json' in originals:
            prereg=json.loads(originals['prereg.json'])
            promotion=prereg['result']['promotion']
            if 'drawdown_policy_sha256' in promotion:
                experiment, origin, _=E._registration(registration_identity)
                E._need(prereg['record_id']==origin and prereg['experiment_id']==experiment,
                        'prepare_origin')
                E.verify_original_record(prereg,inputs['record_digest_algorithms'])
                expected_risk=E.registered_drawdown_policy_digest(promotion,expected_risk)
        if expected_risk is not None:
            risk_name=Path(inputs['risk_path']).name
            E.verify_drawdown_policy_digest(expected_risk,S.digest(originals[risk_name]))
        if registration_identity is not None and inputs.get('price_path') and inputs.get('funding_history_path'):
            E._need(json.loads(originals['validation.json']).get('drawdown_price_basis')==E.SUCCESSOR_PRICE_BASIS,
                    'prepare_existing_drawdown_price_provenance')
    kw['files']={name:originals[name]for name in('strategy.py','params.json','config_fragment.json','evidence.json')}
    E._need(json.loads(kw['files']['evidence.json']).get('freqtrade_version') == paper_engine,
            'prepare_selected_engine_changed')
    state='PREPARED_SIGNED_RECOVERY' if has_package_directory else 'PREPARED_UNSIGNED'
    return dict(state=state,packages=0,missing=[],publish_kwargs=kw,
        frozen_read_plan_inputs=record['read_plan_inputs'],reused=True)


def resume_selected(root, selection, *, package_version, strategy_class='QFThinNRFrozenRidge',
                    execution_probe=None, runtime_commission=False, execution_commission_path=None,
                    registration_identity=None, risk_original_sha256=None,
                    paper_engine=E.LEGACY_CAPTURE_ENGINE):
    """Continue an explicitly selected freeze while the current fee data rolls forward."""
    root = Path(root).absolute()
    E._need(root.resolve() == root, 'prepare_root')
    producer = S.load(root/'handoff/HANDOFF.json')['producer_id']
    checkpoint = selection['checkpoint_id']
    marker = selection['prepared_sha256']
    E._need(
        type(checkpoint) is str and re.fullmatch('[0-9a-f]{64}', checkpoint)
        and type(marker) is str and re.fullmatch('[0-9a-f]{64}', marker)
        and selection['package_id'] == producer+'-forward-'+checkpoint[:32],
        'prepare_selected_identity',
    )
    _, origin, _ = E._registration(registration_identity)
    execution_probe = E.probe_scope(execution_probe, registration_identity=registration_identity)
    directory = root/'freeze'/'forward'/(origin+'-'+checkpoint)
    with S.lock(root/'state/.core-pack.lock'):
        signed = os.path.lexists(root/'packages'/selection['package_id'])
        result = _completed(root, directory, package_version, strategy_class, producer,
                            checkpoint, marker_sha256=marker, allow_expired=signed,
                            registration_identity=registration_identity,
                            risk_original_sha256=risk_original_sha256, paper_engine=paper_engine)
    E._need(result is not None, 'prepare_selected_freeze_missing')
    if signed:
        # The publisher must recheck the original signed directory under its own lock.
        return dict(result,state='PREPARED_SIGNED_RECOVERY')
    if result['state'] == 'PREPARED_UNSIGNED':
        evidence = json.loads(result['publish_kwargs']['files']['evidence.json'])
        carrier = evidence.get('execution_commission_read')
        E._need(evidence.get('execution_probe') == execution_probe
            and (carrier is not None) is runtime_commission
            and ('execution_fee_basis' in evidence) == (execution_commission_path is not None),
            'prepare_selected_profile_changed')
        if carrier is not None:
            current = _commission_document(_raw(execution_commission_path)[1])
            E._need(all(carrier[k] == current[k] for k in ('account_scope','reader_source_commit')),
                    'prepare_selected_commission_scope_changed')
    return result


def prepare_generated_return_inputs(root, selection, *, ledger_path, execution_probe,
                                    strategy_class, package_version, commission_scope=None, risk_settings=None, refresh_quote=None,
                                    paper_engine=E.LEGACY_CAPTURE_ENGINE, predecessor=None, candidate_fee_stage=False):
    """Prepare the registered hourly rule from its own single paper and sampling scope."""
    from producer import generated_return_probe as rule

    E._need(type(candidate_fee_stage) is bool, 'prepare_return_candidate_fee_stage')
    E._need(strategy_class == rule.STRATEGY_CLASS and type(selection) is dict
            and set(selection) == {'family', 'paper_root', 'prereg_path', 'prereg_sha256'}
            and selection['family'] == 'GENERATED_PAST_RETURN_1H', 'prepare_return_selection')
    def bounded(path, limit):
        path = Path(path).absolute()
        E._need(path.resolve() == path and path.is_file() and 0 < path.stat().st_size <= limit,
                'prepare_return_original_bound')
        return _raw(path)[1]
    raw = bounded(selection['prereg_path'], 50000)
    E._need(S.digest(raw) == selection['prereg_sha256'], 'prepare_return_prereg_pin')
    row = json.loads(raw)
    E._need(rule.registered_probe_engine(row.get('result', {})) == paper_engine,
            'prepare_return_registered_engine')
    probe = E.trial_probe_scope(execution_probe, row['experiment_id'], row['record_id'])
    ledger = Path(ledger_path).absolute()
    E._need(ledger == root/'records/qfthin_research.jsonl' and ledger.resolve() == ledger and ledger.is_file(),
            'prepare_return_native_ledger')
    matches = (entry for entry in S.journal_rows(ledger) if entry.get('experiment_id') == row['experiment_id'])
    E._need(next(matches, None) == row and next(matches, None) is None, 'prepare_return_current_registration')
    paper = Path(selection['paper_root']).absolute()
    originals = {name: bounded(paper/name, 1_000_000) for name in rule.ORIGINAL_PINS}
    source = rule.render(raw, originals, expected_prereg_sha256=selection['prereg_sha256'],
                         authorization_source=probe['source'])
    trial = row['result']
    frozen = json.loads(originals['strategies/FORWARD.json'])
    inputs = dict(family=trial['family'], experiment_id=row['experiment_id'], origin_trial_record_id=row['record_id'],
                  prereg_sha256=selection['prereg_sha256'], strategy_class=strategy_class,
                  rendered_sha256=S.digest(source.encode()), pairs=trial['pairs'], rule=trial['rule'],
                  warmup_candles=frozen['execution']['startup_candle_count'],
                  paper_unfilledtimeout=frozen['execution']['unfilledtimeout'],
                  paper_originals={name:S.digest(value) for name,value in originals.items()},
                  sampling_window=trial['execution_cost_sampling'])
    if predecessor is not None:
        inputs['registered_predecessor'] = predecessor
    missing = []
    at = E._time(S.now())
    if at >= E._time(trial['execution_cost_sampling']['end']):
        missing.append('generated_return_sampling_window_expired')
    import generated_return_replay as replay
    inputs['generated_return_replay_ref'] = replay.seal(root, raw, originals)
    if risk_settings and commission_scope is not None:
        from generated_return_package import prepare_package
        # The original receipt remains usable if a later fee quote is unavailable.
        # Recover-only never signs a second package or recreates missing evidence.
        try:
            recovered = prepare_package(root,raw,originals,inputs,probe,commission_scope,package_version,
                                        risk_settings,recover_only=True,allow_replacement=refresh_quote is not None)
        except E.MissingOriginal as error:
            if str(error) != 'return_prepare_original_delivery_inspect':
                raise
            # The unresolved delivery holds the package. The paper still owns its registered fee scope.
            return dict(state='NEEDS_EVIDENCE', missing=[str(error)], packages=0, publish_kwargs=None,
                        rule_inputs=inputs)
        if recovered is not None:
            return recovered
    if (commission_scope is not None and refresh_quote is not None
            and E._time(trial['execution_cost_sampling']['start']) <= at < E._time(trial['execution_cost_sampling']['end'])):
        refresh_quote(trial['pairs'])
        at = E._time(S.now())
    if commission_scope is None:
        missing.append('generated_return_current_commission_scope_missing')
    else:
        path = root/'state'/('candidate_execution_commission' if candidate_fee_stage
                            else 'paper_execution_commission')/'CURRENT.json'
        if not path.is_file():
            missing.append('generated_return_current_commission_original_missing')
        else:
            packet = bounded(path, 50000)
            doc, fee_gaps = replay.checked_quote(packet,commission_scope,S.load(root/'handoff/HANDOFF.json')['producer_id'],
                                                 trial['pairs'],at)
            missing.extend(fee_gaps)
            if not fee_gaps:
                pin = S.digest(packet)
                if risk_settings:
                    from generated_return_package import original_status_read
                    inputs['policy_status_ref'] = original_status_read(root, packet, commission_scope, trial['pairs'],
                                                                      candidate_fee_stage=candidate_fee_stage)
                fee_ref = replay._DIR+pin+'.fee'
                S.exclusive(root/fee_ref,packet)
                inputs['execution_fee_quote'] = dict(sha256=pin,source_ref=fee_ref,valid_until=doc['valid_until'],
                                                     basis='CURRENT_QUOTE_NOT_PAID_FEES')
    if risk_settings and not missing:
        from generated_return_package import prepare_package
        from generated_return_risk import ExpiredPolicyObservation
        try:
            return prepare_package(root,raw,originals,inputs,probe,commission_scope,package_version,risk_settings,
                                   allow_replacement=refresh_quote is not None)
        except ExpiredPolicyObservation as stale:
            if refresh_quote is None:
                raise
            # The package lock has been released. Re-read only the original status for
            # this unchanged quote, after every other risk and identity input proved usable.
            refresh_quote(trial['pairs'], policy_recheck=(pin, inputs['policy_status_ref']['sha256'], stale.validate))
            inputs['policy_status_ref'] = original_status_read(root, packet, commission_scope, trial['pairs'],
                                                              candidate_fee_stage=candidate_fee_stage)
        return prepare_package(root,raw,originals,inputs,probe,commission_scope,package_version,risk_settings,
                               allow_replacement=refresh_quote is not None)
    return dict(state='NEEDS_EVIDENCE' if missing else 'REPLAY_INPUTS_FROZEN',
                packages=0, publish_kwargs=None, missing=missing, rule_inputs=inputs)


def prepare(root, *, analysis_path=None, eligibility_inputs, model_selection=None, generated_return_selection=None,
            commission_observations=None, package_version, strategy_class='QFThinNRFrozenRidge', profit_for=None,
            execution_probe=None, execution_commission_path=None, runtime_commission=False,
            successor_after=None, paper_engine=E.LEGACY_CAPTURE_ENGINE,
            execution_commission_read=None, _return_fee_refresh=None, _return_predecessor=None,
            _return_candidate_fee_stage=False):
    """Freeze explicit originals, then use original read_plan for TEST validation.
    SQLite is a mode=ro BEGIN serialize snapshot, not a primary-file hash.
    Returned files require caller recheck before the existing publisher.
    """
    result=dict(state='NEEDS_EVIDENCE',packages=0,missing=[],publish_kwargs=None)
    stage=None;created_final=False;completed=False
    try:
        if generated_return_selection is not None:
            if 'paper_log_source' in eligibility_inputs:
                E._need(paper_engine=='2026.11' and eligibility_inputs['paper_log_source']=='ROOT_ORIGINAL_CONTAINER_V1'
                        and set(eligibility_inputs.get('paper_bound_originals') or {}) in
                            ({'start','initial'},{'start','initial','prices','funding'})
                        and {'registered_probe_plan_ref','risk_scope_proof'} <= set(eligibility_inputs),
                        'return_prepare_paper_source_contract')
            E._need(model_selection is None and commission_observations is None and analysis_path is None
                    and runtime_commission is False and successor_after is None and execution_commission_path is None
                    and paper_engine in (E.LEGACY_CAPTURE_ENGINE, '2026.11')
                    and (set(eligibility_inputs) - {'risk_scope_proof','registered_probe_plan_ref','paper_log_source'}) in ({'ledger_path'},{'ledger_path','risk_path','risk_original_sha256'},
                        {'ledger_path','risk_path','risk_original_sha256','equity_history_path','equity_history_original_sha256'},
                        {'ledger_path','risk_path','risk_original_sha256','paper_bound_originals'}),
                    'prepare_return_mixed_contract')
            return prepare_generated_return_inputs(Path(root).absolute(), generated_return_selection,
                ledger_path=eligibility_inputs['ledger_path'], execution_probe=execution_probe,
                strategy_class=strategy_class, package_version=package_version, commission_scope=execution_commission_read,
                risk_settings=eligibility_inputs if 'risk_path' in eligibility_inputs else None,refresh_quote=_return_fee_refresh,
                paper_engine=paper_engine, predecessor=_return_predecessor,
                candidate_fee_stage=_return_candidate_fee_stage)
        E._need(_return_candidate_fee_stage is False, 'prepare_return_candidate_fee_stage')
        E._need(execution_commission_read is None, 'prepare_unresolved_commission_reader')
        E._need(type(runtime_commission)is bool,'prepare_runtime_commission_flag')
        registration_identity = copy.deepcopy(eligibility_inputs.get('registration_identity'))
        E._need(paper_engine in (E.LEGACY_CAPTURE_ENGINE, '2026.11'), 'prepare_paper_engine')
        engine = None
        if paper_engine != E.LEGACY_CAPTURE_ENGINE:
            E._need(registration_identity is not None and execution_probe is None, 'prepare_paper_engine_scope')
            engine = dict(capture=paper_engine, reader_sdk=paper_engine)
        risk_original_sha256 = E.configured_drawdown_policy_digest(eligibility_inputs)
        scope = E._registration(registration_identity)
        experiment, origin, _ = scope
        execution_probe=E.probe_scope(execution_probe,registration_identity=registration_identity)
        ready='READY_TEST_VALIDATION'if execution_probe is None else'READY_EXECUTION_PROBE'
        root=Path(root).absolute();E._need(root.resolve()==root,'prepare_root')
        model_selection,selection_originals=_native_selection(model_selection,analysis_path)
        current=None;cost_identity=commission_observations;prepared_at=S.now()
        if execution_commission_path is not None:
            E._need(type(model_selection)is dict and type(model_selection.get('models'))is dict,'explicit_model_selection_required')
            current=_execution_commission(execution_commission_path,commission_observations,model_selection['models'],prepared_at)
            cost_identity=dict(observations=commission_observations,execution_commission_sha256=S.digest(current[1]))
        E._need(not runtime_commission or current is not None,'prepare_runtime_commission_original_required')
        if runtime_commission:cost_identity=dict(cost_identity,runtime_commission='ROOT_CURRENT_V1')
        if engine is not None:cost_identity=dict(costs=cost_identity,paper_engine=engine)
        checkpoint,validity,model_originals=_checkpoint(model_selection,package_version,strategy_class,cost_identity,execution_probe,
            registration_identity=registration_identity)
        model_originals.update(selection_originals)
        if current is not None:model_originals[str(current[0])]=current[1]
        directory=root/'freeze/forward'/(origin+'-'+checkpoint)
        producer=S.load(root/'handoff/HANDOFF.json')['producer_id']
        commission_read=None
        if runtime_commission:
            commission_read=runtime_commission_policy(current[1],validity,producer)
        deadlines=list(validity.values())
        if current is not None and not runtime_commission:
            deadlines.extend(v['60']['valid_until']for v in commission_observations.values())
        not_after=min(deadlines,key=E._time)
        with S.lock(root/'state/.core-pack.lock'):
            old=_completed(root,directory,package_version,strategy_class,producer,checkpoint,
                registration_identity=registration_identity,risk_original_sha256=risk_original_sha256,paper_engine=paper_engine)
            if (successor_after is not None
                    and E._time(not_after).replace(microsecond=0) <= E._time(successor_after)
                    and (old is None or old['state'] == 'PREPARED_UNSIGNED')):
                return dict(result,state='WAIT_LATER_MODEL_WINDOW',missing=['later_successor_expiry'])
            if old is not None:return old
        E._need(E._time(S.now())<E._time(not_after),'prepare_checkpoint_expired')
        analysis_file,analysis_raw=_raw(analysis_path);analysis=json.loads(analysis_raw)
        # A probe re-reads the same originals, never turns a failed comparison into PASS.
        if execution_probe is not None:
            observed=analysis['as_of']
            analysis=E.read_plan(**eligibility_inputs,profit_for=profit_for,execution_probe=execution_probe)
            analysis['as_of']=observed
        analysis_ready='READONLY_ANALYSIS_READY'if execution_probe is None else'READONLY_PROBE_ANALYSIS_READY'
        if analysis.get('state')!=analysis_ready:
            result['missing'].extend('analysis_reported:'+str(reason)for reason in analysis.get('missing',[]))
        E._need(analysis.get('state')==analysis_ready and analysis.get('not_frozen')is True
            and analysis.get('validation')is None and analysis.get('mutable')is True,'prepare_analysis_not_ready')
        E._need(analysis['experiment_id']==experiment and analysis['origin_trial_record_id']==origin
            and analysis.get('registration_identity')==registration_identity,'prepare_origin')
        E._need(analysis.get('paper_engine') == engine,'prepare_paper_engine_analysis')
        if execution_probe is not None and registration_identity is not None:
            not_after = min(not_after, analysis['probe_end'], key=E._time)
            E._need(E._time(S.now()) < E._time(not_after), 'prepare_probe_window_expired')
            if successor_after is not None and E._time(not_after).replace(microsecond=0) <= E._time(successor_after):
                return dict(result,state='WAIT_LATER_MODEL_WINDOW',missing=['later_successor_expiry'])
        E._need(type(model_selection)is dict,'explicit_model_selection_required')
        selection=copy.deepcopy(model_selection);commission_observations=copy.deepcopy(commission_observations);at=analysis['as_of']
        E._need(selection['experiment_id']==experiment and selection['origin_trial_record_id']==origin
            and E._time(selection['as_of'])==E._time(at),'prepare_selection_identity_or_time')
        E._need(set(eligibility_inputs)<=set(PATHS)|{'record_digest_algorithms','registration_identity',
                'risk_original_sha256'},'prepare_input_keys')
        originals=dict(model_originals);blobs={};inputs=dict(eligibility_inputs)
        if execution_probe is not None:inputs['execution_probe']=execution_probe
        for key in PATHS:
            if inputs.get(key)is not None:
                p,raw=_verified(inputs[key],analysis['source_refs']);originals[str(p)]=raw;blobs[key]=raw
        if risk_original_sha256 is not None:
            E._need('risk_path' in blobs,'original_drawdown_policy_missing')
            E.verify_drawdown_policy_digest(risk_original_sha256,S.digest(blobs['risk_path']))
        public=json.loads(blobs['public_sources_path']);end=E._boundary(json.loads(blobs['end_path']))
        E._need(E._time(public['at'])==E._time(at)==E._time(end['as_of']),'prepare_capture_time')
        pairs=public['accounts'][E.ARMS[0]]['pairs'];models={}
        E._need(set(selection['models'])==set(pairs),'prepare_selected_pairs')
        for pair in pairs:
            chosen=selection['models'][pair];p,raw=_raw(chosen['export_path']);originals[str(p)]=raw
            model=json.loads(raw);models[pair]=model
            E._need(model['pair']==pair and model['model_version']==chosen['model_version']
                and model['identifier']==selection['identifier']
                and model['trained_timestamp']<=E._time(at).timestamp(),'prepare_checkpoint_identity')
            E._need(set(chosen['native_paths'])==set(model['native_files'])and set(chosen['source_paths'])==set(model['sources']),'prepare_checkpoint_sources')
            for role,path in chosen['native_paths'].items():
                p,b=_raw(path);ref=model['native_files'][role];originals[str(p)]=b
                E._need(p.name==ref['filename']and len(b)==ref['bytes']and S.digest(b)==ref['sha256'],'prepare_native_bytes_changed')
            for name,path in chosen['source_paths'].items():
                p,b=_raw(path);originals[str(p)]=b
                E._need(S.digest(b)==model['sources'][name],'prepare_model_source_changed')
        commission=json.loads(blobs['commission_path']);fee_sha=S.digest(blobs['commission_path']);rates={}
        for ref in commission['original_sources']:
            c=json.loads(base64.b64decode(ref['body_base64'],validate=True));rates[c['symbol'].replace('USDT','/USDT:USDT')]={E._number(c[k])for k in('makerCommissionRate','takerCommissionRate')}
        E._need(type(commission_observations)is dict and set(commission_observations)==set(pairs),'explicit_commission_projection_required')
        if current is None:
            for pair in pairs:
                cost=commission_observations[pair]['60']
                E._need(cost['complete']is True and fee_sha in cost['source_ref']and E._time(cost['observed_at'])<=E._time(at)<=E._time(cost['valid_until']),'prepare_commission_projection')
                for side in('long','short'):
                    E._need(all(E._number(cost[side][k])in rates[pair]for k in('entry_fee_rate','exit_fee_rate')),'prepare_commission_rate')
        source=G.render(models,commission_observations,strategy_class=strategy_class,valid_until=validity,
                        execution_commission_read=commission_read).encode()
        snapshots={arm:_snapshot(public['accounts'][arm],analysis)for arm in E.ARMS}
        with S.lock(root/'state/.core-pack.lock'):
            old=_completed(root,directory,package_version,strategy_class,producer,checkpoint,
                registration_identity=registration_identity,risk_original_sha256=risk_original_sha256,paper_engine=paper_engine)
            if old is not None:return old
            parent=directory.parent;E._need(parent.resolve()==parent,'prepare_freeze_path');parent.mkdir(parents=True,exist_ok=True)
            stage=Path(tempfile.mkdtemp(prefix='.prepare-',dir=parent));allfiles={}
            def freeze(name,raw):
                path,stored=stage/name,raw
                # Keep the original backup secret check visible for suspect bytes.
                if (name==E.FROZEN_PRICE_FILE and 0<len(raw)<=E.MAX_PRICE_SOURCE_BYTES
                        and b'PRIVATE KEY-----' not in raw):
                    encoded=gzip.compress(raw,compresslevel=1,mtime=0)
                    if len(encoded)<len(raw):
                        path,stored=stage/(name+'.gz'),encoded
                S.exclusive(path,stored)
                allfiles[name]=dict(bytes=len(raw),sha256=S.digest(raw))
                return dict(path=str((directory/name).relative_to(root)),sha256=S.digest(raw))
            def staged(ref):return stage/Path(ref['path']).name
            def document(name,value):return freeze(name,S.canonical(value))
            # Preserve originals, including native bytes; refs never stand in for them.
            provenance={}
            for key,raw in blobs.items():
                suffix='.jsonl'if key=='ledger_path'and Path(inputs[key]).suffix=='.jsonl'else'.json'
                path=str(Path(inputs[key]).absolute());ref=provenance.get(path)or freeze(key+suffix,raw)
                provenance[path]=ref;inputs[key]=staged(ref)
            for n,(path,raw)in enumerate(originals.items()):
                if path not in provenance:provenance[path]=freeze('source_'+str(n)+'.raw',raw)
            for n,arm in enumerate(E.ARMS):
                p,raw,logical=snapshots[arm];ref=freeze('account_'+str(n)+'.sqlite',raw)
                account=public['accounts'][arm];account.pop('active_db_path');account.update(source_kind='FROZEN_NATIVE_SQLITE',
                    snapshot_path=str(staged(ref)),snapshot_sha256=ref['sha256'],snapshot_bytes=len(raw))
                provenance[str(p)]=dict(ref,logical_sha256=logical)
            inputs['public_sources_path']=staged(document('frozen_public.json',public))
            frozen=E.read_plan(**inputs,profit_for=profit_for)
            E._need(frozen['state']==ready,'frozen_eligibility:'+','.join(frozen['missing']))
            E._need(frozen['validation'].get('paper_engine') == engine,'prepare_frozen_paper_engine')
            E._need(frozen['metrics']==analysis['metrics']and frozen['checks']==analysis['checks'],'prepare_active_frozen_differ')
            if 'risk_original_sha256' in frozen:
                inputs['risk_original_sha256']=frozen['risk_original_sha256']
            E._need(frozen.get('probe_end') == analysis.get('probe_end'), 'prepare_probe_window_changed')
            # A concurrent mutable input change invalidates the whole candidate.
            E._need(analysis_file.read_bytes()==analysis_raw,'prepare_analysis_changed')
            for path,raw in originals.items():E._need(_raw(path)[1]==raw,'prepare_original_changed')
            for arm,(p,raw,logical)in snapshots.items():E._need(_snapshot(json.loads(blobs['public_sources_path'])['accounts'][arm],analysis)[2]==logical,'prepare_db_changed')
            # Only paths move; source observations/qualification are unchanged.
            for account in public['accounts'].values():account['snapshot_path']=str(directory/Path(account['snapshot_path']).name)
            public_raw=S.canonical(public);(stage/'frozen_public.json').write_bytes(public_raw);S.sync_file(stage/'frozen_public.json',public_raw)
            allfiles['frozen_public.json']=dict(bytes=len(public_raw),sha256=S.digest(public_raw))
            for ref in frozen['validation']['source_refs']:
                p=Path(ref['path']);E._need(p.parent==stage,'prepare_frozen_reference')
                ref['path']=str(directory/p.name)
                if p.name=='frozen_public.json':ref.update(allfiles[p.name])
            chains=E._ledger(E._rows(inputs['ledger_path'],[],scope),inputs['record_digest_algorithms'],scope);prereg=chains[experiment][0]
            refs=dict(prereg_ref=document('prereg.json',prereg),validation_ref=document('validation.json',frozen['validation']))
            refs['prereg_ref']['record_digest_algorithm']=inputs['record_digest_algorithms'][origin]
            payload={'strategy.py':source,'params.json':b'{}\n','config_fragment.json':S.canonical(dict(pairs=pairs,timeframe='1m',trading_mode='futures',margin_mode='isolated',leverage_max='EXCHANGE'))}
            payload_refs={name:freeze(name,raw)for name,raw in payload.items()}
            deployment=dict(experiment_id=experiment,origin_trial_record_id=origin,strategy_class=strategy_class,timeframe='1m',
                freqtrade_version=paper_engine,source_refs=payload_refs,model_selection=selection,
                checkpoint_scope='EXPLICIT_DEPLOYMENT_CHECKPOINT_NOT_ROLLING_TRIAL_COHORT',original_refs=provenance)
            deployment.update(checkpoint_id=checkpoint,model_valid_until=validity,not_after=not_after)
            if commission_read is not None:deployment['execution_commission_read']=commission_read
            if current is not None:
                deployment['execution_commission']=dict(source_ref=provenance[str(current[0])],observations=commission_observations,
                    prepared_at=prepared_at,basis='MAX_OBSERVED_MAKER_TAKER_NOT_FILLED_FEES')
            refs['deployment_ref']=document('deployment.json',deployment)
            evidence=dict(freqtrade_version=paper_engine,timeframe='1m',decision='TEST',experiment_id=experiment,
                origin_trial_record_id=origin,qualification=frozen['validation']['kind'],formal_qualification='NOT_GRANTED',
                trade_count=frozen['metrics']['completed_paper_rounds'],double_cost='UNKNOWN',walk_forward='NOT_PERFORMED_FORWARD_PAPER_ONLY',
                lookahead='UNKNOWN',recursive='UNKNOWN',forward_refs=dict(refs,source_refs=payload_refs))
            evidence.update(data_interval=dict(start=frozen.get('comparison_start',prereg['result']['at']),end=at),
                data_sha256={arm:provenance[str(row[0])]['sha256']for arm,row in snapshots.items()},
                fee_basis=fee_sha,funding_basis='FROZEN_NATIVE_SQLITE_AND_ORIGINAL_HISTORY',
                profit=frozen['metrics']['full_experiment_net'],max_drawdown=frozen['metrics'].get('drawdown_fraction','UNKNOWN'),generated_at=at)
            if current is not None:evidence['execution_fee_basis']=S.digest(current[1])
            if commission_read is not None:evidence['execution_commission_read']=commission_read
            if execution_probe is not None:
                evidence.update(execution_probe=execution_probe,comparison_checks=frozen['checks'])
            payload['evidence.json']=S.canonical(evidence);refs['source_refs']=dict(payload_refs,**{'evidence.json':freeze('evidence.json',payload['evidence.json'])})

            E._need(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,179}',producer),'prepare_producer')
            kwargs=dict(package_id=producer+'-forward-'+checkpoint[:32],not_after=not_after,
                producer_id=producer,package_version=package_version,strategy_class=strategy_class,files=payload,
                outbox_metadata=dict(kind='NATIVE_FORWARD_PAPER_TEST_PACKAGE',producer_id=producer,experiment_id=experiment,
                    origin_trial_record_id=origin,checkpoint_id=checkpoint,not_after=not_after,
                    strategy_class=strategy_class,timeframe='1m',**refs))
            final_inputs={k:(str(directory/Path(v).name)if k in PATHS and v is not None else v)for k,v in inputs.items()}
            os.rename(stage,directory);stage=None;created_final=True;S.sync_directory(parent)
            final=E.read_plan(**final_inputs,profit_for=profit_for)
            E._need(final['state']==ready and final['validation']==frozen['validation'],'prepare_final_recheck_failed')
            record=dict(schema_version=1,publish_kwargs={k:v for k,v in kwargs.items()if k!='files'},
                files=allfiles,read_plan_inputs=final_inputs)
            record['body_sha256']=S.digest(record)
            S.exclusive(directory/'PREPARED.json',S.canonical(record));completed=True
            result=_completed(root,directory,package_version,strategy_class,producer,checkpoint,
                registration_identity=registration_identity,paper_engine=paper_engine);result['reused']=False
    except Exception as error:
        result['missing'].append('required_field:'+str(error.args[0])if isinstance(error,KeyError)else
            str(error)if isinstance(error,(E.MissingOriginal,ValueError))else type(error).__name__)
    finally:
        leftover=stage if stage is not None else directory if created_final and not completed and not(directory/'PREPARED.json').exists()else None
        if leftover is not None:
            try:shutil.rmtree(leftover)
            except OSError as error:result['missing'].append('prepare_cleanup:'+type(error).__name__)
    return result
