"""Read one registered Mini paper round through its original plan and returned entry."""
from contextlib import closing
from datetime import timedelta
from decimal import Decimal
from itertools import islice
import json
from pathlib import Path
import re
import sqlite3

from executor import feedback_v1 as feedback
from executor.account_gate_v1 import digest as gate_digest, encoded
from executor.account_native_client import h, native_paper_engine
from executor.account_native_root import native_time
from executor.freqtrade_supervisor import collect_native
from producer.nr_paper_process import check_paper_opening, core, _raw, _time
from producer.paper_forward_comparison import (
    PAPER_ARCHIVE_BYTES, PAPER_EXPERIMENT_STATE, PAPER_SHARED_STATE, paper_fee_amount_matches, paper_slot_directory,
)

PEER_REFUSAL_LIMIT = 16


def _need(ok, reason):
    if not ok:
        raise ValueError('nr_paper_outcome_' + reason)


def _pinned(path, digest, limit=524288, *, originals=None, name=None):
    raw = _raw(path, limit)
    _need(core.digest(raw) == digest, 'source_pin')
    if originals is not None:
        originals[name] = raw.decode('utf-8')
    return json.loads(raw)


def _paper_fee_originals(root, record, execution, plan_sha256, pair):
    from producer.nr_paper_fees import read_paper_fill_fee, read_paper_plan_fees

    planning = read_paper_plan_fees(root,record,plan_sha256=plan_sha256)
    request, = execution['entry_request_evidence']['requests']
    _need((planning['order_id'],planning['request_sha256']) ==
          (request['order_id'],request['body_sha256']), 'fee_request')
    if 'paper_rule' in record:
        # Preserve which strategy and plan this hourly, simulated tariff belongs to.
        body = json.loads(request['body'])
        registered = record['paper_rule']
        _need(record['paper_rule_commission']['plan_sha256'] == registered['plan_sha256'] and
              set(planning['decisions']) == set(registered['registered_rule']['pairs']) and
              all(row['signal_at'] == planning['decisions'][pair]['signal_at'] for row in planning['decisions'].values())
              and _time(planning['decisions'][pair]['signal_at']) == _time(body['signal_at'])
              and body['position_plan']['policy']['rule_probe'] == dict(
                  plan_sha256=registered['plan_sha256'], strategy_sha256=record['strategy_sha256']),
              'registered_rule_fee_request')
    raw = planning.pop('source_raw')
    sources = {core.digest(raw.encode()):raw}
    fills = {}
    for leg, charge in zip(execution['fills'], ('open','close'), strict=True):
        saved = read_paper_fill_fee(root,record,pair=pair,order_id=leg['order_id'])
        original, raw = saved['fill'], saved['source_raw']
        order = original['order']
        fee = execution['fees'][charge]
        _need(Decimal(str(order['average'])) == Decimal(leg['price'])
              and Decimal(str(order['filled'])) == Decimal(leg['quantity'])
              and paper_fee_amount_matches(order, fee['amount'])
              and order['fee']['currency'] == fee['currency'],'fee_execution')
        sources[core.digest(raw.encode())] = raw
        fills[leg['leg']] = original
    return dict(state='COMPLETE',planning=planning,fills=fills,sources=sources)


