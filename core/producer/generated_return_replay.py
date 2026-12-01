"""Original four-pair paper registration and per-opportunity cost observations."""
import json
import os
import re
import sqlite3
import stat
from contextlib import closing
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import continuing_plan as C
import supply_core as S
from producer import generated_return_probe as G
from producer import freqai_research as F


KIND = 'FROZEN_GENERATED_RETURN_PAPER_V2'
WAIT_CLOSE = 'WAIT_RETURN_PAPER_CLOSE'
_DIR = 'freeze/forward/generated_return_inputs/'


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def seal(root, registration, originals):
    # Store the six exact verified objects once per identity. The native
    # paper DB stays with its existing owner and is read only after a round.
    raw = S.canonical(dict(registration=registration.decode(),
                           originals={k: v.decode() for k, v in originals.items()}))
    digest = S.digest(raw)
    ref = dict(path=_DIR+digest+'.json', sha256=digest, bytes=len(raw))
    S.exclusive(C._safe(root, ref['path']), raw)
    return ref


def checked_quote(raw, scope, producer, pairs, at):
    if isinstance(scope,dict) and scope.get('mode') == 'ROOT_REGISTERED_PROBE_V1':
        need(set(scope) == {'schema_version','mode','producer_id','account_scope','reader_source_commit',
                            'pairs','plan_sha256','plan_valid_until'} and type(scope['schema_version']) is int
             and scope['schema_version']==2 and scope['producer_id']==producer and scope['pairs']==pairs
             and isinstance(scope['plan_sha256'],str) and re.fullmatch('[0-9a-f]{64}',scope['plan_sha256']),
             'generated_return_current_commission_scope')
        scope={k:scope[k] for k in ('account_scope','reader_source_commit')}
    doc = F._commission_document(raw)
    need(set(doc)=={'schema_version','producer_id','account_scope','reader_source_commit','valid_until','original_sources'}
         and type(doc['schema_version']) is int and doc['schema_version']==1 and doc['producer_id']==producer
         and type(scope) is dict and set(scope)=={'account_scope','reader_source_commit'}
         and type(scope['account_scope']) is list and len(scope['account_scope'])==3
         and scope['account_scope'][:2]==['LIVE','binance'] and all(type(k) is str and k for k in scope['account_scope'])
         and re.fullmatch('[0-9a-f]{40}',scope['reader_source_commit'])
         and type(doc['original_sources']) is list and doc['original_sources']
         and doc['account_scope']==scope['account_scope'] and type(doc['reader_source_commit']) is str
         and re.fullmatch('[0-9a-f]{40}',doc['reader_source_commit']),'generated_return_current_commission_scope')
    _, observed = F._commission_rates(raw)
    missing = []
    for ref in doc['original_sources']:
        need(F._commission_utc(ref['received_at'])<=at, 'generated_return_current_commission_future')
    if at >= F._commission_utc(doc['valid_until']):
        missing.append('generated_return_current_commission_expired')
    for pair in pairs:
        if pair in observed:
            F._commission_tariff_roles(raw,pair)
        else:
            missing.append('generated_return_current_commission_missing:'+pair)
    # A different reader can be a normal handover only after the same-account
    # packet, its timestamps and its original tariff rows have been validated.
    need(doc['reader_source_commit']==scope['reader_source_commit'],'generated_return_current_commission_reader_source')
    return doc, missing


def originals_for(root, ref):
    need(type(ref) is dict and set(ref) == {'path','sha256','bytes'}
         and re.fullmatch('[0-9a-f]{64}',ref['sha256'])
         and ref['path'] == _DIR+ref['sha256']+'.json' and type(ref['bytes']) is int
         and 0 < ref['bytes'] <= 1_000_000, 'return_replay_original_ref')
    path = C._safe(root, ref['path'])
    need(path.stat().st_size == ref['bytes'], 'return_replay_original_bound')
    raw = path.read_bytes()
    need(S.digest(raw) == ref['sha256'], 'return_replay_original_changed')
    value = json.loads(raw)
    prereg = value['registration'].encode()
    originals = {k:v.encode() for k,v in value['originals'].items()}
    row = json.loads(prereg)
    scope = row['result']['execution_cost_sampling']
    source = G.render(prereg, originals, expected_prereg_sha256=S.digest(prereg),
                      authorization_source=scope['authorization_source']).encode()
    return row, originals, source


