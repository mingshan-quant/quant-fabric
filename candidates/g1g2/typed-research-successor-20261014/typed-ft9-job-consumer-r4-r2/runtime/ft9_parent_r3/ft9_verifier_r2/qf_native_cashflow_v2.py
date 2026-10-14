"""Explicit 2026.9 minified native BT export arithmetic, never an authority.

Reuses the SHA-bound version-neutral Decimal trade arithmetic and bounded
parsers. Never invokes the legacy version gate or rewrites the old request.
Full Order.to_json histories, partial fills/adjustments and real funding-data
completeness are outside this finite contract and fail closed.
"""
from decimal import Context, Decimal, DecimalException, localcontext
import hashlib
import json
from pathlib import Path

import qf_research_cashflow as legacy

SCHEMA='cashflow_evidence_v2'
LEGACY_SHA='bd4d0960a2b93b692e20adf639c263fc1b561ad25475e51530a2e9a9a124ba5b'
PROFILE={
    'freqtrade_version':'2026.9',
    'source_commit':'1f394eaebc2f46a83d26971388628707802f8602',
    'trade_model_sha256':'0967c4702b0b57e8fdabeb915d205a7fcfca43b5a224708660b733b7260931c6',
    'exchange_sha256':'d37a2ed3eeb1b27ea20d154188f3098489e2f578a8143b54894d9929543dfbfb',
    'backtesting_sha256':'1b185dfe44e5b0cbab0f2e35fae8c6f545c9aa987d556cd019bea1bd8880bfd1',
}
ORDER_KEYS={'amount','safe_price','ft_is_entry','ft_order_side','ft_order_tag','order_filled_timestamp','cost'}

def require(ok,code,field,status='INVALID'):
    if not ok:raise legacy.CashflowError(code,field,status)

def _contract(params):
    require(type(params) is dict and params.get('require_trade_cashflows') is True,'explicit_activation_required','require_trade_cashflows')
    require(params.get('freqtrade_version')=='2026.9','new_request_required','params.freqtrade_version','MISMATCH')
    c=params.get('cashflow_evidence_contract')
    expected=dict(schema=SCHEMA,evidence_class='development',freqtrade_version='2026.9',
        source_commit=PROFILE['source_commit'],amount_semantics='freqtrade_base_currency',
        position_model='single_entry_single_exit',export_order_profile='native_bt_data_columns_minified',
        funding_basis='native_signed_trade_aggregate_positive_income_added_once')
    allowed=set(expected)|{'market_type','stake_currency','max_trades','fee_rate_per_leg','slippage','preregistered_stress'}
    require(type(c) is dict,'contract_required','cashflow_evidence_contract','UNKNOWN')
    require(set(c)==allowed,'contract_fields_mismatch','cashflow_evidence_contract')
    for k,v in expected.items():require(c[k]==v,'unsupported_contract_semantics',k,'UNKNOWN')
    require(c['market_type'] in ('spot','futures'),'unsupported_market','market_type','UNKNOWN')
    legacy._text(c['stake_currency'],'stake_currency',24);legacy._integer(c['max_trades'],'max_trades',1)
    legacy._num(c,'fee_rate_per_leg','contract',Decimal(0),Decimal(1))
    slip=c['slippage'];stress=c['preregistered_stress']
    require(type(slip) is dict and set(slip)=={'open_rate','close_rate'},'slippage_contract_required','slippage','UNKNOWN')
    keys={'registration_id','open_slippage_rate','close_slippage_rate','additional_fee_rate','adverse_funding_rate_once'}
    require(type(stress) is dict and set(stress)==keys,'stress_contract_required','preregistered_stress','UNKNOWN')
    legacy._text(stress['registration_id'],'preregistered_stress.registration_id')
    for k in slip:legacy._num(slip,k,'slippage',Decimal(0),Decimal(1))
    for k in keys-{'registration_id'}:legacy._num(stress,k,'preregistered_stress',Decimal(0),Decimal(1))
    if c['market_type']=='spot':require(legacy._number(stress['adverse_funding_rate_once'],'stress.funding')==0,'spot_funding_stress','preregistered_stress')
    return c