def _paper_peer_refusals(state, plan, body, entry_at, accepted_wallet):
    """Retain observed callbacks from the same flat paper account."""
    flags = plan.get('opportunity_flags', {})
    peers = [pair for pair, value in flags.items() if pair != body['pair'] and value in ([0, 1], [1, 0])]
    if len(flags) != 2 or len(peers) != 1:
        return None
    peer, = peers
    side = 'short' if flags[peer] == [0, 1] else 'long'
    signal_at = _time(body['signal_at'])
    directory = paper_slot_directory(state/'paper_entry_refusals', peer, body['signal_at'])
    try:
        paths = list(islice(directory.iterdir(), PEER_REFUSAL_LIMIT + 1))
    except FileNotFoundError:
        return None
    _need(len(paths) <= PEER_REFUSAL_LIMIT, 'peer_refusal_capture_bound')
    results, wallets = {}, {}
    for path in sorted(paths):
        if path.name.startswith('.core-freeze-'):
            continue
        raw = _raw(path, 8192)
        _need(path.suffix == '.json' and core.digest(raw) == path.stem, 'peer_refusal_capture_pin')
        receipt = json.loads(raw)
        _need(all(receipt[k] == plan[k] for k in ('run_id','package_sha256','public_config_sha256'))
              and receipt['pair'] == peer and receipt['side'] == side
              and isinstance(receipt['signal_at'], str) and isinstance(receipt['at'], str)
              and _time(receipt['signal_at']) == signal_at
              and receipt['context_sha256'] == core.digest(plan['opportunities'][peer].encode()),
              'peer_refusal_capture_identity')
        refusal = receipt['refusal']
        at = _time(receipt['at'])
        if at >= entry_at:
            continue  # The accepted entry may already have changed the available wallet.
        pin = refusal['account_source_sha256']
        if pin not in wallets:
            _need(feedback.HEX.fullmatch(pin), 'peer_refusal_wallet_pin')
            value = _raw(state/'paper_wallet_before_entry'/(pin+'.json'), 32768)
            wallet = json.loads(value)
            _need(wallet.pop('source_sha256') == pin == core.digest(wallet)
                  and wallet['source'] == 'NATIVE_DRYRUN_WALLET_AND_CONFIRMED_SQLITE_FILLS'
                  and wallet['run_id'] == plan['run_id'] and wallet['package_sha256'] == plan['package_sha256']
                  and all(wallet[k] == accepted_wallet[k] for k in
                          ('run_record_sha256', 'account_scope', 'account_policy_sha256'))
                  and wallet['open_trade_ids'] == wallet['open_order_ids'] == []
                  and isinstance(wallet['observed_at'], str)
                  and wallet['observed_at'] == refusal['account_observed_at']
                  and signal_at <= _time(wallet['observed_at']), 'peer_refusal_wallet_pin')
            wallets[pin] = value.decode('utf-8')
        _need(json.loads(wallets[pin])['observed_at'] == refusal['account_observed_at']
              and _time(refusal['account_observed_at']) <= at, 'peer_refusal_capture_time')
        results[path.stem] = raw.decode('utf-8')
    if results:
        return dict(state='OBSERVED', receipts=results, wallets=wallets)
    return None


def _verify_portfolio_plan(record, public, plan, body, permit):
    from producer.nr_paper_portfolio import check_planning_gate

    before = plan['portfolio_before_entry']
    control = permit['paper_portfolio_control']
    position = body['position_plan']
    _need(record['paper_development_request'] == public['paper_development_request'] == plan['prepared_sha256']
          and before['control'] == control
          and before['native_snapshot_sha256'] == control['snapshot_sha256']
          and plan['account_source_sha256'] == position['source_sha256']
          and body['order_plan'] == plan['order_plan'] and position == plan['position_plan']
          and _time(position['paper_planned_at']) <= _time(permit['observed_at']),
          'portfolio_original_control')
    check_planning_gate(record, body, control)
    sdk_balance = Decimal(before['sdk_available_stake'])
    flags = plan['opportunity_flags']
    peers = plan['opportunities']
    _need(sdk_balance.is_finite() and sdk_balance >= 0
          and Decimal(position['available_before']) == min(sdk_balance, Decimal(control['account_gate']['available_balance']))
          and set(peers) == set(flags) == set(record['pairs'])
          and all(_time(p['candle_closed_at']) == _time(body['signal_at'])
                  and feedback.HEX.fullmatch(p['close_sha256']) for p in peers.values())
          and all(f in ([0,0],[0,1],[1,0]) for f in flags.values())
          and flags[body['pair']] == ([1,0] if plan['side'] == 'long' else [0,1]),
          'portfolio_original_opportunities')


def _portfolio_settlement_source(snapshot, event, local):
    from producer.nr_paper_portfolio import settled_round_source

    trade, = [t for t in snapshot['trades'] if t['id'] == event['trade_id']]
    orders = [o for o in snapshot['orders'] if o['ft_trade_id'] == trade['id']]
    _need(trade['pair'] == event['pair'] and trade['is_open'] == 0 and not any(o['ft_is_open'] for o in orders),
          'portfolio_target_not_settled')
    return settled_round_source(trade, orders, local, ('ORDINARY_BOUND', local['order_id']))