def fields(root, identity, ref, declared_at):
    """Recompute frozen semantics from originals and the same signed package."""
    row, originals, source = originals_for(root, ref)
    trial = row['result']
    engine = G.registered_probe_engine(trial)
    cfg = json.loads(originals['config.json'])
    paper = json.loads(originals['strategies/FORWARD.json'])
    directory = C._safe(root, identity['package_directory'])
    manifest = S.load(directory/'manifest.json')
    evidence = S.load(directory/'evidence.json')
    fragment = S.load(directory/'config_fragment.json')
    marker = C._safe(root, identity['prepared_ref']['path'])
    need(S.file_hash(marker) == identity['prepared_ref']['sha256'], 'return_replay_prepared_changed')
    record = S.load(marker)
    deploy_ref = record['publish_kwargs']['outbox_metadata']['deployment_ref']
    deploy = C._safe(root, deploy_ref['path'])
    deployment = S.load(deploy)
    need(S.file_hash(deploy) == deploy_ref['sha256'] and deployment.get('generated_return_replay_ref') == ref,
         'return_replay_deployment_changed')
    need(S.file_hash(directory/'manifest.json') == identity['manifest_file_sha256']
         and S.digest({k:v for k,v in manifest.items() if k!='signature'}) == identity['package_sha256']
         and manifest['strategy_class'] == identity['strategy_class'] == G.STRATEGY_CLASS
         and manifest['producer_id'] == identity['producer_id']
         and set(manifest['files']) == {'strategy.py','params.json','evidence.json','config_fragment.json'},
         'return_replay_manifest_changed')
    for name,pin in manifest['files'].items():
        file = C._safe(root,str((directory/name).relative_to(root)))
        need(file.stat().st_size == pin['bytes'] and S.file_hash(file) == pin['sha256'], 'return_replay_package_changed')
    probe = evidence.get('execution_probe')
    scope = trial['execution_cost_sampling']
    fee = deployment['execution_fee_quote']
    pin = evidence['execution_fee_basis']
    need(re.fullmatch('[0-9a-f]{64}',pin) and pin==fee['sha256'] and fee['source_ref']==_DIR+pin+'.fee'
         and deployment['execution_commission_read']==evidence['execution_commission_read'],
         'return_replay_package_quote_binding')
    fee_path = C._safe(root,fee['source_ref'])
    need(0 < fee_path.stat().st_size <= 50000, 'return_replay_package_quote_bound')
    fee_raw = fee_path.read_bytes()
    need(S.digest(fee_raw)==pin,'return_replay_package_quote_changed')
    _, gaps = checked_quote(fee_raw,evidence['execution_commission_read'],identity['producer_id'],
                            trial['pairs'],_utc(declared_at))
    need(not gaps, 'return_replay_package_quote_unavailable')
    need(probe == dict(purpose=scope['purpose'],source=scope['authorization_source'],
                        experiment_id=row['experiment_id'],origin_trial_record_id=row['record_id'])
         and evidence.get('generated_return_replay_ref') == ref and evidence.get('formal_qualification') == 'NOT_GRANTED'
         and evidence.get('qualification') == scope['purpose']
         and evidence.get('experiment_id') == row['experiment_id'] and evidence.get('origin_trial_record_id') == row['record_id']
         and deployment.get('freqtrade_version') == evidence.get('freqtrade_version') == engine
         and evidence.get('timeframe') == '1h'
         and fragment['pairs'] == trial['pairs'] and fragment['timeframe'] == '1h'
         and fragment.get('trading_mode') == 'futures' and fragment.get('margin_mode') == 'isolated'
         and S.digest(source) == identity['strategy_sha256'] and (directory/'strategy.py').read_bytes() == source,
         'return_replay_strategy_or_evidence_binding')
    uri = cfg['db_url']
    need(re.fullmatch(r'sqlite:////papers/return1h-[0-9a-f]{64}/trades\.dryrun\.sqlite', uri),
         'return_replay_paper_database_binding')
    return dict(schema_version=1, rule=KIND, registration_scope='NEW_PACKAGE_PRIOR_UPLOAD',
                producer_id=manifest['producer_id'], pair=trial['pairs'][0], execution_pairs=trial['pairs'],
                direction='LONG', timeframe='1h', timeframe_minutes=60, engine=engine,
                qualification='NOT_GRANTED', family_elimination=False, Hub_action=False,
                comparison_scope='SINGLE_SHARED_PAPER_SAME_PAIR_AND_ENTRY_HOUR_COSTS',
                entry_rule=trial['rule'], warmup_candles=paper['execution']['startup_candle_count'],
                order_types=paper['execution']['order_types'], paper_unfilledtimeout=paper['execution']['unfilledtimeout'],
                pending_entry_policy=paper['pending_entry_policy'], late_fill_policy=paper['late_fill_policy'],
                sampling=scope, sample_plan=trial['sample_plan'], paper_end=paper['observation_end'],
                paper_database=uri.removeprefix('sqlite:///'), paper_freeze_sha256=trial['parent_paper']['freeze_sha256'],
                paper_config_sha256=trial['parent_paper']['config_sha256'], generated_return_replay_ref=ref)


