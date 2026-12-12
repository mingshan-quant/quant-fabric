"""Supplied-price two-leg cost scenarios on ONE committed account.

No exchange, order client, model training, or strategy export. This is an
explicit simulator, never ACTUAL_FILL evidence. Spot principal and isolated
1x perp collateral compete for the same cash; an unfilled/partial second leg
does not erase the first leg's price risk. Unknown outcomes remain unknown.
Funding uses supplied raw settlement timestamps, rate and mark, without an
hourly join. Same-time eligibility is a stated scenario convention, not proof
of the venue's settlement ordering. Fees/slippage/fill fractions are supplied
assumptions; source references do not turn them into historical paid costs.
After an unknown fill or disposition, fee, funding and turnover fields cover
only the simulated flows still known; cash_flow_scope identifies that case.
"""
from decimal import Decimal, localcontext
import json
from pathlib import Path

from producer.research_evaluation import _decimal, _keys, _need, _text, _time


UNKNOWN = 'UNKNOWN'


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def _number(value):
    return format(value, 'f')


def _opening_restrictions(document):
    rows = document.get('venue_opening_restrictions', [])
    _need(type(rows) is list and len(rows) <= 10000, 'paired_venue_rules_bound')
    by_market = {}
    for row in rows:
        _keys(row, ('market','symbol','announced_at','starts_at','source_ref'),
              ('ends_at','settlement_at'))
        market, symbol = row['market'], _text(row['symbol'], 'venue_symbol')
        _need(market in ('SPOT','PERP'), 'paired_venue_market')
        announced = _time(row['announced_at'], 'venue_announced_at')
        starts = _time(row['starts_at'], 'venue_entry_restriction_start')
        ends = _time(row['ends_at'], 'venue_entry_restriction_end') if 'ends_at' in row else None
        settlement = _time(row['settlement_at'], 'venue_settlement_at') if 'settlement_at' in row else None
        _need(announced <= starts and (ends is None or starts < ends)
              and (settlement is None or ends is None and starts <= settlement),
              'paired_venue_rule_clock')
        ref = _text(row['source_ref'], 'venue_notice_source')
        by_market.setdefault((market, symbol), []).append((announced, starts, ends, settlement, ref))
    return by_market


def evaluate_pairs(document):
    """Replay frozen opportunities and prices; never generate trading signals.

    A leg specifies market PERP/SPOT, symbol, side LONG/SHORT, requested base
    quantity, filled_fraction (0..1 or UNKNOWN), entry_open/exit_open and their
    source refs. Both legs share entry_at; each has its own exit_at (including
    a declared failed-hedge unwind). Spot is long-only; no assumed borrow.
    Known fractional fills cancel the remainder at entry in this scenario.
    Grid points are pre-current-time events, except terminal forced exits.
    Supplied venue notices can block paired entry without removing its attempt.
    They describe opening restrictions, with an optional scheduled settlement.
    A scheduled settlement alone cannot provide the missing closing receipt.
    """
    with localcontext() as ctx:
        ctx.prec = 50
        return _evaluate(document)