def _build(export,strategy,params,report,runtime_version,runtime_identity):
    # The caller must acquire this audit from the same admitted installation;
    # these comparisons cannot authenticate that acquisition or task custody.
    require(runtime_version is not None,'runtime_audit_missing','runtime_version','UNKNOWN')
    require(runtime_version=='2026.9','runtime_version_mismatch','runtime_version','MISMATCH')
    require(type(runtime_identity) is dict,'runtime_audit_missing','runtime_identity','UNKNOWN')
    for k,v in PROFILE.items():
        require(k in runtime_identity and runtime_identity[k] is not None,'runtime_audit_missing',k,'UNKNOWN')
        require(runtime_identity[k]==v,'runtime_source_mismatch',k,'MISMATCH')
    require(getattr(legacy,'__file__',None) is not None,'arithmetic_source_missing','legacy_source','UNKNOWN')
    require(hashlib.sha256(Path(legacy.__file__).read_bytes()).hexdigest()==LEGACY_SHA,'arithmetic_source_drift','legacy_source','MISMATCH')
    c=_contract(params);legacy._validate_tree(c)
    report['contract']=json.loads(legacy.canonical_bytes(c));report['contract_sha256']=hashlib.sha256(legacy.canonical_bytes(c)).hexdigest()
    require(type(export) is dict and type(export.get('strategy')) is dict and set(export['strategy'])=={strategy},'exact_strategy_required','strategy','UNKNOWN')
    native=export['strategy'][strategy];require(type(native) is dict,'strategy_object_required','strategy')
    if 'freqtrade_version' in native:require(native['freqtrade_version']=='2026.9','native_version_mismatch','freqtrade_version','MISMATCH')
    trades=native.get('trades');require(type(trades) is list,'trade_collection_required','trades','UNKNOWN')
    report['count']['observed']=len(trades)
    require(len(trades)<=c['max_trades'],'trade_limit_exceeded','trades')
    declared=legacy._integer(native.get('total_trades'),'total_trades');report['count']['declared']=declared
    require(declared==len(trades),'trade_count_mismatch','total_trades','MISMATCH')
    legacy._validate_tree(native)
    report['input_sha256']=hashlib.sha256(legacy.canonical_bytes({'strategy_name':strategy,'strategy':native},legacy.MAX_EXPORT_BYTES)).hexdigest()
    report['strategy']=legacy._text(strategy,'strategy_name')
    for k,v in [('trading_mode',c['market_type']),('stake_currency',c['stake_currency'])]:require(native.get(k)==v,'strategy_context_mismatch',k,'MISMATCH')
    native_total=legacy._num(native,'profit_total_abs','strategy');totals={k:Decimal(0) for k in legacy.SUM_FIELDS}
    rows=[];transactions=[];seen=set()
    for i,trade in enumerate(trades):
        require(type(trade) is dict and type(trade.get('orders')) is list,'complete_order_export_required',f'trades[{i}].orders','UNKNOWN')
        # Minified native exports intentionally omit per-order funding. The
        # signed trade aggregate is authoritative once; neither omit/drift an
        # actually supplied order history nor reinterpret None as fee=0.
        for order in trade['orders']:
            require(type(order) is dict and not(set(order)-ORDER_KEYS),'unsupported_order_export_profile',f'trades[{i}].orders','UNKNOWN')
        row,events,values=legacy._trade(trade,i,c)
        identity=(row['pair'],row['direction'],row['open_timestamp'],row['close_timestamp'])
        require(identity not in seen,'duplicate_trade',f'trades[{i}]','MISMATCH');seen.add(identity)
        rows.append(row);transactions.extend(events)
        for k in totals:totals[k]+=values[k]
    longs=sum(r['direction']=='long' for r in rows)
    for k,n in [('trade_count_long',longs),('trade_count_short',len(rows)-longs)]:
        if k in native:require(legacy._integer(native[k],k)==n,'trade_count_mismatch',k,'MISMATCH')
    legacy._summary_counts(native,trades,declared)
    if 'strategy_comparison' in export:
        comp=export['strategy_comparison'];require(type(comp) is list and len(comp)<=512,'strategy_comparison_invalid','strategy_comparison')
        matches=[x for x in comp if type(x) is dict and x.get('key')==strategy]
        require(len(matches)==1 and legacy._integer(matches[0].get('trades'),'strategy_comparison.trades')==declared,'trade_count_mismatch','strategy_comparison','MISMATCH')
    delta=totals['native_profit_abs']-native_total;mismatches=[r['trade_index'] for r in rows if not r['native_reconciliation_ok']]
    if abs(delta)>legacy.NATIVE_TOLERANCE or (not trades and native_total!=0):report['errors'].append({'code':'native_aggregate_mismatch','field':'profit_total_abs'})
    if mismatches:report['errors'].append({'code':'native_trade_mismatch','trade_indices':mismatches})
    report.update(trades=rows,transactions=transactions,totals={{'gross_price_pnl':'price_pnl','funding_cashflow':'funding_pnl'}.get(k,k):legacy._decimal_text(v) for k,v in totals.items()},complete=True,
        reconciliation={'native_aggregate_delta':legacy._decimal_text(delta),'all_trades_agree':not mismatches,'aggregate_agrees':abs(delta)<=legacy.NATIVE_TOLERANCE and (bool(trades) or native_total==0)})
    report['totals'].update(fees=legacy._decimal_text(totals['fee_open']+totals['fee_close']),slippage_cost=legacy._decimal_text(totals['slippage_open']+totals['slippage_close']))
    report['count'].update(emitted=len(rows),transactions=len(transactions));report['valid']=not report['errors'];report['status']='VALID' if report['valid'] else 'MISMATCH'

