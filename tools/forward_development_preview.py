"""Build an unsigned TEST preview from existing originals in the compatibility view.

This offline helper does not register, nominate, sign, enqueue or grant a sample.
The caller supplies the existing S24 originals in the consumer's order and the
three immutable candidate files, never a verdict or an asserted profit.
"""
from datetime import timezone
from decimal import Decimal
import json
import re

from executor import intake_v1, live_first_entry_v1 as entry
from producer.contract_v1 import ContractError, canonical, sha256, strict_json, utc


def forward_preview(originals, inputs, *, strategy, evaluation_sha256, registration_sha256,
                    now, not_after):
    """Return request bytes and package files for offline comparison only."""
    if set(inputs) != {'strategy.py', 'params.json', 'config_fragment.json'}:
        raise ContractError('preview_candidate_files')
    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,95}', strategy):
        raise ContractError('preview_strategy_class')
    if now.utcoffset() is None or not_after.utcoffset() is None or not_after <= now:
        raise ContractError('preview_expired')
    freeze, evaluation, cost, registration, model, diagnostics = originals
    # The evaluation is the root of the diagnostic chain. Its bytes and the
    # independently observed registration must match the caller's original pins.
    if sha256(evaluation) != evaluation_sha256 or sha256(registration) != registration_sha256:
        raise ContractError('preview_original_identity')
    files = {**inputs, 'evidence.json': canonical({'freqtrade_version': '2026.11'})}
    decision = entry.verified_holdout_decision(
        freeze, evaluation, cost, registration, model, diagnostics, files, now,
        strategy=strategy, kind=entry.DEVELOPMENT)
    risk = decision.get('realized_drawdown')
    if risk is None or decision['economic_qualification'] != 'NOT_GRANTED':
        raise ContractError('preview_forward_drawdown')
    frozen = strict_json(freeze)
    assessed = strict_json(evaluation)
    if utc(assessed['evaluated_at']) > now:
        raise ContractError('preview_evaluation_clock')
    # The S24 reader has verified the report digest, window, pair set, fees,
    # simultaneous-close drawdown and the net from natural exits.
    proof = strict_json(diagnostics, limit=entry.DEVELOPMENT_DIAGNOSTIC_MAX)
    raw = proof['realized_drawdown_originals']['candidate_report']
    trades = json.loads(raw, parse_float=Decimal)['strategy'][strategy]['trades']
    count = sum(t['exit_reason'] not in ('force_exit', 'force_sell') for t in trades)
    coverage = strict_json(model)['coverage']
    files['evidence.json'] = canonical(dict(
        decision='TEST', qualification=entry.DEVELOPMENT, formal_qualification='NOT_GRANTED',
        freqtrade_version=frozen['engine'], data_interval=[frozen['start'], frozen['end']],
        data_sha256=frozen['history_sha256'], generated_at=assessed['evaluated_at'],
        fee_basis=coverage['commission'], funding_basis=coverage['funding'],
        lookahead=assessed['lookahead'], recursive=assessed['recursive'],
        walk_forward='NOT_EVALUATED', double_cost='PASS',
        trade_count=count, profit=decision['net_usdt'], max_drawdown=risk['candidate_usdt'],
        realized_drawdown_basis=risk['basis'], total_exits=len(trades),
        net_including_forced_usdt=format(sum(t['profit_abs'] for t in trades), 'f'),
        forward_plan_sha256=frozen['pool_forward_plan_sha256'],
        result_sha256=frozen['pool_result_sha256'], terminal_sha256=frozen['pool_forward_terminal_sha256'],
        double_cost_report_sha256=sha256(raw.encode())))
    pins = {key: dict(sha256=sha256(data), bytes=len(data)) for key, data in files.items()}
    # Only the content check is applicable to an unsigned preview.
    intake_v1.validate_contents({'test': True, 'files': pins}, files)
    request = canonical(dict(
        schema='qf.native.development-package.v1', strategy_class=strategy,
        not_after=not_after.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z'),
        files={name: pin['sha256'] for name, pin in pins.items()},
        freeze_sha256=sha256(freeze), registration_sha256=registration_sha256,
        evaluation_sha256=evaluation_sha256))
    return request, files
