"""Isolated source replay: synthetic originals only; no sockets, venue or production files."""
from pathlib import Path
import copy
import json
import sys
import tempfile
from datetime import datetime, timezone
from decimal import Decimal

import os
SOURCE = Path(os.environ.get('QF_R52_SOURCE_ROOT', str(Path(__file__).resolve().parent / 'sources'))).resolve()
sys.path[:0] = [str(SOURCE), str(SOURCE / 'core/producer')]
import consume_feedback as F
import supply_core as S
import contract_v1 as C
from feedback_state import load as view
from executor import feedback_v1 as H
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def source_case(asset='USDT', engine='2026.11', complete=True):
    record = dict(producer_id='research-01', run_id='live-synthetic-r52',
        package_sha256='a'*64, strategy_class='SyntheticR52', pairs=['SOL/USDT:USDT'],
        mode='LIVE', account_gate_scope=dict(environment='LIVE', live_enabled=True),
        freqtrade_version_required=engine)
    trade = dict(id=1, strategy='SyntheticR52', pair='SOL/USDT:USDT', is_open=0,
        is_short=False, open_date='2026-12-01T00:00:00Z', close_date='2026-12-01T01:00:00Z',
        timeframe=60, fee_open_cost=77, fee_close_cost=88, fee_open_currency='USDT',
        fee_close_currency='USDT', close_profit_abs=999, funding_fees=-0.03, stake_amount=100)
    orders=[]
    for oid,side,at,price in [('1001','buy','2026-12-01T00:00:00Z',100),('1002','sell','2026-12-01T01:00:00Z',102)]:
        orders.append(dict(ft_trade_id=1, ft_pair=trade['pair'], order_id=oid, ft_order_side=side,
            filled=1, status='closed', ft_is_open=False, order_date=at, average=price))
    snapshot=dict(trades=[trade], orders=orders, source='native_freqtrade_sqlite_readonly')
    snapshot['snapshot_sha256']=S.digest(H.native_bytes({k:snapshot[k] for k in ('trades','orders')}))
    proofs={}
    for oid,price,fee,pnl,at in [('1001','100','0.04','0','2026-12-01T00:00:00Z'),('1002','102','0.0408','2','2026-12-01T01:00:00Z')]:
        proofs[oid]={'fills':[dict(qty='1',price=price,commission=fee,commissionAsset=asset,
            realizedPnl=pnl,time=int(datetime.fromisoformat(at.replace('Z','+00:00')).timestamp()*1000))]}
    control=dict(snapshot_sha256=snapshot['snapshot_sha256'],run_id=record['run_id'],
        package_sha256=record['package_sha256'],reconciliation='PASS',observed_at='2026-12-01T01:01:00Z',
        live_venue={'rounds':{'1':dict(complete=complete,orders=proofs,funding={'amount':'-0.03'})}})
    _,events=H.rounds(record,snapshot,control)
    if not events:return None
    raw=H.native_bytes(dict(record=record,snapshot=snapshot,control=control))
    payload=dict(owner_producer_id='research-01',source='native_round_v1',event=events[0],
        source_ref=dict(kind='research_feedback_sources_v1',sha256=S.digest(raw),bytes=len(raw)),
        original_record_sha256=S.digest(record),control_sha256=S.digest(H.native_bytes(control)))
    payload['round_execution']=H.round_execution(payload,raw)
    return payload


def page(payload):
    return dict(schema_version=1,producer_id='research-01',after_cursor=0,next_cursor=1,
        events=[dict(sequence=1,payload=payload)],has_more=False,ack_cursor=0,ack_allowed=True,
        deletion_enabled=False,unacknowledged_retention_days_at_least=7)


def comparison(root):
    value=dict(schema_version=1,rule=F.COMPARISON_RULE,package_sha256='a'*64,
        producer_id='research-01',family='trend',pair='SOL/USDT:USDT',strategy_class='SyntheticR52',
        engine='2026.10',timeframe_minutes=60,direction='LONG',minimum_comparable_rounds=30,
        reference_result_sha256='f'*64,item='1',baseline_economic_sufficient=False,
        expected_net_direction='POSITIVE',qualification='NOT_GRANTED',family_elimination=False,
        declared_at='2026-11-30T00:00:00Z',after_cursor=0,funding_provenance=None)
    S.atomic(F._comparison_path(root,'a'*64),value)