def _utc(value, *, native=False):
    dt = datetime.fromisoformat(value.replace('Z','+00:00'))
    if native and dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    need(dt.tzinfo is not None, 'return_replay_clock')
    return dt.astimezone(timezone.utc)


def check_signing_arm(arm, digest, engine):
    """The package-specific signing witness is independent of the four-pair comparison book."""
    if engine == '2026.10':
        need(arm is None, 'return_replay_single_registered_paper_required')
        return
    from executor.account_native_client import paper_run_id
    need(engine == '2026.11' and type(arm) is dict and set(arm) == {'run_id', 'public_config_sha256'}
         and arm['run_id'] == paper_run_id(digest, engine)
         and type(arm['public_config_sha256']) is str
         and re.fullmatch('[0-9a-f]{64}', arm['public_config_sha256']), 'return_replay_package_shadow_binding')


def verify_rule(root, rule):
    keys = ('package_sha256','package_directory','manifest_file_sha256','producer_id',
            'strategy_class','strategy_sha256','prepared_ref')
    frozen = fields(root,{k:rule[k] for k in keys},rule['generated_return_replay_ref'],rule['declared_at'])
    need(all(rule.get(k)==v for k,v in frozen.items()), 'return_replay_rule_changed')
    arm = rule.get('shadow_arm')
    check_signing_arm(arm, rule['package_sha256'], frozen['engine'])
    if arm is not None:
        package = Path(rule['package_directory']).name
        signing = S.load(C._safe(root, 'freeze/forward_signing/'+package+'.json'))
        need(isinstance(signing, dict) and set(signing) == {'unsigned_manifest', 'shadow_arm'}
             and S.digest(signing['unsigned_manifest']) == rule['package_sha256'] and signing['shadow_arm'] == arm,
             'return_replay_package_shadow_binding')


def paper_round(rule, pair, slot):
    """Fetch the original SDK rows in one read transaction, preserving native IDs."""
    path = Path(rule['paper_database'])
    need(path == path.resolve(), 'return_replay_readonly_paper_book_missing')
    st = path.stat()  # A missing frozen mount can reappear on the next consumer tick.
    need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and os.statvfs(path).f_flag & os.ST_RDONLY,
         'return_replay_readonly_paper_book_missing')
    need(S.file_hash(path.parent/'strategies/FORWARD.json') == rule['paper_freeze_sha256']
         and S.file_hash(path.parent/'config.json') == rule['paper_config_sha256'], 'return_replay_paper_source_changed')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=0.2)) as db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        owner = db.execute('SELECT string_value FROM KeyValueStore WHERE key=?', ('qf_generated_return_owner',)).fetchall()
        need(len(owner)==1 and owner[0][0]==rule['paper_freeze_sha256'], 'return_replay_unbound_paper_book')
        start = slot.strftime('%Y-%m-%d %H:%M:%S')
        end = (slot+timedelta(hours=1)).strftime('%Y-%m-%d %H:%M:%S')
        rows = db.execute("""SELECT DISTINCT t.id FROM trades t JOIN orders o ON o.ft_trade_id=t.id
                WHERE t.pair=? AND t.strategy='QFFrozenReturnPaper' AND t.timeframe=60 AND t.is_short=0
                AND t.enter_tag='historical_delayed_closed_return' AND o.ft_pair=t.pair
                AND o.ft_order_side='buy' AND o.order_date>=? AND o.order_date<? LIMIT 2""", (pair,start,end)).fetchall()
        need(len(rows)==1, 'return_replay_paper_order_missing_or_ambiguous')
        trade = dict(db.execute("""SELECT id,pair,is_open,stake_currency,contract_size,open_date,close_date,exit_reason,close_profit_abs,
                     funding_fees,fee_open_cost,fee_close_cost,fee_open_currency,fee_close_currency
                     FROM trades WHERE id=?""",(rows[0][0],)).fetchone())
        orders = [dict(o) for o in db.execute("""SELECT order_id,ft_pair,ft_order_side,order_date,order_filled_date,
                  ft_is_open,status,amount,filled,average,cost FROM orders WHERE ft_trade_id=? ORDER BY id LIMIT 65""",
                                              (trade['id'],))]
        need(0 < len(orders) <= 64 and all(o['ft_pair']==pair for o in orders), 'return_replay_paper_orders_unknown')
        entries = [o for o in orders if o['ft_order_side']=='buy']
        need(entries and all(o['order_date'] and slot <= _utc(o['order_date'],native=True) < slot+timedelta(hours=1)
                             for o in entries), 'return_replay_paper_multi_slot')
        return dict(source_path=str(path), paper_owner=owner[0][0], trade=trade, orders=orders)