def read_closed_round(state_root, *, run_id, package_sha256, public_config_sha256, plan_sha256, control_sha256,
                      include_originals=False, engine_version='2026.10'):
    """Require a trusted paper state root and externally selected original digests.

    Historical observations remain tied to their own reconciled snapshot.
    The return value is evidence of a closed TEST trade, never a running arm.
    """
    root = Path(state_root)
    _need(root.is_absolute() and root.resolve() == root and root.is_dir() and not root.stat().st_mode & 0o022,
          'state_root')
    _need(all(type(h) is str and re.fullmatch('[0-9a-f]{64}', h)
              for h in (package_sha256, public_config_sha256, plan_sha256, control_sha256)), 'digest')
    base = root / package_sha256
    state, inputs = base/'state', base/'input'
    originals = {} if include_originals else None
    public = _pinned(inputs/'public_config.json', public_config_sha256, originals=originals, name='public_config')
    _need(public.get('engine') == engine_version, 'requested_engine')
    staged_raw = _raw(inputs/'staged.json')
    staged = json.loads(staged_raw)
    plan = _pinned(state/'paper_entry_plans'/(plan_sha256+'.json'), plan_sha256, originals=originals, name='plan')
    control = _pinned(base/'control/entry_gate.json', control_sha256, originals=originals, name='control')
    _need(staged['input_dir'] == str(inputs) and staged['state'] == 'STAGED_UNSIGNED'
          and plan['state'] == 'PLANNED' and plan['prepared_sha256'] == staged['prepared_sha256']
          and all(row['run_id'] == run_id and row['package_sha256'] == package_sha256
                  and row['public_config_sha256'] == public_config_sha256 for row in (plan, staged))
          and public['dry_run'] is True and public['package_sha256'] == package_sha256, 'registered_plan')
    native, worker, registry = state/'trades.dryrun.sqlite', state/'entry_attempts.sqlite3', root/'consumer.sqlite3'
    paths = (registry, native, worker)
    for path in paths:
        _need(path.resolve() == path and path.is_file() and path.stat().st_nlink == 1, 'physical_database')
    cfg = _pinned(state/'nr_worker_config.json', plan['worker_config_sha256'])
    _need(cfg['dry_run'] is True and cfg['db_url'] == 'sqlite:///'+str(native), 'worker_database')
    wallet_sha = plan['account_source_sha256']
    _need(wallet_sha == plan['position_plan']['source_sha256'] and re.fullmatch('[0-9a-f]{64}', wallet_sha), 'wallet_pin')
    development = 'paper_development_request' in public
    if not development:
        wallet_raw = _raw(state/'paper_wallet_before_entry'/(wallet_sha+'.json'))
        wallet = json.loads(wallet_raw)
        _need(wallet_sha == wallet.pop('source_sha256') == core.digest(wallet)
              and wallet['source'] == 'NATIVE_DRYRUN_WALLET_AND_CONFIRMED_SQLITE_FILLS'
              and wallet['observed_at'] == plan['position_plan']['observed_at']
              and wallet['package_sha256'] == package_sha256 and wallet['run_id'] == run_id, 'wallet_binding')
    with closing(sqlite3.connect(registry.as_uri()+'?mode=ro', uri=True, timeout=.5)) as db:
        for name, path in (('native', native), ('worker', worker)):
            db.execute('ATTACH DATABASE ? AS '+name, (path.as_uri()+'?mode=ro',))
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA trusted_schema=OFF')
        db.set_progress_handler(lambda:1, 2_000_000)

        def versions():
            return [(p.stat().st_dev, p.stat().st_ino, db.execute('PRAGMA '+name+'.data_version').fetchone()[0])
                    for p, name in zip(paths, ('main', 'native', 'worker'))]

        before = versions()
        db.execute('BEGIN')
        rows = db.execute('SELECT record FROM runs WHERE digest=? AND run_id=?', (package_sha256, run_id)).fetchall()
        _need(len(rows) == 1, 'registered_run')
        record = json.loads(rows[0][0])
        scope = record['account_gate_scope']
        engine = native_paper_engine(record)
        check_paper_opening(public, scope)
        account = [scope[k] for k in ('environment','exchange','account_id')]
        scope_key = encoded(account)
        gate_control = control['account_gate']
        original_scope = db.execute('SELECT policy_hash,body FROM account_gate_scope WHERE scope=?', (scope_key,)).fetchone()
        _need(original_scope is not None and original_scope[0] == public['position_policy_sha256']
              and gate_control['scope'] == scope_key and gate_control['scope_run_ids'] == [run_id]
              and gate_control['live_enabled'] is False, 'account_control')
        observation = json.loads(original_scope[1])['observation']
        _need(observation['source_sha256'] == gate_control['source_sha256']
              and observation['observed_at'] == gate_control['observed_at'] and observation['reconciled'] is True
              and observation['unknown_orders'] == 0, 'account_reconciliation')
        _need(development == ('paper_development_request' in record) and record['mode'] == 'DRYRUN'
              and scope.get('entry_mode') == 'STRATEGY' and record.get('account_execution_role') == 'ORIGINAL_STRATEGY'
              and record['run_id'] == run_id and record['package_sha256'] == package_sha256
              and record['paper_stage_sha256'] == h(staged)
              and scope['live_enabled'] is False and account[:2] == ['TEST','binance']
              and record['strategy_sha256'] == public['strategy_sha256'] and record['pairs'] == public['pairs']
              and public['engine'] == engine['freqtrade_version']
              and staged['registered_image'] == engine['image']
              and core.digest(scope['account_policy']) == public['position_policy_sha256']
              and not db.execute("""SELECT 1 FROM runs WHERE run_id!=? AND
                  json_extract(record,'$.account_gate_scope.environment')='TEST' AND
                  json_extract(record,'$.account_gate_scope.exchange')='binance' AND
                  json_extract(record,'$.account_gate_scope.account_id')=? LIMIT 1""", (run_id,account[2])).fetchone(),
              'account_binding')
        if not development:
            _need(core.digest(record) == wallet['run_record_sha256'] and account == wallet['account_scope']
                  and wallet['account_policy_sha256'] == public['position_policy_sha256'], 'account_wallet_binding')
            _need(not db.execute("""SELECT 1 FROM account_gate_intents WHERE scope=?
                    AND coalesce(state,'') NOT IN ('SETTLED','REJECTED','EXPIRED','NO_CREATE') LIMIT 1""", (scope_key,)).fetchone()
                  and not db.execute("""SELECT 1 FROM worker.account_native_requests r WHERE NOT (
                      (coalesce(r.phase,'')='ABORTED_BEFORE_CREATE' AND r.order_id IS NULL) OR
                      (coalesce(r.phase,'')='ORDER_RETURNED' AND EXISTS (SELECT 1 FROM account_gate_intents i
                       WHERE i.scope=? AND i.client_order_id=r.client_id AND i.state='SETTLED' AND i.order_id=r.order_id))
                      ) LIMIT 1""", (scope_key,)).fetchone(), 'unsettled_request')
        snapshot = collect_native(state, record)
        if not development:
            _need(not any(t['is_open'] != 0 for t in snapshot['trades'])
                  and all(o['ft_is_open'] == 0 and o['status'] in ('closed','canceled','expired','rejected')
                          for o in snapshot['orders']), 'open_or_unknown_order')
        _, events = feedback.rounds(record, snapshot, control)
        snapshot = feedback.retain_entry_request_originals(state, record, snapshot)
        selected = []
        for original in snapshot['entry_request_originals']:
            body = json.loads(original['body'])
            if (original['pair'] == plan['pair'] and body.get('order_plan') == plan['order_plan']
                    and body.get('position_plan') == plan['position_plan']):
                selected.append((original, body))
        _need(len(selected) == 1, 'returned_plan')
        original, body = selected[0]
        stored_permit = db.execute("""SELECT permit_sha256,permit_body,consumed_at
          FROM worker.account_native_paper_permits WHERE client_id=?""", (original['client_id'],)).fetchone()
        _need(stored_permit is not None, 'permit_missing')
        permit_sha, permit_raw, consumed_at = stored_permit
        _need(isinstance(permit_raw, bytes) and core.digest(permit_raw) == permit_sha, 'permit_digest')
        permit = json.loads(permit_raw)
        consumed = _time(consumed_at)
        deadline = min(_time(permit['valid_until']), _time(permit['expires_at']))
        _need(permit['state'] == 'AUTHORIZED' and permit['scope'] == scope_key
              and permit['intent_sha256'] == h(body)
              and all(permit[k] == body[k] for k in ('run_id', 'package_sha256', 'execution_version', 'intent_id'))
              and _time(body['signal_at']) <= _time(permit['observed_at']) <= consumed < deadline, 'permit_identity')
        if development:
            _verify_portfolio_plan(record, public, plan, body, permit)
        rounds = [e for e in events if e['pair'] == plan['pair'] and e['entry_order_ids'] == [original['order_id']]]
        _need(len(rounds) == 1 and len(rounds[0]['exit_order_ids']) == 1, 'closed_round')
        event = rounds[0]
        for kind, oid in (('ENTRY', original['order_id']), ('EXIT', event['exit_order_id'])):
            bindings = [e for e in snapshot['events'] if e['order_id'] == oid]
            _need(len(bindings) == 1 and bindings[0]['pair'] == event['pair']
                  and bindings[0]['trade_id'] == event['trade_id'] and bindings[0]['kind'] == kind
                  and bindings[0]['status'] == 'closed' and bindings[0]['signal_at'] != 'UNKNOWN', 'order_binding')
            signal_at = feedback.utc(bindings[0]['signal_at'])
            _need(feedback.utc(body['signal_at']) <= signal_at <= feedback.utc(control['observed_at']), 'signal_window')
            if kind == 'ENTRY':
                entry = next(o for o in snapshot['orders'] if str(o['order_id']) == oid)
                # The SDK stores UTC in SQLite and creates the dry-run order
                # with millisecond precision. The worker callback keeps microseconds.
                order_at = native_time(entry['order_date'])
                bound, = db.execute('SELECT at FROM worker.order_bindings WHERE order_id=? AND kind=?',
                                    (oid, kind)).fetchone()
                returned = _time(bound)
                _need(signal_at <= order_at < deadline and order_at <= returned and consumed <= returned
                      and consumed < order_at + timedelta(milliseconds=1), 'permit_order_chronology')
                opportunity = plan['opportunities'][event['pair']]
                if not development:
                    opportunity = json.loads(opportunity)
                _need(signal_at == feedback.utc(body['signal_at']) == _time(opportunity['candle_closed_at'])
                      and entry['order_type'] == plan['order_plan']['ordertype']
                      and Decimal(str(entry['amount'])) == Decimal(plan['order_plan']['amount']),
                      'entry_signal')
        settled = db.execute("""SELECT body,receipt FROM account_gate_intents WHERE scope=? AND intent_id=?
            AND state='SETTLED' AND client_order_id=? AND order_id=?""",
            (scope_key, original['client_id'], original['client_id'], original['order_id'])).fetchall()
        _need(len(settled) == 1, 'settlement')
        intent, settlement = map(json.loads, settled[0])
        # Root.reconcile binds a STRATEGY settlement to this exact closed database view.
        local = dict(body=body, phase='ORDER_RETURNED', order_id=original['order_id'])
        settled_source = (_portfolio_settlement_source(snapshot, event, local) if development else
                          gate_digest(dict(snapshot_sha256=snapshot['snapshot_sha256'], local=local,
                                           native=('ORDINARY_BOUND', original['order_id']))))
        _need(all(intent.get(k) == v for k,v in body.items()) and intent['scope'] == scope_key
              and settlement['source'] == 'ORIGINAL_NATIVE_ORDER_RECONCILIATION'
              and settlement['scope'] == scope_key and settlement['order_id'] == original['order_id']
              and settlement['intent_id'] == settlement['client_order_id'] == original['client_id']
              and permit['expires_at'] == intent['expires_at']
              and settlement['run_id'] == run_id and settlement['package_sha256'] == package_sha256
              and settlement['source_sha256'] == settled_source
              and settlement['reconciled'] is True and settlement['position_flat'] is True
              and settlement['terminal'] is True and settlement['pending_orders'] == 0, 'settlement')
        db.rollback()
        _need(versions() == before, 'database_changed')
    doc = dict(record=record, snapshot=snapshot, control=control)
    raw = feedback.native_bytes(doc)
    ref = dict(bytes=len(raw), sha256=core.digest(raw))
    payload = dict(event=event, source_ref=ref, original_record_sha256=core.digest(record),
                   control_sha256=core.digest(control))
    execution = feedback.round_execution(payload, raw)
    _need(execution.get('entry_request_evidence', {}).get('status') == 'AVAILABLE'
          and execution['direction'] == plan['side'].upper()
          and all('UNKNOWN' not in fill.values() for fill in execution['fills'])
          and all(Decimal(fill['quantity']) == Decimal(plan['order_plan']['amount']) for fill in execution['fills'])
          and all(fee['currency'] == 'USDT' and fee['amount'] != 'UNKNOWN' for fee in execution['fees'].values())
          and execution['net_profit'] != 'UNKNOWN' and execution['funding_fees'] != 'UNKNOWN', 'incomplete_execution')
    result = dict(state='CLOSED', run_id=run_id, package_sha256=package_sha256, account_scope=account,
                plan_sha256=plan_sha256, source_sha256=ref['sha256'], source=doc,
                round_execution=execution, settlement=settlement, public_config_sha256=public_config_sha256,
                permit_sha256=permit_sha, permit_consumed_at=consumed_at, entry_order_at=feedback.stamp(order_at),
                control_file_sha256=control_sha256, **payload)
    if originals is not None:
        originals.update(staged=staged_raw.decode('utf-8'),
                         permit=permit_raw.decode('utf-8'), intent=settled[0][0], settlement=settled[0][1],
                         worker_db_inode=list(before[2][:2]))
        if not development:
            originals['wallet'] = wallet_raw.decode('utf-8')
            try:
                refusals = _paper_peer_refusals(state, plan, body, order_at, wallet)
            except (OSError, ValueError, KeyError, TypeError, RecursionError) as error:
                refusals = dict(state='INCOMPLETE', reason=str(error)[:120])
            if refusals is not None:
                originals['peer_refusals'] = core.canonical(refusals).decode()
        if record.get('paper_commission') is not None:
            try:
                fees = _paper_fee_originals(root,record,execution,plan_sha256,event['pair'])
            except (FileNotFoundError, ValueError, KeyError, TypeError, ArithmeticError) as error:
                fees = dict(state='INCOMPLETE',reason=str(error)[:120])
            originals['reference_fees'] = core.canonical(fees).decode()
        result['originals'] = originals
    return result