def _evaluate(d):
    _need(d['schema'] == 'QF_PAIRED_COST_SCENARIO_V1' and d['data_use'] == 'SEEN_DEVELOPMENT',
          'paired_scenario_only')
    capital = _decimal(d['initial_capital_usdt'], 'capital', positive=True)
    grid = d['valuation_grid']
    start, end = [_time(grid[k], 'grid_clock') for k in ('start', 'end')]
    step = grid['step_seconds']
    _need(type(step) is int and 1 <= step <= 86400 and start < end
          and (end-start).total_seconds() % step == 0, 'paired_grid')
    _need((end-start).total_seconds()/step <= 100000, 'paired_grid_bound')
    model = d['cost_model']
    _need(model['basis'] == 'SUPPLIED_ESTIMATES_NOT_ACTUAL_FILLS', 'paired_cost_basis')
    fees = {k:_decimal(model['fee_per_side'][k], 'fee', nonnegative=True) for k in ('SPOT','PERP')}
    slip = _decimal(model['adverse_slippage_fraction'], 'slippage', nonnegative=True)
    _need(slip < 1 and all(v < 1 for v in fees.values()), 'paired_cost_range')
    _text(model['source_ref'], 'cost_model_source')
    _need(type(d['opportunities']) is list and len(d['opportunities']) <= 10000
          and type(d['funding']) is list and len(d['funding']) <= 100000
          and type(d['marks']) is list and len(d['marks']) <= 100000, 'paired_input_bound')
    events, seen, duplicates = [], {}, 0
    restrictions = _opening_restrictions(d)
    opportunities = {}
    for op in d['opportunities']:
        name = _text(op['opportunity_id'], 'opportunity_identity')
        raw = _canonical(op)
        if name in seen:
            _need(seen[name] == raw, 'paired_opportunity_conflict')
            duplicates += 1
            continue
        seen[name] = raw
        decided, entered = [_time(op[k], 'opportunity_clock') for k in ('decision_at','entry_at')]
        _need(start <= decided <= entered < end and type(op['inputs']) is list and op['inputs'],
              'paired_opportunity_clock')
        for item in op['inputs']:
            _text(item['source_ref'], 'decision_source')
            _need(_time(item['available_at'], 'available_at') <= decided, 'paired_future_input')
        _need(type(op['legs']) is list and len(op['legs']) == 2, 'paired_two_legs')
        keys, legs = set(), []
        for index, leg in enumerate(op['legs']):
            market, symbol = leg['market'], _text(leg['symbol'], 'leg_symbol')
            _need(market in fees and leg['side'] in ('LONG','SHORT')
                  and (market != 'SPOT' or leg['side'] == 'LONG'), 'paired_market_or_borrow')
            key = market, symbol
            _need(key not in keys, 'paired_duplicate_leg')
            keys.add(key)
            quantity = _decimal(leg['quantity'], 'quantity', positive=True)
            fraction = leg['filled_fraction']
            if fraction != UNKNOWN:
                fraction = _decimal(fraction, 'filled_fraction', nonnegative=True)
                _need(fraction <= 1, 'paired_overfill')
            opened, closed = [_decimal(leg[k], k, positive=True) for k in ('entry_open','exit_open')]
            exited = _time(leg['exit_at'], 'exit_at')
            _need(entered < exited <= end, 'paired_exit_clock')
            for field in ('entry_source_ref','exit_source_ref'):_text(leg[field], field)
            side = 1 if leg['side'] == 'LONG' else -1
            windows = restrictions.get(key, ())
            blocked = [ref for announced, starts, ends, _, ref in windows
                       if announced <= entered and starts <= entered and (ends is None or entered < ends)]
            settlement = min((at for _, _, _, at, _ in windows
                              if at is not None and entered < at <= exited), default=None)
            legs.append(dict(key=key, quantity=quantity, fraction=fraction, side=side,
                entry=opened*(1+side*slip), exit=closed*(1-side*slip), exit_at=exited,
                index=index, original=leg, blocked=blocked, settlement=settlement))
        opportunities[name] = (op, legs)
        events.append((entered, 3, name, 'ENTRY', legs))
        for leg in legs:
            leg_id = name+':'+str(leg['index'])
            if leg['settlement'] is not None:
                events.append((leg['settlement'], 0, leg_id, 'SETTLEMENT_UNKNOWN', leg))
            else:
                events.append((leg['exit_at'], 2, leg_id, 'EXIT', leg))
    # Raw timestamps are retained, not floored or inner-joined with hourly marks.
    settled = {}
    for f in d['funding']:
        at = _time(f['at'], 'settlement_at')
        symbol = _text(f['symbol'], 'funding_symbol')
        rate = _decimal(f['rate'], 'funding_rate')
        mark = _decimal(f['mark_price'], 'funding_mark', positive=True)
        _text(f['source_ref'], 'settlement_source')
        key = symbol, at
        raw = _canonical(f)
        if key in settled:
            _need(settled[key] == raw, 'paired_settlement_conflict')
            duplicates += 1
            continue
        settled[key] = raw
        if start <= at <= end:events.append((at, 1, symbol, 'FUNDING', (symbol, rate, mark)))
    marks = {}
    for m in d['marks']:
        key = _time(m['at'], 'mark_at'), m['market'], _text(m['symbol'], 'mark_symbol')
        _need(m['market'] in fees, 'mark_market')
        value = _decimal(m['price'], 'mark', positive=True)
        _text(m['source_ref'], 'mark_source')
        _need(key not in marks or marks[key] == value, 'paired_mark_conflict')
        marks[key] = value
    events.sort(key=lambda v:v[:3])
    cash = capital
    active, outcomes, path, changes = {}, [], [], []
    fees_total = funding_total = turnover = Decimal(0)
    uncertain = False
    gaps = set()

    def known_value(name, position, price):
        nonlocal uncertain
        if position['key'][0] == 'SPOT':
            return position['q']*price
        value = position['collateral']+position['side']*position['q']*(price-position['entry'])
        if value <= 0:
            # Future marks and exits cannot settle a leg whose disposition is unknown.
            uncertain = True
            gaps.add('ISOLATED_POSITION_INSOLVENT')
            del active[name]
            return None
        return value

    def sample(at, basis):
        equity = cash
        for name,p in tuple(active.items()):
            price = marks.get((at, *p['key']))
            if price is None:
                gaps.add('COMMON_TIME_MARK_MISSING:'+':'.join(p['key']))
                continue
            value = known_value(name, p, price)
            if value is not None:
                equity += value
        if equity <= 0:gaps.add('INSOLVENCY_OR_LIQUIDATION_NOT_MODELLED')
        if cash < 0:gaps.add('ISOLATED_COLLATERAL_OR_CASH_DEFICIT')
        path.append(dict(at=at.isoformat().replace('+00:00','Z'), basis=basis,
            equity_usdt=UNKNOWN if gaps else _number(equity), gaps=sorted(gaps),
            missing=sorted(gaps), free_cash_usdt=UNKNOWN if uncertain else _number(cash),
            open_legs=UNKNOWN if uncertain else len(active)))

    def apply(event):
        nonlocal cash, fees_total, funding_total, turnover, uncertain
        at, _, name, kind, body = event
        if kind == 'ENTRY':
            blocked = sorted({ref for p in body for ref in p['blocked']})
            if blocked:
                outcomes.append(dict(opportunity_id=name, status='UNFILLED_VENUE_OPENING_RESTRICTED',
                                     source_refs=blocked))
                return
            requested = sum((p['entry']*p['quantity']*(1+fees[p['key'][0]]) for p in body), Decimal(0))
            if uncertain:
                outcomes.append(dict(opportunity_id=name, status='UNKNOWN_NO_NEW_SIMULATED_FILL'))
                return
            if requested > cash or any(p['key'] in [a['key'] for a in active.values()] for p in body):
                outcomes.append(dict(opportunity_id=name, status='UNFILLED_CAPITAL_OR_EXISTING_LEG',
                    required_cash_usdt=_number(requested), available_cash_usdt=_number(cash)))
                return
            status = 'FILLED'
            for p in body:
                if p['fraction'] == UNKNOWN:
                    uncertain = True;gaps.add('UNKNOWN_ORDER_OUTCOME:'+name+':'+str(p['index']))
                    status = UNKNOWN
                    continue
                if p['fraction'] < 1:status = 'PARTIAL_OR_FAILED_LEG' if status != UNKNOWN else UNKNOWN
                q = p['quantity']*p['fraction']
                if not q:continue
                notional = q*p['entry'];fee = notional*fees[p['key'][0]]
                cash -= notional+fee
                active[name+':'+str(p['index'])] = dict(p, q=q, collateral=notional)
                fees_total += fee;turnover += notional
            outcomes.append(dict(opportunity_id=name, status=status,
                requested_reservation_usdt=_number(requested), cash_after_entry_usdt=_number(cash)))
        elif kind in ('EXIT','SETTLEMENT_UNKNOWN'):
            p = active.get(name)
            if p is None:return
            if kind == 'SETTLEMENT_UNKNOWN':
                del active[name]
                uncertain = True
                gaps.add('VENUE_SETTLEMENT_OUTCOME_UNKNOWN:'+':'.join(p['key']))
                return
            notional = p['q']*p['exit'];fee = notional*fees[p['key'][0]]
            proceeds = known_value(name, p, p['exit'])
            if proceeds is None:return
            del active[name]
            cash += proceeds-fee
            fees_total += fee;turnover += notional
        else:
            symbol, rate, mark = body
            quantity = Decimal(0)
            for leg_id,p in tuple(active.items()):
                if p['key'] == ('PERP',symbol) and known_value(leg_id,p,mark) is not None:
                    quantity += p['side']*p['q']
            funding = -quantity*mark*rate
            cash += funding;funding_total += funding
            if quantity:changes.append(dict(at=at.isoformat(), symbol=symbol,
                signed_quantity=_number(quantity), cash_usdt=_number(funding)))

    from datetime import timedelta
    cursor, point = 0, start
    while point <= end:
        while cursor < len(events) and (events[cursor][0] < point
                or point == end and events[cursor][0] == point):
            apply(events[cursor]);cursor += 1
        sample(point, 'PRE_INITIAL_EVENTS_FLAT_CAPITAL' if point == start else
            'POST_NATIVE_FORCE_EXIT_AT_END' if point == end else 'PRE_CURRENT_TIME_EVENTS_AT_OPEN')
        point += timedelta(seconds=step)
    return dict(scope='PAIRED_SUPPLIED_PRICE_COST_SCENARIO', status=UNKNOWN if gaps else 'SCENARIO_ACCOUNTING_ONLY',
        ranking_eligible=False, economic_qualification='NOT_GRANTED', fits=0,
        capital_basis='ALL_COMMITTED_ACCOUNT_CAPITAL', initial_capital_usdt=_number(capital),
        equity_usdt=path[-1]['equity_usdt'], net_pnl_usdt=(UNKNOWN if gaps else _number(cash-capital)),
        fees_usdt=_number(fees_total), funding_cash_usdt=_number(funding_total),
        executed_notional_usdt=_number(turnover), turnover_on_initial_capital=_number(turnover/capital),
        cash_flow_scope=('KNOWN_SIMULATED_SUBTOTALS_ONLY' if uncertain else 'ALL_SUPPLIED_SIMULATED_FLOWS'),
        duplicate_records=duplicates, outcomes=outcomes, funding_changes=changes, equity_path=path,
        missing=sorted(gaps), actual_costs='UNKNOWN_SUPPLIED_FEE_SLIPPAGE_AND_FILL_SCENARIO_ONLY',
        funding_eligibility='MODEL_OPEN_STRICT_BEFORE_SETTLEMENT_EXIT_AT_OR_AFTER_NOT_VENUE_ORDERING_PROOF',
        limits=['FIXED_1X_SCENARIO_NOT_LIVE_POLICY','NO_LIQUIDATION_OR_BORROW_MODEL',
                'PIT_UNIVERSE_AND_UNSEEN_CONFIRMATION_NOT_VERIFIED'])