def run():
    outputs={}
    complete=source_case()
    actual=complete['round_execution']
    assert actual['engine']=='2026.11' and actual['net_profit']=='1.8892'
    assert actual['fees']=={'open':{'amount':'0.04','currency':'USDT'},'close':{'amount':'0.0408','currency':'USDT'}}
    assert actual['funding_fees']=='-0.03'
    outputs['actual_source_projection']=actual
    assert source_case(complete=False) is None
    outputs['unsettled_venue_proof']='NO_ROUND_EVENT'
    other=source_case(asset='BNB')
    assert other['round_execution']['net_profit']=='UNKNOWN'
    assert other['round_execution']['fees']['open']['currency']=='BNB'
    outputs['non_quote_fee_net']=other['round_execution']['net_profit']
    with tempfile.TemporaryDirectory(prefix='r52-feedback-') as td:
        root=Path(td)
        report=F.receive_transport_page(root,S.canonical(page(complete)),0)
        state=view(root)
        decision=next(iter(state['successor_followups'].values()))
        assert decision['status']=='NO_CHANGE' and decision['reason']=='FROZEN_COMPARISON_NOT_REGISTERED'
        assert decision['native_net_profit']=='1.8892'
        signer=Ed25519PrivateKey.generate()
        raw=F.transport_ack_request(root,signer)
        assert raw==F.transport_ack_request(root,signer)
        unsigned={k:v for k,v in json.loads(raw).items() if k!='signature'}
        receipt=dict(schema_version=1,domain='qf.research.feedback.ack.v1',producer_id='research-01',
            receipt_id='feedback-ack-'+S.digest(C.canonical_bytes(unsigned)),through_cursor=1,ack_cursor=1,
            scope_sha256=S.digest(C.canonical_bytes(sorted(F.TRANSPORT_OWNERS))),received_at='2026-12-02T19:00:00Z',live=False)
        F.confirm_transport_ack(root,C.canonical_bytes(receipt))
        assert F.transport_cursor(root)['remote_ack_cursor']==1
        outputs['2026_11_without_comparison']={'report':report,'decision':decision,'ack_cursor':1,
            'same_signed_retry':True,'successor_count':len(F.native_followup_requests(root))}
    with tempfile.TemporaryDirectory(prefix='r52-old-comparison-') as td:
        root=Path(td);comparison(root)
        F.receive_transport_page(root,S.canonical(page(complete)),0)
        decision=next(iter(view(root)['successor_followups'].values()))
        assert decision['reason']=='COMPARABLE_NATIVE_FIELDS_INSUFFICIENT'
        assert decision['native_net_profit']=='1.8892'
        outputs['2026_11_against_2026_10_comparison']=decision
    unsupported=copy.deepcopy(complete);unsupported['round_execution']['engine']='2026.12'
    try:F.validate_transport_page(page(unsupported),0)
    except ValueError as exc: outputs['2026_12_runtime_contract']=str(exc)
    else:raise AssertionError('unfrozen engine unexpectedly accepted')
    # Algebra only; the source tree has no adopted multi-rule target interface.
    proposals={'alpha_A':Decimal('5'),'alpha_B':Decimal('-2')}
    target=sum(proposals.values());confirmed=Decimal('2');open_remaining=Decimal('1')
    assert target-confirmed-open_remaining==0
    outputs['net_target_algebra_only']={'target':str(target),'confirmed':str(confirmed),
        'open_remaining':str(open_remaining),'new_quantity':str(target-confirmed-open_remaining),
        'unknown_order_rule':'INSPECT_ORIGINAL_NOT_SUBMIT','attribution':'FROZEN_ALLOCATION_NOT_VENUE_RULE_FILL'}
    return outputs


if __name__=='__main__':
    print(json.dumps(run(),ensure_ascii=False,indent=2))