def _archive_path(state_root, package_sha256, plan_sha256):
    root = Path(state_root)
    _need(root.is_absolute() and root.resolve() == root and root.is_dir() and not root.stat().st_mode & 0o022,
          'archive_root')
    _need(all(type(s) is str and feedback.HEX.fullmatch(s) for s in (package_sha256, plan_sha256)), 'archive_pin')
    directory = root/package_sha256/'paper_closed_rounds'
    path = directory/(plan_sha256+'.json')
    _need(path.resolve() == path and (not directory.exists() or
          directory.is_dir() and not directory.stat().st_mode & 0o022), 'archive_path')
    return path


def _archive_read(path, run_id, package_sha256, plan_sha256, *,
                  source_sha256=None, archive_sha256=None, engine_version='2026.10'):
    raw = _raw(path, PAPER_ARCHIVE_BYTES)
    actual = core.digest(raw)
    _need(archive_sha256 is None or actual == archive_sha256, 'archive_digest')
    archive = feedback.native_document(raw, limit=PAPER_ARCHIVE_BYTES)
    result = archive['outcome']
    _need(set(archive) == {'schema','outcome_sha256','outcome'} and raw == feedback.native_bytes(archive)
          and archive['schema'] == 'qf.mini-paper-closed-round/1' and core.digest(result) == archive['outcome_sha256'],
          'archive_content')
    source = result['source']
    _need(source['record'].get('freqtrade_version_required') == engine_version, 'archive_engine')
    if engine_version != '2026.10':
        native_paper_engine(source['record'])
    scope = source['record']['account_gate_scope']
    _need(result['state'] == 'CLOSED' and result['run_id'] == source['record']['run_id'] == run_id
          and result['package_sha256'] == source['record']['package_sha256'] == package_sha256
          and result['plan_sha256'] == plan_sha256 and source['record']['mode'] == 'DRYRUN'
          and scope['live_enabled'] is False and scope['environment'] == 'TEST' and scope['exchange'] == 'binance'
          and result['account_scope'] == [scope['environment'],scope['exchange'],scope['account_id']], 'archive_identity')
    source_raw = feedback.native_bytes(source)
    source_digest = core.digest(source_raw)
    _need(source_digest == result['source_sha256'] and (source_sha256 is None or source_digest == source_sha256)
          and result['source_ref'] == dict(bytes=len(source_raw), sha256=source_digest), 'archive_source')
    originals = result['originals']
    for name, pin in (('plan',plan_sha256), ('public_config',result['public_config_sha256']),
                      ('control',result['control_file_sha256']), ('permit',result['permit_sha256'])):
        _need(core.digest(originals[name].encode('utf-8')) == pin, 'archive_original')
    plan, staged, permit, intent = (json.loads(originals[k]) for k in ('plan','staged','permit','intent'))
    _need(h(staged) == source['record']['paper_stage_sha256']
          and core.digest(json.loads(originals['control'])) == core.digest(source['control'])
          and core.digest(json.loads(originals['settlement'])) == core.digest(result['settlement']), 'archive_original')
    _need(core.digest(feedback.round_execution(result, source_raw)) == core.digest(result['round_execution'])
          and result['round_execution']['kind'] == 'NATIVE_DRYRUN_ROUND_EXECUTION_V1', 'archive_execution')
    request, = result['round_execution']['entry_request_evidence']['requests']
    body = json.loads(request['body'])
    _need(permit['state'] == 'AUTHORIZED' and permit['intent_sha256'] == h(body)
          and permit['scope'] == intent['scope'] == encoded(result['account_scope'])
          and all(intent.get(k) == v for k,v in body.items())
          and body['position_plan'] == plan['position_plan'] and body['order_plan'] == plan['order_plan'], 'archive_intent')
    if 'paper_development_request' in source['record']:
        _verify_portfolio_plan(source['record'], json.loads(originals['public_config']), plan, body, permit)
        local = dict(body=body, phase='ORDER_RETURNED', order_id=request['order_id'])
        _need(result['settlement']['source_sha256'] == _portfolio_settlement_source(
            source['snapshot'], result['event'], local), 'archive_portfolio_settlement')
    else:
        wallet = json.loads(originals['wallet'])
        _need(wallet.pop('source_sha256') == core.digest(wallet) == plan['account_source_sha256']
              and wallet['run_record_sha256'] == result['original_record_sha256'], 'archive_original')
    locator = dict(run_id=run_id, package_sha256=package_sha256, plan_sha256=plan_sha256,
                   source_sha256=source_digest, archive_sha256=actual)
    if engine_version != '2026.10':
        locator['engine_version'] = engine_version
    return result, locator, raw