def build_cashflow_evidence_v2(export,strategy,params,*,runtime_version,runtime_identity):
    report=legacy._base_report()
    report.update(schema=SCHEMA,implementation_version='2.0.0-candidate',source=dict(PROFILE),legacy_arithmetic_sha256=LEGACY_SHA,
        export_order_profile='native_bt_data_columns_minified',legacy_contract_reinterpreted=False,
        runtime_execution='NOT_AUTHENTICATED_BY_PURE_CHECK',custody='EXTERNAL_SOURCE_TASK_ARCHIVE_BINDING_REQUIRED',
        independent_acceptance=False,formal_acceptance=False,live_trading_authorized=False,
        qualification='CANDIDATE_ARITHMETIC_ONLY_NOT_ECONOMIC_ADMISSION')
    try:
        with localcontext(Context(prec=256)):_build(export,strategy,params,report,runtime_version,runtime_identity)
    except legacy.CashflowError as e:
        report.update(status=e.status,valid=False,complete=False,errors=[{'code':e.code,'field':e.field}],trades=[],transactions=[],totals=None)
        report['count']['emitted']=0
    except (DecimalException,ValueError,TypeError,KeyError,AttributeError,RecursionError,OverflowError,OSError):
        report.update(status='INVALID',valid=False,complete=False,errors=[{'code':'malformed_or_unreadable_input','field':'export_contract_or_source'}],trades=[],transactions=[],totals=None)
        report['count']['emitted']=0
    try:payload=legacy.canonical_bytes(report)
    except legacy.CashflowError:
        report.update(status='INVALID',valid=False,complete=False,errors=[{'code':'report_byte_limit','field':'report'}],trades=[],transactions=[],totals=None);report['count']['emitted']=0;payload=legacy.canonical_bytes(report)
    report['canonical_sha256']=hashlib.sha256(payload).hexdigest();return report
