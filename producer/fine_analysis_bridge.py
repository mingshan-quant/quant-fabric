"""Build a deterministic diagnostic request from an existing fine-screen terminal.

This module never claims a research job, writes a journal, runs a backtest, or
confers qualification. The caller must persist and schedule requests separately.
"""
import math
from producer import freqai_research as F, freqai_historical_run as H


def request_for_terminal(root, experiment_id, *, minimum_trades):
    """Revalidate the original chain, recipe and archive before requesting analysis."""
    if type(minimum_trades) is not int or minimum_trades <= 0:
        raise ValueError('fine_bridge_minimum_trades')
    records, isolated = F._offline_records(root, [experiment_id], selection_only=False)
    record = records[experiment_id]
    terminal, result = record['latest'], record['result']
    if terminal['result']['state'] != 'DECIDED' or result is None:
        raise ValueError('fine_bridge_not_decided')
    decision = terminal['result']['decision']
    if decision.get('action') != 'CONTINUE_NEXT_READY' or decision.get('economic_qualification') != 'NOT_GRANTED':
        raise ValueError('fine_bridge_decision_scope')
    output = result['result']['output']
    if output.get('scope') != 'NATIVE_RULE_COST_SCENARIO' or output.get('economic_qualification') != 'NOT_GRANTED':
        raise ValueError('fine_bridge_output_scope')
    coarse = output['coarse_replay']
    if type(coarse.get('fee_multiplier')) is not int or coarse['fee_multiplier'] != 2:
        raise ValueError('fine_bridge_double_fee_required')
    metrics = output['metrics']
    trades = metrics['trades']
    profit, drawdown = metrics['Absolute profit'], metrics['Absolute drawdown']
    if type(trades) is not int or trades < minimum_trades:
        raise ValueError('fine_bridge_insufficient_trades')
    if any(type(x) not in (int, float) or not math.isfinite(x) for x in (profit, drawdown)) or profit <= 0 or drawdown < 0:
        raise ValueError('fine_bridge_metrics')
    artifact = output['evidence']['artifact']
    H.pinned(artifact, limit=16_000_000)
    body = dict(schema='qf.fine-analysis-request.v1', experiment_id=experiment_id,
                registration_record_id=record['origin']['record_id'],
                result_record_id=result['record_id'], terminal_record_id=terminal['record_id'],
                recipe_key=terminal['result']['recipe_key'], packet_sha256=coarse['packet_sha256'],
                report_sha256=artifact['sha256'], minimum_trades=minimum_trades,
                fee_multiplier=2, historical_profit=profit, historical_drawdown=drawdown,
                trades=trades, lookahead='NOT_EXECUTED', recursive='NOT_EXECUTED',
                economic_qualification='NOT_GRANTED')
    return dict(request_id=F.digest(body), **body, isolated_originals=isolated)
