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
import base64, copy, json, os, re, shutil, sqlite3, tempfile
from pathlib import Path
import supply_core as S
import contract_v1 as C
from producer import forward_paper_eligibility as E, freqai_frozen_strategy as G
from producer.node_runtime_v1 import LOCAL_ENGINE

PATHS = ('ledger_path','registration_path','start_path','end_path','public_sources_path',
         'commission_path','risk_path','equity_history_path','price_path','funding_history_path')


def _raw(path):
    p=Path(path).absolute()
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
    rates={};observed={}
    for ref in json.loads(raw)['original_sources']:
        body=base64.b64decode(ref['body_base64'],validate=True)
        E._need(ref['endpoint']=='/fapi/v1/commissionRate'and ref.get('http_status',200)==200
            and len(body)==ref['bytes']and S.digest(body)==ref['sha256'],'prepare_execution_commission_original')
        row=json.loads(body);pair=row['symbol'].removesuffix('USDT')+'/USDT:USDT'
        E._need(row['symbol'].endswith('USDT')and pair not in rates,'prepare_execution_commission_symbol')
        rates[pair]=max(E._number(row[k])for k in('makerCommissionRate','takerCommissionRate'))
        observed[pair]=E._time(ref['received_at'])
    return rates,observed


def _commission_document(raw):
    # The installed 38-file producer contract is Core's contract_v1, not the
    # repository's Hub-side producer.contract_v1. Keep the existing wire subset.
    from feedback_state import _json
    E._need(type(raw)is bytes and len(raw)<=50000 and not raw.startswith(b'\xef\xbb\xbf'),
        'prepare_current_commission_json')
    doc=_json(raw.decode('utf-8'))
    def subset(value, depth=0):
        E._need(depth<=16 and value is not None,'prepare_current_commission_json_subset')
        if type(value)is str:
            E._need(not any(0xD800<=ord(c)<=0xDFFF or 0xFDD0<=ord(c)<=0xFDEF
                or ord(c)&0xFFFF in (0xFFFE,0xFFFF)for c in value),'prepare_current_commission_unicode')
        elif type(value)in (dict,list):
            for child in (value.values()if type(value)is dict else value):subset(child,depth+1)
    subset(doc);C.canonical_bytes(doc)  # ASCII keys, safe integers and no floats.
    return doc


def _commission_utc(value):
    E._need(type(value)is str and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z',value),
        'prepare_current_commission_utc')
    return E._time(value)


def execution_commission_projection(raw, template, *, producer, account_scope, reader_source_commit, at):
    """Project a supplied current original and its declared expiry, never invent a TTL.

    Historical comparison files and non-commission cost fields are untouched.
    The provider's expiry is an acceptance policy, not an exchange guarantee.
    """
    doc=_commission_document(raw)
    E._need(set(doc)=={'schema_version','producer_id','account_scope','reader_source_commit',
        'valid_until','original_sources'} and type(doc['schema_version'])is int and doc['schema_version']==1
        and doc['producer_id']==producer and doc['account_scope']==account_scope
        and doc['reader_source_commit']==reader_source_commit,'prepare_current_commission_scope')
    rates,observed=_commission_rates(raw);end=_commission_utc(doc['valid_until']);now=E._time(at)
    for ref in doc['original_sources']:_commission_utc(ref['received_at'])
    E._need(type(template)is dict and template and set(template)<=set(rates),'prepare_current_commission_pairs')
    costs=copy.deepcopy(template)
    for pair in costs:
        E._need(observed[pair]<=now<end,'prepare_current_commission_expired')
        row=costs[pair]['60'];E._need(row.get('complete')is True,'prepare_current_commission_template')
        row.update(observed_at=observed[pair].isoformat().replace('+00:00','Z'),
            valid_until=doc['valid_until'],source_ref='CURRENT_ACCOUNT_COMMISSION#'+S.digest(raw))
        for side in('long','short'):
            row[side].update(entry_fee_rate=rates[pair],exit_fee_rate=rates[pair])
    return costs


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


