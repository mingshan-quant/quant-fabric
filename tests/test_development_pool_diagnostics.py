from datetime import datetime, timezone
import json
import unittest

from executor.live_first_entry_v1 import (DEVELOPMENT, _holdout_diagnostics, _holdout_freeze,
                                         holdout_candidate_sha256, holdout_registration,
                                         verified_holdout_decision)
from producer.contract_v1 import ContractError, canonical, sha256


def native_json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


class DevelopmentPool(unittest.TestCase):
    def originals(self, *, mutation=None, strategy_hash='a' * 64, forward=False):
        strategy = 'QFForward1234567890123456' if forward else 'DiagnosticStrategy'
        attempt, candidate, input_version = 'b' * 64, 'c' * 64, 'd' * 64
        symbols = [f'P{index:02}USDT' for index in range(30)]
        pairs = [symbol[:-4] + '/USDT:USDT' for symbol in symbols]
        startups = [170, 175, 185, 195]
        clock = 1768431600000
        point = dict(decision_candle_open_ms=clock, executable_open_ms=clock + 3600000,
                     long=[symbols[0]], short=[symbols[1]])
        empty = dict(decision_candle_open_ms=clock + 3600000, executable_open_ms=clock + 7200000,
                     long=[], short=[])
        points = [point, empty]
        if mutation == 'truncated_clock':
            points.pop()
        if mutation == 'at_window_end':
            points.append(dict(empty, decision_candle_open_ms=clock + 7200000,
                               executable_open_ms=clock + 10800000))
        if mutation == 'wrong_executable_clock':
            empty['executable_open_ms'] += 1
        packet = dict(pool=symbols, coarse_original_receipt='e' * 64, period_hours=1,
                      data_end_ms=1768442400000, rebalance_points=points)
        packet_raw = native_json(packet)
        packet_sha = sha256(packet_raw.encode())
        terminal_pin = plan_pin = None
        request_id = 'f' * 64
        if forward:
            terminal = dict(schema='qf.expression-forward-terminal-target-research.v1',
                            packet_sha256=packet_sha, receipt_sha256=packet['coarse_original_receipt'],
                            input_identity_sha256='4' * 64,
                            **dict(empty, long=[symbols[2]], short=[symbols[3]]))
            terminal['identity_sha256'] = sha256(canonical(terminal))
            terminal_raw = native_json(terminal)
            terminal_pin = sha256(terminal_raw.encode())
            plan = dict(schema='qf.fine-analysis-plan.v5-forward-research', finite_plan_id='5' * 64,
                        finite_request_id='6' * 64, finite_source_sha256='7' * 64,
                        finite_last_execution_ms=empty['executable_open_ms'], packet_sha256=packet_sha,
                        strategy_sha256=strategy_hash, strategy_class=strategy,
                        terminal_target_sha256=terminal['identity_sha256'])
            request_id = sha256(json.dumps(dict(plan, schema='qf.fine-analysis-forward-request-research.v1'),
                                           sort_keys=True, allow_nan=False).encode())
            plan.update(request_id=request_id, input_version=input_version, timerange='1768431600-1768442400',
                        source_manifest_sha256='8' * 64, fee_multiplier=2,
                        startup_proposal={'effective': startups, 'strategy_startup': startups[0]})
            if mutation == 'wrong_plan_fee':
                plan['fee_multiplier'] = 1
            plan_raw = json.dumps(plan, sort_keys=True, allow_nan=False)
            plan_pin = sha256(plan_raw.encode())
            candidate = sha256(canonical({'schema': 'qf.fine-analysis-candidate.v1', 'plan_id': plan_pin}))
        csv = ('filename,strategy,has_bias,total_signals,biased_entry_signals,biased_exit_signals,biased_indicators\n'
               f'strategy.py,{strategy},False,{19 if mutation == "too_few_signals" else 20},0,0,\n')
        rows = []
        for pair in pairs:
            for startup in startups:
                signal = dict(clock_ms=clock, score=.25, eligible=30, rebalance=True,
                              long=pair == pairs[0], short=pair == pairs[1])
                rows.append(dict(pair=pair, startup=startup, base_rows=200, part_rows=startup,
                                 base=signal, part=dict(signal)))
        if mutation == 'different_score':
            rows[-1]['part']['score'] = .26
        if mutation == 'wrong_direction':
            rows[0]['base']['long'] = rows[0]['part']['long'] = False
        if mutation == 'duplicate_sample':
            rows[-1] = rows[0]
        marker = dict(schema='qf.expression-startup-binding-research.v1', scope='ISOLATED_UNAUTHENTICATED',
                      qualification='NOT_GRANTED', attempt_id=attempt, candidate_hash=candidate,
                      source_sha256=strategy_hash, packet_sha256=packet_sha,
                      receipt_sha256=packet['coarse_original_receipt'], startup_hours=startups[0])
        stages = {}
        marker_prefix = 'QF_V4_STARTUP_BINDING_V1 '
        if forward:
            marker_prefix = 'QF_FORWARD_STARTUP_BINDING_V1 '
            marker.update(schema='qf.expression-forward-startup-binding-research.v1', analysis_plan_id=plan_pin,
                          **{key: plan[key] for key in ('strategy_class', 'finite_source_sha256',
                              'finite_last_execution_ms', 'terminal_target_sha256')})

        def stage(tag, stdout):
            binding = dict(attempt_id=attempt, candidate_hash=candidate, input_version=input_version,
                           strategy_sha256=strategy_hash, stage_tag=tag, fine_analysis_execution=True,
                           generic_original_request_window='1768431600-1768442400')
            invocation = dict(input_binding=binding)
            if forward:
                mode = 'lookahead-analysis' if tag == 'lookahead' else 'recursive-analysis'
                at = int(tag.rsplit('_', 1)[1]) if tag.startswith('generic_recursive_') else None
                interval = (binding['generic_original_request_window'] if at is None
                            else f'{at // 1000 - 86400}-{at // 1000 + 3600}')
                proof = {key: plan[key] for key in ('strategy_class', 'finite_source_sha256',
                                                    'terminal_target_sha256')}
                proof['analysis_plan_id'] = plan_pin
                contract = dict(mode=mode, timerange=interval, packet_sha256=packet_sha,
                                attempt_id=attempt, candidate_hash=candidate, strategy_sha256=strategy_hash,
                                v4_startup=plan['startup_proposal'], forward=proof)
                if at is not None:
                    contract['clock_ms'] = at
                if mutation == 'wrong_terminal_invocation' and at == empty['decision_candle_open_ms']:
                    contract['timerange'] = binding['generic_original_request_window']
                binding['generic_analysis_adapter'] = {'contract': contract}
                invocation['argv'] = ['-m', 'freqtrade', mode, '--strategy', strategy, '--timerange', interval]
            invocation_hash = sha256(native_json(invocation).encode())
            core = dict(tag=tag, exit_code=0, timed_out=False, resource_stop=None, attempt_id=attempt,
                        invocation_binding=invocation_hash, stdout_sha256=sha256(stdout.encode()),
                        stderr_sha256=sha256(b''))
            raw = native_json(dict(status='EXITED', binding=invocation_hash, invocation=invocation, result=core))
            stages[tag] = dict(receipt=raw, stdout=stdout, stderr='')
            return dict(tag=tag, core_receipt_sha256=sha256(raw.encode()), core_result=core,
                        stdout_sha256=core['stdout_sha256'], stderr_sha256=core['stderr_sha256'])

        original_marker = marker_prefix + native_json(marker) + '\n'
        lookahead = stage('lookahead', original_marker if forward else '')
        lookahead.update(analysis_status='PASS',
                         analysis_artifacts=[dict(bytes=len(csv.encode()), sha256=sha256(csv.encode()))])
        recursive_output = ('No variance on indicator(s) found due to recursive formula.\n'
                            'No lookahead bias on indicators found.\n')
        if mutation == 'recursive_bias':
            recursive_output += '=> found lookahead in indicator X\n'
        recursive = stage('recursive', (original_marker if forward else '') + recursive_output)
        recursive['analysis_status'] = 'FAIL' if mutation == 'recursive_failed' else 'UNKNOWN'
        trace = native_json(dict(packet_sha256=packet_sha, clock_ms=clock, samples=rows))
        samples = [stage(f'generic_recursive_{clock}', original_marker + 'QF_GENERIC_RECURSIVE_V1 ' + trace)]
        coverage = dict(status='PASS', scope='ORIGINAL_DECISIONS_FULL_POOL_DECLARED_AND_STRATEGY',
                        qualification='NOT_GRANTED', decision_count=1, pair_count=30, samples=120,
                        startup_candles=startups)
        scope = 'GENERIC_ADAPTED_FULL_POOL'
        if forward:
            scope = 'FORWARD_ADAPTED_FULL_POOL'
            at = terminal['decision_candle_open_ms']
            terminal_rows = []
            for original in rows:
                point = dict(original['base'], clock_ms=at, long=original['pair'] == pairs[2],
                             short=original['pair'] == pairs[3])
                terminal_rows.append(dict(original, base=point, part=dict(point)))
            if mutation == 'missing_terminal_sample':
                terminal_rows.pop()
            if mutation == 'wrong_terminal_target':
                for sample in terminal_rows[:4]:
                    sample['base']['long'] = sample['part']['long'] = True
            if mutation != 'missing_terminal_stage':
                terminal_marker = original_marker
                if mutation == 'wrong_attempt':
                    terminal_marker = marker_prefix + native_json(dict(marker, attempt_id='9' * 64)) + '\n'
                if mutation == 'old_terminal_marker':
                    terminal_marker = 'QF_V4_STARTUP_BINDING_V1 ' + native_json(marker) + '\n'
                trace = native_json(dict(packet_sha256=packet_sha, clock_ms=at, samples=terminal_rows))
                samples.append(stage(f'generic_recursive_{at}', terminal_marker + 'QF_GENERIC_RECURSIVE_V1 ' + trace))
            coverage.update(scope='FORWARD_DECISIONS_AND_TERMINAL_FULL_POOL', decision_count=2, samples=240,
                            terminal_target_sha256=terminal['identity_sha256'])
        result = dict(schema='qf.fine-analysis-result.v1', execution_status='COMPLETE',
                      qualification='NOT_GRANTED', diagnostic_scope=scope,
                      attempt_id=attempt, candidate_hash=candidate, analysis_request_id=request_id,
                      reports=dict(lookahead=lookahead, recursive=recursive), bounded_recursive=coverage,
                      decision_coverage=dict(coverage=coverage, stages=samples))
        if forward:
            result.update(analysis_plan_id=plan_pin,
                          source_code={'manifest_sha256': '0' * 64 if mutation == 'wrong_manifest'
                                       else plan['source_manifest_sha256']})
        result_raw = native_json(result)
        freeze = dict(schema='qf.live.development-freeze.v1', engine='2026.11', candidate_sha256='1' * 64,
                      cost_model_sha256='2' * 64, history_sha256='3' * 64, start='2026-01-15T00:00:00Z',
                      end='2026-01-15T02:00:00Z', preregistered_at='2026-01-15T03:00:00Z',
                      training_cutoff='NOT_APPLICABLE', pool_input_version=input_version,
                      pool_packet_sha256=packet_sha, pool_result_sha256=sha256(result_raw.encode()))
        if forward:
            freeze.update(pool_forward_plan_sha256=plan_pin, pool_forward_terminal_sha256=terminal_pin)
        diagnostics = dict(schema='qf.live.development-pool-diagnostics.v1',
                           freeze_sha256=sha256(canonical(freeze)), strategy=strategy, engine='2026.11',
                           lookahead=dict(exit_code=0, csv=csv), recursive=stages,
                           packet_original=packet_raw, result_original=result_raw)
        if forward:
            diagnostics.update(schema='qf.live.development-forward-pool-diagnostics.v1',
                               plan_original=plan_raw, terminal_original=terminal_raw)
        return (freeze, diagnostics, pairs, strategy_hash)

    def validate(self, freeze, diagnostics, pairs, strategy_hash):
        freeze_raw = canonical(freeze)
        _holdout_freeze(freeze_raw)
        _holdout_diagnostics(freeze_raw, canonical(diagnostics), diagnostics['strategy'], '2026.11',
                             development_pairs=pairs, strategy_source_sha256=strategy_hash)

    def test_same_attempt_through_root_diagnostic_entry(self):
        self.validate(*self.originals())

    def test_forward_full_pool_requires_its_own_plan_and_terminal(self):
        self.validate(*self.originals(forward=True))
        freeze, diagnostics, pairs, strategy_hash = self.originals(forward=True)
        for key in ('pool_forward_plan_sha256', 'pool_forward_terminal_sha256'):
            del freeze[key]
        diagnostics['freeze_sha256'] = sha256(canonical(freeze))
        with self.assertRaisesRegex(ContractError, 'live_development_forward_scope'):
            self.validate(freeze, diagnostics, pairs, strategy_hash)

    def test_forward_rejects_attempt_stage_and_target_even_when_receipts_rehash(self):
        for mutation in ('wrong_attempt', 'old_terminal_marker', 'missing_terminal_stage',
                         'missing_terminal_sample', 'wrong_terminal_target', 'wrong_terminal_invocation',
                         'wrong_plan_fee', 'wrong_manifest', 'too_few_signals'):
            with self.subTest(mutation=mutation), self.assertRaisesRegex(ContractError, 'live_'):
                self.validate(*self.originals(forward=True, mutation=mutation))

    def test_even_rehashed_originals_must_preserve_decisions(self):
        for mutation in ('different_score', 'wrong_direction', 'duplicate_sample'):
            with self.subTest(mutation=mutation), self.assertRaisesRegex(ContractError, 'live_development_pool_'):
                self.validate(*self.originals(mutation=mutation))

    def test_rejects_rehashed_recursive_failures(self):
        for mutation in ('recursive_bias', 'recursive_failed'):
            with self.subTest(mutation=mutation), self.assertRaisesRegex(ContractError, 'recursive'):
                self.validate(*self.originals(mutation=mutation))

    def test_rejects_rehashed_incomplete_or_changed_clock(self):
        for mutation in ('truncated_clock', 'at_window_end', 'wrong_executable_clock'):
            with self.subTest(mutation=mutation), self.assertRaisesRegex(ContractError, 'live_development_pool_clock'):
                self.validate(*self.originals(mutation=mutation))

    def decide(self, *, params, timeframe='1h', forward=False):
        name = 'QFForward1234567890123456' if forward else 'DiagnosticStrategy'
        strategy = f'class {name}:\n    pass\n'.encode()
        freeze, diagnostics, pairs, _ = self.originals(strategy_hash=sha256(strategy), forward=forward)
        fragment = dict(pairs=pairs, timeframe=timeframe, trading_mode='futures',
                        margin_mode='isolated', leverage_max='EXCHANGE')
        files = {'strategy.py': strategy, 'params.json': canonical(params),
                 'config_fragment.json': canonical(fragment),
                 'evidence.json': canonical({'freqtrade_version': '2026.11'})}
        model = canonical(dict(schema='qf.live.development-cost-model.v1', evaluator_sha256='a' * 64,
                               commission_multiplier=2,
                               coverage=dict(commission='QUOTE_COMMISSION_PER_FILL', funding='SIGNED_SETTLEMENT',
                                             slippage='TO_MEASURE_LIVE', unfilled='TO_MEASURE_LIVE')))
        freeze.update(candidate_sha256=holdout_candidate_sha256(files), cost_model_sha256=sha256(model))
        freeze_raw = canonical(freeze)
        diagnostics['freeze_sha256'] = sha256(freeze_raw)
        diagnostic_raw = canonical(diagnostics)
        evaluated = datetime(2026, 1, 15, 3, tzinfo=timezone.utc)
        registration = holdout_registration(freeze_raw, 'd' * 40, evaluated, model_raw=model,
                                            kind=DEVELOPMENT)
        costs = canonical(dict(schema='qf.live.development-cost-result.v1', freeze_sha256=sha256(freeze_raw),
                               cost_model_sha256=sha256(model), evaluator_sha256='a' * 64, gross_usdt='1.00',
                               commission_usdt='0.10', funding_usdt='0', engine='2026.11',
                               history_sha256=freeze['history_sha256']))
        evaluation = canonical(dict(schema='qf.live.development-evaluation.v1', freeze_sha256=sha256(freeze_raw),
                                    raw_evaluation_sha256=sha256(costs), diagnostics_sha256=sha256(diagnostic_raw),
                                    evaluated_at='2026-01-15T03:00:00Z', lookahead='PASS', recursive='PASS'))
        return verified_holdout_decision(freeze_raw, evaluation, costs, registration, model, diagnostic_raw,
                                         files, evaluated, strategy=name, kind=DEVELOPMENT)

    def test_full_pool_uses_the_frozen_default_parameters_and_fragment(self):
        self.assertEqual(self.decide(params={})['net_usdt'], '0.80')
        self.assertEqual(self.decide(params={}, forward=True)['net_usdt'], '0.80')
        with self.subTest(which='params'), self.assertRaisesRegex(ContractError, 'live_development_pool_params_binding'):
            self.decide(params={'buy': {'threshold': '0.9'}})
        with self.subTest(which='config'), self.assertRaisesRegex(ContractError, 'live_development_pool_config_binding'):
            self.decide(params={}, timeframe='5m')

    def test_missing_freeze_pin_cannot_enable_pool_format(self):
        freeze, diagnostics, pairs, strategy_hash = self.originals()
        del freeze['pool_result_sha256']
        with self.assertRaisesRegex(ContractError, 'live_development_pool_freeze_binding'):
            self.validate(freeze, diagnostics, pairs, strategy_hash)