def recipe_key(spec):
    from producer.freqai_historical_run import pinned
    from producer import freqai_research as F
    _need(set(spec) == {'backend','hypothesis','data_use','source_sha256','as_of','ready_at','inputs'}
          and spec['backend'] == 'PAIRED_COST_BACKTEST' and spec['data_use'] == 'SEEN_DEVELOPMENT'
          and set(spec['inputs']) == {'plan'}, 'paired_spec')
    _text(spec['hypothesis'], 'paired_hypothesis')
    _need(_time(spec['as_of'],'as_of') <= _time(spec['ready_at'],'ready_at'), 'paired_spec_clock')
    plan = json.loads(pinned(spec['inputs']['plan'], limit=500000).read_bytes())
    _need(plan['schema'] == 'QF_PAIRED_COST_PLAN_V1', 'paired_plan')
    return F.digest(dict(backend=spec['backend'], recipe_identity=plan['recipe_identity'],
        sources=plan['sources']))


def execute(root, experiment_id, spec):
    """Existing research slot/journal owns reservation, RESULT, and DECIDED."""
    from producer.freqai_historical_run import pinned, pinned_sources, paired_conflicts, InspectRunning
    from producer import freqai_research as F, runtime_context_v1 as R
    recipe_key(spec)
    if paired_conflicts(root, experiment_id):raise InspectRunning('prior_native_stage_unreconciled_no_new_child')
    _need(R.execution_guard(root)['ok'], 'paired_resource_wait')
    plan = json.loads(pinned(spec['inputs']['plan'], limit=500000).read_bytes())
    source = Path(__file__).resolve().parents[1]
    _need(set(plan['sources']) == {'producer/paired_backtest.py','producer/research_evaluation.py',
        'producer/freqai_research.py'}, 'paired_source_set')
    pinned_sources(source, plan['sources'])
    pin = plan['document']
    document = json.loads(pinned(pin,limit=64*1024*1024).read_bytes())
    _need(plan['recipe_identity']['document_sha256'] == pin['sha256'], 'paired_recipe_document')
    result = evaluate_pairs(document)
    S = F._core_supply(root)
    stage = Path(root)/'records'/experiment_id/'paired_backtest'
    with S.snapshot_writes(root):
        S.exclusive(stage/'RESULT.json', S.canonical(result)+b'\n')
    return dict({k:v for k,v in result.items() if k not in ('outcomes','funding_changes','equity_path')},
        artifact=dict(path=str(stage/'RESULT.json'),bytes=(stage/'RESULT.json').stat().st_size,
            sha256=S.file_hash(stage/'RESULT.json')), recipe_key=recipe_key(spec),
        opportunities=len(result['outcomes']), decision_scope='SCENARIO_ONLY_NOT_RANKING_OR_COMPLETE_COSTS')