def _snapshot(account, analysis):
    p=Path(account['active_db_path']).absolute()
    E._need(account['source_kind']=='ACTIVE_NATIVE_SQLITE'and p.resolve()==p and p.is_file(),'prepare_active_db')
    refs=[r for r in analysis['source_refs']if r.get('path')==str(p)and r.get('source_kind')=='ACTIVE_NATIVE_SQLITE']
    E._need(len(refs)==1 and E._time(refs[0]['as_of'])==E._time(analysis['as_of']),'prepare_db_analysis_ref')
    with closing(sqlite3.connect(p.as_uri()+'?mode=ro',uri=True))as db:
        db.row_factory=sqlite3.Row;db.execute('PRAGMA query_only=ON')
        version=db.execute('PRAGMA data_version').fetchone()[0];db.execute('BEGIN')
        logical=E._logical(*E._table_rows(db))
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



def _checkpoint(selection, version, strategy_class, costs, execution_probe=None):
    """Actual exported checkpoint and matching public config, never a path/mtime ID."""
    E._need(type(selection)is dict and type(selection.get('models'))is dict,'explicit_model_selection_required')
    E._need(selection.get('experiment_id')==E.EXPERIMENT and selection.get('origin_trial_record_id')==E.ORIGIN,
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
    checkpoint=S.digest([E.ORIGIN,selection['identifier'],identities,version,strategy_class,
        S.digest(Path(G.__file__).read_bytes()),costs])
    if execution_probe is not None:checkpoint=S.digest([checkpoint,E.probe_scope(execution_probe)])
    return checkpoint,validity,originals


def _completed(root, directory, version, strategy_class, producer, checkpoint):
    if not directory.exists():return None
    E._need(directory.resolve()==directory,'prepare_freeze_path')
    marker=directory/'PREPARED.json'
    E._need(marker.is_file(),'prepare_incomplete_freeze_inspect_required')
    _p,raw=_raw(marker);record=json.loads(raw);digest=record.pop('body_sha256')
    E._need(S.digest(record)==digest,'prepare_completion_changed')
    kw=record['publish_kwargs'];pid=producer+'-forward-'+checkpoint[:32]
    E._need(record['schema_version']==1 and kw['package_id']==pid and kw['producer_id']==producer
        and kw['package_version']==version and kw['strategy_class']==strategy_class,'prepare_completed_identity')
    originals={}
    for name,ref in record['files'].items():
        E._need(Path(name).name==name,'prepare_completed_filename');p,b=_raw(directory/name)
        E._need(len(b)==ref['bytes']and S.digest(b)==ref['sha256'],'prepare_completed_file_changed')
        originals[name]=b;S.sync_file(p,b)
    S.sync_file(marker,raw)
    if E._time(S.now())>=E._time(kw['not_after']):
        return dict(state='EXPIRED_UNSIGNED',packages=0,missing=['prepare_checkpoint_expired'],
            package_id=pid,publish_kwargs=None,frozen_read_plan_inputs=record['read_plan_inputs'],reused=True)
    kw['files']={name:originals[name]for name in('strategy.py','params.json','config_fragment.json','evidence.json')}
    return dict(state='PREPARED_UNSIGNED',packages=0,missing=[],publish_kwargs=kw,
        frozen_read_plan_inputs=record['read_plan_inputs'],reused=True)


def prepare(root, *, analysis_path, eligibility_inputs, model_selection=None,
            commission_observations=None, package_version, strategy_class='QFThinNRFrozenRidge', profit_for=None,
            execution_probe=None, execution_commission_path=None):
    """Freeze explicit originals, then use original read_plan for TEST validation.
    SQLite is a mode=ro BEGIN serialize snapshot, not a primary-file hash.
    Returned files require caller recheck before the existing publisher.
    """
    result=dict(state='NEEDS_EVIDENCE',packages=0,missing=[],publish_kwargs=None)
    stage=None;created_final=False;completed=False
    try:
        execution_probe=E.probe_scope(execution_probe)
        ready='READY_TEST_VALIDATION'if execution_probe is None else'READY_EXECUTION_PROBE'
        root=Path(root).absolute();E._need(root.resolve()==root,'prepare_root')
        model_selection,selection_originals=_native_selection(model_selection,analysis_path)
        current=None;cost_identity=commission_observations;prepared_at=S.now()
        if execution_commission_path is not None:
            E._need(type(model_selection)is dict and type(model_selection.get('models'))is dict,'explicit_model_selection_required')
            current=_execution_commission(execution_commission_path,commission_observations,model_selection['models'],prepared_at)
            cost_identity=dict(observations=commission_observations,execution_commission_sha256=S.digest(current[1]))
        checkpoint,validity,model_originals=_checkpoint(model_selection,package_version,strategy_class,cost_identity,execution_probe)
        model_originals.update(selection_originals)
        if current is not None:model_originals[str(current[0])]=current[1]
        directory=root/'freeze/forward'/(E.ORIGIN+'-'+checkpoint)
        producer=S.load(root/'handoff/HANDOFF.json')['producer_id']
        with S.lock(root/'state/.core-pack.lock'):
            old=_completed(root,directory,package_version,strategy_class,producer,checkpoint)
            if old is not None:return old
        deadlines=list(validity.values())
        if current is not None:deadlines.extend(v['60']['valid_until']for v in commission_observations.values())
        not_after=min(deadlines,key=E._time)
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
        E._need(analysis['experiment_id']==E.EXPERIMENT and analysis['origin_trial_record_id']==E.ORIGIN,'prepare_origin')
        E._need(type(model_selection)is dict,'explicit_model_selection_required')
        selection=copy.deepcopy(model_selection);commission_observations=copy.deepcopy(commission_observations);at=analysis['as_of']
        E._need(selection['experiment_id']==E.EXPERIMENT and selection['origin_trial_record_id']==E.ORIGIN
            and E._time(selection['as_of'])==E._time(at),'prepare_selection_identity_or_time')
        E._need(set(eligibility_inputs)<=set(PATHS)|{'record_digest_algorithms'},'prepare_input_keys')
        originals=dict(model_originals);blobs={};inputs=dict(eligibility_inputs)
        if execution_probe is not None:inputs['execution_probe']=execution_probe
        for key in PATHS:
            if inputs.get(key)is not None:
                p,raw=_verified(inputs[key],analysis['source_refs']);originals[str(p)]=raw;blobs[key]=raw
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
        source=G.render(models,commission_observations,strategy_class=strategy_class,valid_until=validity).encode()
        snapshots={arm:_snapshot(public['accounts'][arm],analysis)for arm in E.ARMS}
        with S.lock(root/'state/.core-pack.lock'):
            old=_completed(root,directory,package_version,strategy_class,producer,checkpoint)
            if old is not None:return old
            parent=directory.parent;E._need(parent.resolve()==parent,'prepare_freeze_path');parent.mkdir(parents=True,exist_ok=True)
            stage=Path(tempfile.mkdtemp(prefix='.prepare-',dir=parent));allfiles={}
            def freeze(name,raw):
                S.exclusive(stage/name,raw);allfiles[name]=dict(bytes=len(raw),sha256=S.digest(raw))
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
            E._need(frozen['metrics']==analysis['metrics']and frozen['checks']==analysis['checks'],'prepare_active_frozen_differ')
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
            chains=E._ledger(E._rows(inputs['ledger_path'],[]),inputs['record_digest_algorithms']);prereg=chains[E.EXPERIMENT][0]
            refs=dict(prereg_ref=document('prereg.json',prereg),validation_ref=document('validation.json',frozen['validation']))
            refs['prereg_ref']['record_digest_algorithm']=inputs['record_digest_algorithms'][E.ORIGIN]
            payload={'strategy.py':source,'params.json':b'{}\n','config_fragment.json':S.canonical(dict(pairs=pairs,timeframe='1m',trading_mode='futures',margin_mode='isolated',leverage_max='EXCHANGE'))}
            payload_refs={name:freeze(name,raw)for name,raw in payload.items()}
            deployment=dict(experiment_id=E.EXPERIMENT,origin_trial_record_id=E.ORIGIN,strategy_class=strategy_class,timeframe='1m',
                freqtrade_version=LOCAL_ENGINE['version'],source_refs=payload_refs,model_selection=selection,
                checkpoint_scope='EXPLICIT_DEPLOYMENT_CHECKPOINT_NOT_ROLLING_TRIAL_COHORT',original_refs=provenance)
            deployment.update(checkpoint_id=checkpoint,model_valid_until=validity,not_after=not_after)
            if current is not None:
                deployment['execution_commission']=dict(source_ref=provenance[str(current[0])],observations=commission_observations,
                    prepared_at=prepared_at,basis='MAX_OBSERVED_MAKER_TAKER_NOT_FILLED_FEES')
            refs['deployment_ref']=document('deployment.json',deployment)
            evidence=dict(freqtrade_version=LOCAL_ENGINE['version'],timeframe='1m',decision='TEST',experiment_id=E.EXPERIMENT,
                origin_trial_record_id=E.ORIGIN,qualification=frozen['validation']['kind'],formal_qualification='NOT_GRANTED',
                trade_count=frozen['metrics']['completed_paper_rounds'],double_cost='UNKNOWN',walk_forward='NOT_PERFORMED_FORWARD_PAPER_ONLY',
                lookahead='UNKNOWN',recursive='UNKNOWN',forward_refs=dict(refs,source_refs=payload_refs))
            evidence.update(data_interval=dict(start=prereg['result']['at'],end=at),
                data_sha256={arm:provenance[str(row[0])]['sha256']for arm,row in snapshots.items()},
                fee_basis=fee_sha,funding_basis='FROZEN_NATIVE_SQLITE_AND_ORIGINAL_HISTORY',
                profit=frozen['metrics']['full_experiment_net'],max_drawdown=frozen['metrics'].get('drawdown_fraction','UNKNOWN'),generated_at=at)
            if current is not None:evidence['execution_fee_basis']=S.digest(current[1])
            if execution_probe is not None:
                evidence.update(execution_probe=execution_probe,comparison_checks=frozen['checks'])
            payload['evidence.json']=S.canonical(evidence);refs['source_refs']=dict(payload_refs,**{'evidence.json':freeze('evidence.json',payload['evidence.json'])})

            E._need(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,179}',producer),'prepare_producer')
            kwargs=dict(package_id=producer+'-forward-'+checkpoint[:32],not_after=not_after,
                producer_id=producer,package_version=package_version,strategy_class=strategy_class,files=payload,
                outbox_metadata=dict(kind='NATIVE_FORWARD_PAPER_TEST_PACKAGE',producer_id=producer,experiment_id=E.EXPERIMENT,
                    origin_trial_record_id=E.ORIGIN,checkpoint_id=checkpoint,not_after=not_after,
                    strategy_class=strategy_class,timeframe='1m',**refs))
            final_inputs={k:(str(directory/Path(v).name)if k in PATHS and v is not None else v)for k,v in inputs.items()}
            os.rename(stage,directory);stage=None;created_final=True;S.sync_directory(parent)
            final=E.read_plan(**final_inputs,profit_for=profit_for)
            E._need(final['state']==ready and final['validation']==frozen['validation'],'prepare_final_recheck_failed')
            record=dict(schema_version=1,publish_kwargs={k:v for k,v in kwargs.items()if k!='files'},
                files=allfiles,read_plan_inputs=final_inputs)
            record['body_sha256']=S.digest(record)
            S.exclusive(directory/'PREPARED.json',S.canonical(record));completed=True
            result=_completed(root,directory,package_version,strategy_class,producer,checkpoint);result['reused']=False
    except Exception as error:
        result['missing'].append('required_field:'+str(error.args[0])if isinstance(error,KeyError)else
            str(error)if isinstance(error,(E.MissingOriginal,ValueError))else type(error).__name__)
    finally:
        leftover=stage if stage is not None else directory if created_final and not completed and not(directory/'PREPARED.json').exists()else None
        if leftover is not None:
            try:shutil.rmtree(leftover)
            except OSError as error:result['missing'].append('prepare_cleanup:'+type(error).__name__)
    return result
