"""Rebuild an analysis plan from original terminal and frozen native inputs.

Preparation does not reserve an item, authenticate a receipt or grant trading.
"""
import hashlib
import json
from decimal import Decimal, InvalidOperation
from producer import fine_analysis_bridge as Bridge, runtime_context_v1 as R


def _generic_diagnostic_sources(root, *, activity=False):
    import supply_core as S
    names=(
        ('producer/expression_generic_analysis_child_v1.py','producer/expression_snapshot_v1.py',
         'producer/backtest_observation.py','producer/node_runtime_v1.py','producer/analysis_gate_v1.py',
         'producer/research_funding_clock.py','producer/funding_source_lineage_v1.py','runner/research_item.py'))
    if activity:names+=('producer/expression_generic_activity_v1.py','producer/expression_inputs_v1.py')
    return {name:S.file_hash(R.C._safe(root,name)) for name in names}


def _funding_lineage(context):
    """Tie replay pages to original index or verified deterministic parent pages."""
    raw=context['expression_originals']['funding_index']
    if hashlib.sha256(raw).hexdigest()!='c7382e799dda09488f8c98b857487496fc6ccb17879fde679138ac1ddd0f5406':
        raise ValueError('fine_analysis_funding_index_changed')
    index=json.loads(raw);pairs=context['research_configuration']['pairs']
    from producer.research_funding_clock import make_binding
    binding=make_binding(context['config']['datadir'],context['manifest'],pairs)
    direct=derived=0
    for pair in pairs:
        symbol=pair.split('/')[0]+'USDT';record=binding['pairs'][pair]
        if record.get('time_resolution_contract')!='EXACT_MS_V1':
            raise ValueError('fine_analysis_funding_clock_changed')
        pins={(p['sha256'],p['bytes']) for p in index[symbol]}
        for page in record['pages']:
            if (page['sha256'],page['bytes']) in pins:direct+=1;continue
            parent=record.get('archive_parent')
            if (type(parent) is not dict or parent['index']['sha256']!=hashlib.sha256(raw).hexdigest()
                    or (parent['page']['sha256'],parent['page']['bytes']) not in pins):
                raise ValueError('fine_analysis_funding_parent_changed')
            derived+=1
    return {'pairs':len(pairs),'direct_pages':direct,'derived_pages':derived,
            'funding_index_sha256':hashlib.sha256(raw).hexdigest(),'event_clock':'EXACT_MS_V1'}


