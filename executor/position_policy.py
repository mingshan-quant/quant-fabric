"""Account allocation policy and the native 2026.10 order planner.

No order client or scheduler. The protected prepare profile selects this policy;
signed strategy bytes select signals, parameters and pairs. Old run facts keep
their original policy. A new policy requires the existing explicit migration.
"""
from decimal import Decimal, ROUND_FLOOR
import math


LEGACY_POLICY = {'schema_version': 1, 'capital_usdt': '500', 'max_total_margin': '500',
    'max_pair_notional': '50', 'max_order_notional': '50', 'max_leverage': '1',
    'daily_loss_fraction': '0.05', 'drawdown_fraction': '0.20', 'risk_day': 'UTC',
    'signal_ttl_seconds': 60, 'max_pending_intents': 1, 'max_execution_concurrency': 1}


def dynamic_policy(drawdown_fraction=LEGACY_POLICY['drawdown_fraction']):
    """The existing threshold is inherited; there is no money or leverage cap."""
    return {'schema_version': 2, 'algorithm': 'VOL_STOP_SIGNAL_V1',
        'capital_source': 'ACCOUNT_EQUITY_AND_AVAILABLE_BALANCE',
        'drawdown_fraction': str(drawdown_fraction), 'risk_day': 'UTC',
        'signal_ttl_seconds': LEGACY_POLICY['signal_ttl_seconds'],
        'max_pending_intents': 1, 'max_execution_concurrency': 1,
        # Official configuration schema minimum. This is never an order amount:
        # the installed callback returns the frozen allocation or zero.
        'engine_stake_seed': '0.0001'}


def is_dynamic(value):
    if not isinstance(value, dict):
        return False
    policy = value.get('account_gate_scope', value).get('account_policy', value)
    return isinstance(policy, dict) and policy.get('schema_version') == 2


def policy_for(scope):
    policy = scope.get('account_policy', LEGACY_POLICY)
    return {**policy, 'signal_ttl_seconds': scope['signal_ttl_seconds']}


def decimal(value):
    if isinstance(value, bool):
        raise ValueError('position_decimal')
    result = Decimal(str(value))
    if not result.is_finite():
        raise ValueError('position_nonfinite')
    return result


def validate_policy(policy):
    expected = dynamic_policy(policy.get('drawdown_fraction'))
    expected['signal_ttl_seconds'] = policy.get('signal_ttl_seconds')
    if (policy != expected or not 0 < decimal(policy['drawdown_fraction']) < 1
            or type(policy['signal_ttl_seconds']) is not int or not 1 <= policy['signal_ttl_seconds'] <= 120):
        raise ValueError('dynamic_policy_fields')
    return policy


def liquidation_outside_stop(*, price, stop, liquidation, side):
    price, stop, liquidation = map(decimal, (price, stop, liquidation))
    return (0 <= liquidation < stop < price if side == 'long' else
            price < stop < liquidation if side == 'short' else False)


def allocation(*, equity, available, unreflected_reservations, weights, pair,
               volatility, stop_distance, exchange_max_leverage, fee_rate):
    """Baseline, not an optimum: cash has unit weight; signals compete with it.

    More/stronger signals increase the allocated fraction without a fixed stake
    or account percentage. Exchange-held margin is ALREADY absent from available.
    This function subtracts only unreflected local reservations and entry fees.
    """
    equity, available, reserved, vol, stop, maximum, fee = map(decimal,
        (equity, available, unreflected_reservations, volatility, stop_distance,
         exchange_max_leverage, fee_rate))
    weights = {k: decimal(v) for k, v in weights.items()}
    if (equity <= 0 or available < 0 or reserved < 0 or vol < 0 or not 0 < stop < 1
            or maximum < 1 or not 0 <= fee < 1 or pair not in weights
            or any(w < 0 for w in weights.values()) or weights[pair] <= 0):
        raise ValueError('dynamic_allocation_inputs')
    cash = min(equity, available) - reserved
    if cash <= 0:
        raise ValueError('dynamic_no_available_balance')
    weight = weights[pair]
    leverage = min(maximum, max(Decimal(1), (1 + weight).to_integral_value(rounding=ROUND_FLOOR)))
    margin = cash * weight / (1 + sum(weights.values())) / (1 + leverage * fee)
    return {'margin': str(margin), 'leverage': str(leverage),
        'available_before': str(available), 'equity': str(equity),
        'unreflected_reservations': str(reserved), 'fee_rate': str(fee),
        'weights': {k: str(v) for k, v in weights.items()},
        'volatility': str(vol), 'stop_distance': str(stop),
        'algorithm': 'VOL_STOP_SIGNAL_V1'}