def _outcome_slot(outcome):
    request, = outcome['round_execution']['entry_request_evidence']['requests']
    body = json.loads(request['body'])
    _need(body['pair'] == outcome['event']['pair'], 'slot_original')
    return body['pair'], body['signal_at']


def _shared_slot_coverage(base, outcome, control_sha256):
    """Read the expired slot's own request ledger without recapturing the trade."""
    control = _pinned(base/'control/entry_gate.json', control_sha256)
    _need((control['run_id'],control['package_sha256']) == (outcome['run_id'],outcome['package_sha256'])
          and control['reconciliation'] == 'PASS', 'slot_control')
    scope = outcome['source']['record']['account_gate_scope']
    pair, signal_at = _outcome_slot(outcome)
    if _time(control['observed_at']) < _time(signal_at) + timedelta(seconds=scope['signal_ttl_seconds']):
        return None
    db = base/'state/entry_attempts.sqlite3'
    def verify_inode():
        st = db.stat()
        _need(db.resolve() == db and db.is_file() and st.st_nlink == 1
              and [st.st_dev,st.st_ino] == outcome['originals']['worker_db_inode'], 'slot_worker_database')
    verify_inode()
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True, timeout=.5)) as conn:
        conn.execute('PRAGMA query_only=ON')
        conn.execute('PRAGMA trusted_schema=OFF')
        rows = conn.execute("""SELECT body,phase,order_id FROM account_native_requests
            WHERE json_extract(body,'$.pair')=? AND
            datetime(json_extract(body,'$.signal_at'))=datetime(?) LIMIT 2""", (pair,signal_at)).fetchall()
    verify_inode()
    request, = outcome['round_execution']['entry_request_evidence']['requests']
    _need(rows == [(request['body'],'ORDER_RETURNED',request['order_id'])], 'slot_ambiguous')
    return dict(observed_at=control['observed_at'], control_sha256=control_sha256,
                request_sha256=request['body_sha256'], order_id=request['order_id'])


