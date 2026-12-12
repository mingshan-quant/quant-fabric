"""Build an unsigned TEST preview from existing originals in the compatibility view.

This offline helper does not register, nominate, sign, enqueue or grant a sample.
The caller supplies the existing S24 originals in the consumer's order and the
three immutable candidate files, never a verdict or an asserted profit.
"""
from datetime import timezone
from decimal import Decimal
import json
import re
from pathlib import Path

from executor import intake_v1, live_first_entry_v1 as entry
from producer.contract_v1 import ContractError, canonical, sha256, strict_json, utc


def forward_diagnostics(directory, *, freeze_raw, packet_raw, request_id, attempt_id,
                        strategy_sha256, reports=None, frozen_terminal_raw=None):
    """Assemble immutable SDK artifacts and run the existing S24 diagnostic reader.

    Supply the original freeze or just its diagnostic pins, engine and window
    for a pre-registration check. The latter cannot enter forward_preview.
    Request and attempt IDs must come from the independent job ledger.
    """
    from producer.fine_analysis_bridge import _small_regular_file

    remaining = entry.DEVELOPMENT_DIAGNOSTIC_MAX

    def read(name, *, empty=False):
        nonlocal remaining
        path = root / name
        if path.resolve() != path:
            raise ContractError('preview_artifact_path')
        raw = _small_regular_file(path, remaining, empty=empty)
        remaining -= len(raw)
        return raw.decode('utf-8')

    try:
        root = Path(directory)
        freeze = strict_json(freeze_raw)
        keys = entry._DEVELOPMENT_POOL_PINS | entry._FORWARD_POOL_PINS | {'start', 'end', 'engine'}
        if not isinstance(freeze, dict) or not keys <= freeze.keys() or freeze['engine'] != '2026.11':
            raise ContractError('preview_forward_pins')
        if freeze.keys() != keys:
            entry._holdout_freeze(freeze_raw)
        if type(packet_raw) is not bytes or len(packet_raw) > remaining:
            raise ContractError('preview_packet')
        remaining -= len(packet_raw)
        packet_text = packet_raw.decode()
        packet = entry._pool_pinned_json(packet_text, freeze['pool_packet_sha256'])
        result_text = read('result.json')
        result = entry._pool_pinned_json(result_text, freeze['pool_result_sha256'])
        if (result['attempt_id'] != attempt_id or result['analysis_request_id'] != request_id
                or result['execution_status'] != 'COMPLETE' or result['qualification'] != 'NOT_GRANTED'):
            raise ContractError('preview_terminal_identity')
        plan_text = read('execution/forward-plan.json')
        plan = entry._pool_pinned_json(plan_text, freeze['pool_forward_plan_sha256'])
        strategy = plan['strategy_class']
        if not entry._FORWARD_CLASS.fullmatch(strategy):
            raise ContractError('preview_strategy_class')
        if sha256(read('execution/strategies/' + strategy.lower() + '.py').encode()) != strategy_sha256:
            raise ContractError('preview_strategy_source')
        stages = {}
        # Never use filenames from the result. Reconstruct the entire grid including the terminal.
        tags = ['lookahead', 'recursive']
        for point in packet['rebalance_points']:
            clock = point['decision_candle_open_ms']
            if type(clock) is not int or not 0 <= clock < 10**16:
                raise ContractError('preview_stage_clock')
            tags.append(f'generic_recursive_{clock}')
        if len(set(tags)) != len(tags):
            raise ContractError('preview_stage_clock')
        for tag in tags:
            stages[tag] = dict(receipt=read(tag + '.execution.json'),
                               stdout=read(tag + '.stdout.txt', empty=True),
                               stderr=read(tag + '.stderr.txt', empty=True))
        terminal = read('execution/forward-terminal.json')
        if frozen_terminal_raw is not None:
            # Some original freezes pin a separately archived JSON representation.
            # Require both originals. Never manufacture bytes to match a digest.
            if (type(frozen_terminal_raw) is not bytes
                    or sha256(frozen_terminal_raw) != freeze['pool_forward_terminal_sha256']
                    or canonical(strict_json(frozen_terminal_raw)) != terminal.encode()):
                raise ContractError('preview_terminal_original')
            terminal = frozen_terminal_raw.decode()
        diagnostics = dict(schema='qf.live.development-forward-pool-diagnostics.v1',
                           freeze_sha256=sha256(freeze_raw), strategy=strategy, engine=freeze['engine'],
                           packet_original=packet_text, result_original=result_text,
                           plan_original=plan_text, terminal_original=terminal,
                           lookahead=dict(exit_code=result['reports']['lookahead']['core_result']['exit_code'],
                                          csv=read('lookahead.csv')), recursive=stages)
        if reports is not None:
            if set(reports) != {'baseline_report', 'candidate_report'}:
                raise ContractError('preview_drawdown_reports')
            for key, raw in reports.items():
                if (type(raw) is not bytes or len(raw) > remaining
                        or sha256(raw) != freeze['pool_realized_drawdown'][key + '_sha256']):
                    raise ContractError('preview_drawdown_reports')
                remaining -= len(raw)
            diagnostics['realized_drawdown_originals'] = {k: v.decode() for k, v in reports.items()}
        assembled = canonical(diagnostics)
        pairs = [symbol[:-4] + '/USDT:USDT' for symbol in packet['pool']]
        entry._holdout_diagnostics(freeze_raw, assembled, strategy, freeze['engine'],
                                   development_pairs=pairs, strategy_source_sha256=strategy_sha256)
        return assembled
    except ContractError:
        raise
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError, OverflowError) as exc:
        raise ContractError('preview_invalid_artifacts') from exc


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