def observe(root, payload, rule, execution, requests):
    """Compare conditional executed charges only; never assign a portfolio or economic score."""
    event = payload['event']
    result = dict(status='INCOMPLETE', reason='RETURN_PAPER_COMPARISON_UNKNOWN', comparison_scope=rule['comparison_scope'],
                  parent_feedback_id=event['event_id'], economic_qualification='NOT_GRANTED',
                  opportunity_coverage='UNKNOWN', causal_slippage='UNKNOWN', counts_as_OOS=False)
    def number(value):
        n = Decimal(str(value))
        need(n.is_finite(), 'return_replay_nonfinite_cost')
        return n
    try:
        verify_rule(root,rule)
        as_of = S.now()
        result['observed_at'] = as_of
        if _utc(event['observed_at'])>_utc(as_of) or _utc(event['closed_at'])>_utc(as_of):
            return dict(result,status=WAIT_CLOSE,reason='RETURN_CLOSED_FEEDBACK_CLOCK_NOT_REACHED')
        need(event['mode']=='LIVE' and execution['kind']=='NATIVE_LIVE_ROUND_EXECUTION_V1'
             and event['package_sha256']==rule['package_sha256'] and event['strategy_class']==rule['strategy_class']
             and event['reconcile']=='PASS' and payload['owner_producer_id']==rule['producer_id']
             and event['pair'] in rule['execution_pairs'] and execution['direction']=='LONG'
             and execution['engine']==rule['engine'] and execution['timeframe_minutes']==rule['timeframe_minutes']
             and 'diagnostic_entry_id' not in execution
             and execution['fee_basis']=='EXCHANGE_ORDER_TRADES_AND_INCOME_RECEIPTS'
             and requests['status']=='AVAILABLE' and requests['requests'], 'return_replay_live_originals_missing')
        slots = {_utc(json.loads(r['body'])['signal_at']) for r in requests['requests']}
        need(len(slots)==1, 'return_replay_multiple_entry_slots')
        slot = slots.pop()
        need(slot==slot.replace(minute=0,second=0,microsecond=0) and slot<=_utc(execution['opened_at'])
             and max(_utc(rule['declared_at']),_utc(rule['sampling']['start'])) <= slot < _utc(rule['sampling']['end'])
             and slot+timedelta(hours=rule['entry_rule']['hold_hours']) < _utc(rule['paper_end']),
             'return_replay_signal_window')
        result.update(signal_at=slot.isoformat(), venue_source_sha256=execution['source_sha256'],
                      request_sha256s=[r['body_sha256'] for r in requests['requests']],
                      venue_reported=dict(fees=execution['fees'],funding_usdt=execution['funding_fees'],
                                          net_usdt=execution['net_profit']))
        try:
            original = paper_round(rule,event['pair'],slot)
        except (FileNotFoundError, sqlite3.OperationalError) as error:
            if isinstance(error, FileNotFoundError):
                cause = 'return_replay_paper_original_missing'
            elif getattr(error, 'sqlite_errorcode', 0) & 255 in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                cause = 'return_replay_paper_database_busy'
            else:
                raise
            result.update(gap=cause, paper_end=rule['paper_end'])
            if _utc(as_of) < _utc(rule['paper_end']):
                return dict(result, status=WAIT_CLOSE, reason='RETURN_PAPER_ORIGINAL_UNAVAILABLE')
            return dict(result, reason='RETURN_PAPER_ORIGINAL_UNAVAILABLE_AT_DEADLINE')
        t,orders = original['trade'],original['orders']
        times = [t['open_date'],t['close_date']] + [o[k] for o in orders for k in ('order_date','order_filled_date')]
        if any(_utc(v,native=True)>_utc(as_of) for v in times if v is not None):
            return dict(result,status=WAIT_CLOSE,reason='RETURN_PAPER_OBSERVATION_CLOCK_NOT_REACHED')
        result['paper_original'] = original
        result['paper_original_sha256'] = S.digest(original)
        if t['is_open']:
            return dict(result,status=WAIT_CLOSE,reason='RETURN_PAPER_ORIGINAL_TRADE_OPEN')
        need(t['stake_currency']=='USDT' and t['close_date'] and t['exit_reason']
             and all(not o['ft_is_open'] for o in orders), 'return_replay_paper_unsettled')
        need(all(o['status'] in ('closed','canceled','cancelled','expired') and o['ft_order_side'] in ('buy','sell')
                 and o['filled'] is not None and number(o['filled'])>=0 for o in orders), 'return_replay_paper_fills_unknown')
        need(all(o['order_filled_date'] and o['average'] is not None and number(o['average'])>0
                 for o in orders if number(o['filled'])>0), 'return_replay_paper_fill_values_unknown')
        # Hub's round_execution uses venue sum(qty*price). For this linear paper
        # path require a unit contract and corroborate each filled quote notional.
        need(t.get('contract_size') is not None and number(t['contract_size'])==1
             and all(o['cost'] is not None and number(o['cost']) in
                     (number(o['filled'])*number(o['average']), number(float(o['filled'])*float(o['average'])))
                     for o in orders if number(o['filled'])>0),
             'return_replay_paper_quote_notional_unknown')
        def notionals(legs):
            sums = {side:Decimal(0) for side in ('ENTRY','EXIT')}
            for leg,price,qty in legs:
                need(number(price)>0 and number(qty)>0,'return_replay_missing_fill')
                sums[leg] += number(price)*number(qty)
            need(all(v>0 for v in sums.values()),'return_replay_unfilled_leg')
            return sums
        paper_n = notionals(('ENTRY' if o['ft_order_side']=='buy' else 'EXIT',o['average'],o['filled'])
                            for o in orders if number(o['filled'])>0)
        venue_n = notionals((f['leg'],f['price'],f['quantity']) for f in execution['fills'])
        gap = result['fee_difference_bps_by_leg'] = {}
        for side,leg in (('open','ENTRY'),('close','EXIT')):
            amount = execution['fees'][side]
            need(amount['currency']==t['fee_'+side+'_currency']=='USDT','return_replay_fee_currency')
            need(amount['amount'] not in (None,'UNKNOWN') and t['fee_'+side+'_cost'] is not None,
                 'return_replay_'+side+'_fee_missing')
            live,paper = number(amount['amount']),number(t['fee_'+side+'_cost'])
            need(min(live,paper)>=0,'return_replay_fee_unknown')
            gap[side]=str(Decimal(10000)*(live/venue_n[leg]-paper/paper_n[leg]))
        need(execution['funding_fees'] not in (None,'UNKNOWN') and t['funding_fees'] is not None,
             'return_replay_funding_missing')
        need(execution['net_profit'] not in (None,'UNKNOWN') and t['close_profit_abs'] is not None,
             'return_replay_net_missing')
        result.update(status='OBSERVED',reason='RETURN_PAPER_SAME_HOUR_COSTS_OBSERVED',
                      venue_opened_at=execution['opened_at'],venue_closed_at=execution['closed_at'],
                      measured_basis='NATIVE_ORDERS_CREATED_IN_REQUEST_HOUR_CONDITIONAL_ON_FILL',
                      funding_on_entry_notional_difference_bps=str(Decimal(10000)*(
                          number(execution['funding_fees'])/venue_n['ENTRY']-number(t['funding_fees'])/paper_n['ENTRY'])),
                      venue_net_usdt=str(number(execution['net_profit'])),paper_net_usdt=str(number(t['close_profit_abs'])))
    except (ValueError,TypeError,KeyError,ArithmeticError,OSError,sqlite3.Error) as error:
        result['gap'] = str(error) if isinstance(error,ValueError) else type(error).__name__
    return result