def native_plan(bot, binding, control, pair, rate, side, ordertype):
    """Read-only planning against the same native wallet, markets and strategy.

    The native Binance liquidation estimator uses cached leverage tiers. Re-evaluate
    the tier after quantity precision. Nothing here submits or alters an order.
    """
    policy = validate_policy(binding['account_gate_scope']['account_policy'])
    account = control['account_gate']
    if account['source_sha256'] != control.get('live_venue', {}).get('source_sha256',
            account['source_sha256']):
        raise ValueError('dynamic_account_source_binding')
    stop = abs(decimal(bot.strategy.stoploss))
    if not 0 < stop < 1:
        raise ValueError('dynamic_initial_stop_required')
    # A frozen forecast strategy already declares its prediction/exit horizon.
    # Its near-total emergency stop is not its normal holding-period risk scale.
    horizon = getattr(bot.strategy, 'trade_horizon', None)
    selected_frame, cutoff = None, None
    if horizon is not None:
        import pandas as pd
        if type(horizon) is not int or horizon <= 0:
            raise ValueError('dynamic_forecast_horizon_required')
        selected_frame, _ = bot.dataprovider.get_analyzed_dataframe(pair, bot.strategy.timeframe)
        if selected_frame is None or selected_frame.empty:
            raise ValueError('dynamic_causal_signal_inputs_missing')
        cutoff = pd.Timestamp(selected_frame.iloc[-1]['date'])
    weights, selected_vol, signal_inputs = {}, None, {}
    for name in binding['pairs']:
        frame, _ = ((selected_frame, None) if name == pair and selected_frame is not None else
                    bot.dataprovider.get_analyzed_dataframe(name, bot.strategy.timeframe))
        if frame is not None and cutoff is not None:
            frame = frame.loc[pd.to_datetime(frame['date'], utc=True) <= cutoff]
        if frame is None or len(frame) < 3:
            continue
        row = frame.iloc[-1]
        if name != pair and not (row.get('enter_long') == 1 or row.get('enter_short') == 1):
            continue
        returns = frame['close'].astype(float).pct_change().dropna()
        # Existing frozen strategy warm-up controls the causal estimation window.
        count = max(2, int(bot.strategy.startup_candle_count))
        risk_distance = stop
        if horizon is not None:
            dates = pd.DatetimeIndex(pd.to_datetime(frame['date'], utc=True))
            if dates.hasnans or dates.has_duplicates or not dates.is_monotonic_increasing:
                raise ValueError('dynamic_forecast_candle_time_order')
            closes = frame['close'].astype(float).set_axis(dates)
            # Elapsed-time lookup: missing candles never become a shorter horizon.
            returns = (closes / closes.reindex(dates - pd.Timedelta(minutes=horizon)).to_numpy() - 1).dropna()
            column = f'&-return_{horizon}m'
            prediction = float(row.get(column, float('nan')))
            if row.get('do_predict') != 1 or not math.isfinite(prediction):
                continue
            strength = abs(prediction)
        else:
            strength = abs(float(returns.iloc[-1]))
        vol = float(returns.tail(count).std())
        if not math.isfinite(vol) or not math.isfinite(strength) or vol < 0:
            continue
        if horizon is not None:
            if vol <= 0:
                continue
            risk_distance = min(stop, decimal(vol))
            signal_inputs[name] = dict(column=column, prediction=str(prediction),
                horizon_minutes=horizon, volatility=str(vol), sample_count=len(returns.tail(count)),
                allocation_risk_distance=str(risk_distance), initial_stop_distance=str(stop),
                last_candle_at=dates[-1].isoformat(),
                model_version=str(row.get('qf_frozen_model_version', 'UNKNOWN')))
        weights[name] = decimal(strength) / (decimal(vol) + risk_distance)
        if name == pair:
            selected_vol = vol
    if selected_vol is None:
        raise ValueError('dynamic_causal_signal_inputs_missing')
    rate = decimal(rate)
    market = bot.exchange.markets[pair]
    if (not market.get('active') or not market.get('linear') or market.get('settle') != 'USDT'
            or not market.get('swap') or decimal(market.get('contractSize')) != 1):
        raise ValueError('dynamic_active_usdm_contract_required')
    fee = max(decimal(bot.exchange.get_fee(symbol=pair, taker_or_maker=kind))
              for kind in ('maker', 'taker'))
    available = min(decimal(account['available_balance']),
                    decimal(bot.wallets.get_available_stake_amount()))
    maximum = decimal(bot.exchange.get_max_leverage(pair, float(available)))
    plan = allocation(equity=account['equity'], available=available,
        unreflected_reservations=account['unreflected_reservations'], weights=weights,
        pair=pair, volatility=selected_vol, stop_distance=stop,
        exchange_max_leverage=maximum, fee_rate=fee)
    if horizon is not None:
        plan.update(algorithm='FORECAST_HORIZON_VOL_STOP_V1', signal_inputs=signal_inputs,
                    allocation_risk_distance=signal_inputs[pair]['allocation_risk_distance'])
    leverage, margin = decimal(plan['leverage']), decimal(plan['margin'])
    maximum = decimal(bot.exchange.get_max_leverage(pair, float(margin)))
    leverage = min(leverage, maximum)
    margin = min(margin, decimal(bot.exchange.get_max_pair_stake_amount(pair, float(rate), float(leverage))))
    amount = decimal(bot.exchange.amount_to_precision(pair, float(margin * leverage / rate)))
    notional = amount * rate
    margin = notional / leverage
    minimum = bot.exchange.get_min_pair_stake_amount(pair, float(rate), float(bot.strategy.stoploss), float(leverage))
    if (amount <= 0 or minimum is None or margin < decimal(minimum)
            or margin + notional * fee > available - decimal(account['unreflected_reservations'])):
        raise ValueError('dynamic_native_minimum_or_available_balance')
    liquidation = bot.exchange.dry_run_liquidation_price(pair=pair, open_rate=float(rate),
        is_short=side == 'short', amount=float(amount), stake_amount=float(margin),
        leverage=float(leverage), wallet_balance=float(margin), open_trades=[])
    stop_price = rate * (1 + stop / leverage if side == 'short' else 1 - stop / leverage)
    if liquidation is None or not liquidation_outside_stop(price=rate, stop=stop_price,
            liquidation=liquidation, side=side):
        raise ValueError('dynamic_liquidation_not_outside_stop')
    plan.update(margin=str(margin), leverage=str(leverage), notional=str(notional),
        amount=str(amount), price=str(rate), side=side, stop_price=str(stop_price),
        liquidation_price=str(liquidation), source_sha256=account['source_sha256'],
        policy=policy, observed_at=account['observed_at'])
    order = dict(amount=str(amount), price=str(rate), notional=str(notional),
                 fee_rate=str(fee), ordertype=ordertype)
    return order, plan


def frozen_stake(context, proposed_stake=None):
    """Installed custom_stake_amount must never expose Freqtrade's fallback."""
    try:
        plan = context.get()['position_plan']
        frozen = decimal(plan['margin'])
        value = min(decimal(proposed_stake), frozen)
        result = float(value)
        return result if frozen > 0 and value > 0 and math.isfinite(float(frozen)) and math.isfinite(result) else 0.0
    except Exception:
        return 0.0
