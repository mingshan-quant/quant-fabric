"""Rebuild an analysis plan from original terminal and frozen native inputs.

Preparation does not reserve an item, authenticate a receipt or grant trading.
"""
import hashlib
import json
from decimal import Decimal, InvalidOperation
from producer import fine_analysis_bridge as Bridge, runtime_context_v1 as R


def prepare(root, experiment_id, input_version, *, minimum_trades=1):
    """Make a typed, deterministic plan; preserve original request identity."""
    request=Bridge.request_for_terminal(root,experiment_id,minimum_trades=minimum_trades)
    body={k:v for k,v in request.items() if k not in ('request_id','isolated_originals','selection_minimum_trades')}
    if Bridge.F.digest(body)!=request['request_id'] or request.get('economic_qualification')!='NOT_GRANTED':
        raise ValueError('fine_analysis_request_identity')
    context=R.local_context(root,input_version)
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
    source=prepared['strategy_source'].encode('utf-8')
    if hashlib.sha256(source).hexdigest()!=prepared['identity']['strategy_sha256']:
        raise ValueError('fine_analysis_source_changed')
    identity=dict(schema='qf.fine-analysis-plan.v1',request_id=request['request_id'],
                  registration_record_id=request['registration_record_id'],result_record_id=request['result_record_id'],
                  terminal_record_id=request['terminal_record_id'],packet_sha256=request['packet_sha256'],
                  original_strategy_sha256=request['strategy_sha256'],strategy_sha256=hashlib.sha256(source).hexdigest(),
                  input_version=input_version,prepared_plan_id=prepared['plan_id'],timerange=request['timerange'],
                  economic_timerange=window['economic_interval'],
                  fee_multiplier=request['fee_multiplier'],profile=label)
    plan_id=Bridge.F.digest(identity)
    return dict(plan_id=plan_id,identity=identity,request=body,strategy_source=source.decode('utf-8'),
                state='PREPARED_UNREGISTERED',qualification='NOT_GRANTED',writer='NOT_CONNECTED',
                cost_binding='FEE_PER_SIDE_VERIFIED_FUNDING_UNVERIFIED',pit_provenance='UNVERIFIED')