def retain_closed_round(state_root, *, run_id, package_sha256, public_config_sha256, plan_sha256, control_sha256,
                        engine_version='2026.10'):
    """Retain a settled view; a shared slot must first cover the full original signal window."""
    path = _archive_path(state_root, package_sha256, plan_sha256)
    root = Path(state_root)
    directories = {PAPER_SHARED_STATE: '2026.10', PAPER_EXPERIMENT_STATE: '2026.11'}
    shared = root.parent in directories
    if shared:
        info = root.parent.stat()
        _need(root.name == package_sha256 and directories[root.parent] == engine_version
              and info.st_uid == 0 and not info.st_mode & 0o022, 'archive_shared_root')
    if not path.exists():
        result = read_closed_round(state_root, run_id=run_id, package_sha256=package_sha256, plan_sha256=plan_sha256,
                                   public_config_sha256=public_config_sha256, control_sha256=control_sha256,
                                   include_originals=True, engine_version=engine_version)
        archive = dict(schema='qf.mini-paper-closed-round/1', outcome_sha256=core.digest(result), outcome=result)
        raw = feedback.native_bytes(archive)
        if len(raw) > PAPER_ARCHIVE_BYTES and result['originals'].pop('peer_refusals', None) is not None:
            # Optional observations cannot displace the reconciled trade archive.
            archive['outcome_sha256'] = core.digest(result)
            raw = feedback.native_bytes(archive)
        _need(len(raw) <= PAPER_ARCHIVE_BYTES, 'archive_size')
        path.parent.mkdir(mode=0o700, exist_ok=True)
        core.exclusive(_archive_path(state_root, package_sha256, plan_sha256), raw)
    result, locator, raw = _archive_read(path, run_id, package_sha256, plan_sha256, engine_version=engine_version)
    _need(result['public_config_sha256'] == public_config_sha256
          and (shared or result['control_file_sha256'] == control_sha256),
          'archive_capture_conflict')
    core.sync_file(path, raw)
    # Keep exact original locators per candle, independent of the trade's
    # direction, exit and PnL. More than one completion makes a slot ambiguous.
    slot = paper_slot_directory(path.parent, *_outcome_slot(result))
    slot_ref = slot/path.name
    projected = locator
    if shared:
        if slot_ref.is_file():
            projected = json.loads(_raw(slot_ref,4096))
            _need({k:v for k,v in projected.items() if k != 'coverage'} == locator, 'slot_locator_conflict')
        else:
            coverage = _shared_slot_coverage(path.parent.parent, result, control_sha256)
            if coverage is None:
                return None
            projected = dict(locator, coverage=coverage)
        slot.mkdir(mode=0o700, parents=True, exist_ok=True)
    core.exclusive(slot_ref, core.canonical(projected))
    if shared:
        # Expose only the closed original and its locator, using the existing
        # paper worker's read group. Native state files keep their original ACLs.
        from producer.nr_paper_runtime import _access
        gid = result['source']['record']['paper_worker_gid']
        for original in (path, slot_ref):
            _access(original, 0, gid, 0o440)
        for directory in (path.parent, slot.parent, slot):
            _access(directory, 0, gid, 0o750, directory=True)
    return locator


def read_retained_round(state_root, *, run_id, package_sha256, plan_sha256, source_sha256, archive_sha256,
                        engine_version='2026.10'):
    """Read a sealed TEST outcome from its locator, independently of current SQLite and control."""
    _need(all(type(s) is str and feedback.HEX.fullmatch(s) for s in (source_sha256,archive_sha256)), 'archive_pin')
    path = _archive_path(state_root, package_sha256, plan_sha256)
    result, _, _ = _archive_read(path, run_id, package_sha256, plan_sha256,
                                 source_sha256=source_sha256, archive_sha256=archive_sha256, engine_version=engine_version)
    return result