def prepare(root, experiment_id, input_version, *, minimum_trades=1):
    """Make a typed, deterministic plan; preserve original request identity."""
    request=Bridge.request_for_terminal(root,experiment_id,minimum_trades=minimum_trades)
    body={k:v for k,v in request.items() if k not in ('request_id','isolated_originals','selection_minimum_trades')}
    if Bridge.F.digest(body)!=request['request_id'] or request.get('economic_qualification')!='NOT_GRANTED':
        raise ValueError('fine_analysis_request_identity')
    context=R.local_context(root,input_version)
    generic=context.get('research_configuration',{}).get('research_expression_generic')
    if generic is not None:
        from datetime import datetime, timezone
        import supply_core as S
        if generic['experiment_id']!=experiment_id or request.get('fee_multiplier')!=2:
            raise ValueError('fine_analysis_generic_original_changed')
        start,end=context['manifest']['identity']['timerange'].split('-')
        to_epoch=lambda day:str(int(datetime.strptime(day,'%Y%m%d').replace(tzinfo=timezone.utc).timestamp()))
        expected_start=to_epoch(start);expected_end=to_epoch(end)
        if generic.get('schema') in ('qf.expression-research-source.v2','qf.expression-research-source.v3'):
            import input_versions as I
            cutoff=I._analysis_cutoff(context['manifest'],int(expected_end)*1000)
            expected_end=str(cutoff//1000)
        if generic.get('schema')=='qf.expression-research-source.v3':
            from pathlib import Path
            packet_path=Path(root)/'freeze'/'coarse-books'/generic['packet_sha256']/'PACKET.json'
            if packet_path.is_symlink() or not packet_path.is_file() or S.file_hash(packet_path)!=generic['packet_sha256']:
                raise ValueError('fine_analysis_generic_original_changed')
            packet=json.loads(packet_path.read_bytes());points=packet.get('rebalance_points')
            if (type(points)is not list or not points or type(points[0])is not dict
                    or points[0].get('decision_candle_open_ms')!=(int(expected_start)-3600)*1000
                    or points[0].get('executable_open_ms')!=int(expected_start)*1000):
                raise ValueError('fine_analysis_generic_start_changed')
            expected_start=str(int(expected_start)-3600)
        if request['timerange']!=expected_start+'-'+expected_end:
            raise ValueError('fine_analysis_window_or_cost_changed')
        catalogue=R._fresh_catalogue(root,context);members=catalogue['identity']['members']
        if len(members)!=1 or members[0].get('research_expression_generic') is not True:
            raise ValueError('fine_analysis_catalogue_identity')
        native=R._fresh_candidate(root,context,catalogue,members[0],S.state_locked(root),R._fresh_history(root))
        diagnostic_sources=_generic_diagnostic_sources(root,activity=generic.get('schema')=='qf.expression-research-source.v3')
        identity=dict(schema='qf.fine-analysis-plan.v3',diagnostic_sources=diagnostic_sources,request_id=request['request_id'],
            registration_record_id=request['registration_record_id'],result_record_id=request['result_record_id'],
            terminal_record_id=request['terminal_record_id'],packet_sha256=request['packet_sha256'],
            original_strategy_sha256=request['strategy_sha256'],strategy_sha256=native['strategy_sha256'],
            input_version=input_version,prepared_plan_id=native['plan_id'],timerange=request['timerange'],
            economic_timerange=context['manifest']['identity']['timerange'],fee_multiplier=2,profile=members[0]['legacy_param_id'])
        return dict(plan_id=Bridge.F.digest(identity),identity=identity,request=body,strategy_source=native['strategy_source'],
            state='PREPARED_UNREGISTERED',qualification='NOT_GRANTED',writer='NOT_CONNECTED',
            cost_binding='FEE_AND_FUNDING_SOURCE_BOUND',pit_provenance='UNVERIFIED',
            historical_dedup=native['historical_dedup'])
    if context.get('research_configuration',{}).get('research_expression_b') is not True:
        raise ValueError('fine_analysis_profile_unsupported')
    originals=context.get('expression_originals',{})
    packet=originals.get('packet')
    if type(packet) is not bytes or hashlib.sha256(packet).hexdigest()!=request['packet_sha256']:
        raise ValueError('fine_analysis_original_packet_changed')
    raw_config=originals.get('config')
    if type(raw_config) is not bytes or hashlib.sha256(raw_config).hexdigest()!=request.get('execution_config_sha256'):
        raise ValueError('fine_analysis_original_config_changed')
    try:
        original_fee=json.loads(raw_config)['fee']
        native_fee=context['research_configuration']['fee_per_side']
        if type(original_fee) not in (int,float) or type(native_fee) not in (int,float):raise ValueError('bad fee type')
        fee=Decimal(str(original_fee)); base_fee=Decimal(str(native_fee))
        if not fee.is_finite() or not base_fee.is_finite() or base_fee<0 or fee!=base_fee*2:
            raise ValueError('fee mismatch')
    except (ValueError,KeyError,TypeError,InvalidOperation) as exc:
        raise ValueError('fine_analysis_fee_changed') from exc
    catalogue=R._fresh_catalogue(root,context)
    variant=context['research_configuration'].get('research_expression_variant')
    label='QFExpressionPanelF8' if variant=='F8_DECISION_ONLY_V1' else 'QFExpressionPanel'
    members=[m for m in catalogue.get('identity',{}).get('members',[]) if m.get('legacy_param_id')==label]
    if len(members)!=1:raise ValueError('fine_analysis_catalogue_identity')
    prepared=R._expression_b_prepared_plan(context,catalogue,members[0])
    from producer.node_runtime_v1 import _expression_b_window
    window=_expression_b_window(prepared['identity']['economic']['timerange'])
    if request.get('fee_multiplier')!=2 or window['execution_interval']!=request['timerange']:
        raise ValueError('fine_analysis_window_or_cost_changed')
    funding=_funding_lineage(context)
    source=prepared['strategy_source'].encode('utf-8')
    if hashlib.sha256(source).hexdigest()!=prepared['identity']['strategy_sha256']:
        raise ValueError('fine_analysis_source_changed')
    scientific_identity=dict(schema='qf.fine-analysis-science.v1',profile=label,
        packet_sha256=request['packet_sha256'],structural=prepared['identity']['structural'],
        economic=prepared['identity']['economic'],
        evaluation={k:v for k,v in prepared['identity']['evaluation'].items() if k!='budget'})
    identity=dict(schema='qf.fine-analysis-plan.v1',scientific_identity_sha256=Bridge.F.digest(scientific_identity),
                  request_id=request['request_id'],
                  registration_record_id=request['registration_record_id'],result_record_id=request['result_record_id'],
                  terminal_record_id=request['terminal_record_id'],packet_sha256=request['packet_sha256'],
                  original_strategy_sha256=request['strategy_sha256'],strategy_sha256=hashlib.sha256(source).hexdigest(),
                  input_version=input_version,prepared_plan_id=prepared['plan_id'],timerange=request['timerange'],
                  economic_timerange=window['economic_interval'],
                  fee_multiplier=request['fee_multiplier'],profile=label)
    plan_id=Bridge.F.digest(identity)
    return dict(plan_id=plan_id,identity=identity,request=body,strategy_source=source.decode('utf-8'),
                state='PREPARED_UNREGISTERED',qualification='NOT_GRANTED',writer='NOT_CONNECTED',
                cost_binding='FEE_AND_FUNDING_SOURCE_BOUND',funding=funding,pit_provenance='UNVERIFIED')


def verify_pit(root, experiment_id, input_version, manifest_path, *, minimum_trades=1):
    """Recompute archived bar projection; this does not establish manifest authority."""
    from pathlib import Path
    from producer import expression_pit_lineage_v1 as Pit
    plan=prepare(root,experiment_id,input_version,minimum_trades=minimum_trades)
    context=R.local_context(root,input_version)
    if context.get('research_configuration',{}).get('research_expression_generic') is not None:
        import continuing_plan as C
        descriptor=context['research_configuration']['research_expression_generic']
        expected=C._safe(root,descriptor['funding_index_path'])
        if Path(manifest_path).resolve(strict=True)!=expected:
            raise ValueError('fine_analysis_generic_index_changed')
        binding=C.research_pair(context,context['research_configuration']['pairs'][0])['expression_research_binding']
        return dict(plan_id=plan['plan_id'],lineage=binding['identity'],pit_projection='PACKET_BOUND',
            manifest_authority='UNVERIFIED',input_fingerprint_authority='UNVERIFIED',
            writer='NOT_CONNECTED',qualification='NOT_GRANTED')
    originals=context['expression_originals']
    profile=originals['profile'];profile=json.loads(profile) if type(profile) is bytes else profile
    if type(profile) is not dict:raise ValueError('fine_analysis_pit_profile')
    pins=profile['pins']
    packet=json.loads(originals['packet']);data_root=Path(context['config']['datadir']).resolve(strict=True)
    futures={}
    for symbol in packet['pool']:
        pair=symbol[:-4]+'/USDT:USDT';name=pair.replace('/','_').replace(':','_')+'-1h-futures.json'
        path=data_root/'futures'/name
        if path.is_symlink() or not path.is_file() or path.resolve()!=path:
            raise ValueError('fine_analysis_pit_futures_changed')
        futures[name]=path.read_bytes()
    result=Pit.validate(manifest_path,originals['packet'],futures,originals['pit'],originals['source'],
        manifest_sha256=pins['manifest'],packet_sha256=pins['packet'],pit_sha256=pins['pit'],
        strategy_sha256=pins['original_source'])
    if result['lineage_sha256']!=profile['pit_lineage_sha256']:
        raise ValueError('fine_analysis_pit_lineage_changed')
    return dict(plan_id=plan['plan_id'],lineage=result,pit_projection='VERIFIED',
                manifest_authority='UNVERIFIED',input_fingerprint_authority='UNVERIFIED',
                writer='NOT_CONNECTED',qualification='NOT_GRANTED')
