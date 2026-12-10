import json
import unittest

from executor.live_first_entry_v1 import _holdout_diagnostics, _holdout_freeze
from producer.contract_v1 import ContractError, canonical, sha256


def native_json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


class DevelopmentPool(unittest.TestCase):
    def originals(self, *, mutation=None):
        strategy, strategy_hash = 'DiagnosticStrategy', 'a' * 64
        attempt, candidate, input_version = 'b' * 64, 'c' * 64, 'd' * 64
        symbols = [f'P{index:02}USDT' for index in range(30)]
        pairs = [symbol[:-4] + '/USDT:USDT' for symbol in symbols]
        startups = [170, 175, 185, 195]
        clock = 1768431600000
        point = dict(decision_candle_open_ms=clock, executable_open_ms=clock + 3600000,
                     long=[symbols[0]], short=[symbols[1]])
        empty = dict(decision_candle_open_ms=clock + 3600000, executable_open_ms=clock + 7200000,
                     long=[], short=[])
        packet = dict(pool=symbols, coarse_original_receipt='e' * 64, rebalance_points=[point, empty])
        packet_raw = native_json(packet)
        packet_sha = sha256(packet_raw.encode())
        csv = ('filename,strategy,has_bias,total_signals,biased_entry_signals,biased_exit_signals,biased_indicators\n'
               'strategy.py,DiagnosticStrategy,False,20,0,0,\n')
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

        def stage(tag, stdout):
            binding = dict(attempt_id=attempt, candidate_hash=candidate, input_version=input_version,
                           strategy_sha256=strategy_hash, stage_tag=tag, fine_analysis_execution=True,
                           generic_original_request_window='1768431600-1768442400')
            invocation = dict(input_binding=binding)
            invocation_hash = sha256(native_json(invocation).encode())
            core = dict(tag=tag, exit_code=0, timed_out=False, resource_stop=None, attempt_id=attempt,
                        invocation_binding=invocation_hash, stdout_sha256=sha256(stdout.encode()),
                        stderr_sha256=sha256(b''))
            raw = native_json(dict(status='EXITED', binding=invocation_hash, invocation=invocation, result=core))
            stages[tag] = dict(receipt=raw, stdout=stdout, stderr='')
            return dict(tag=tag, core_receipt_sha256=sha256(raw.encode()), core_result=core,
                        stdout_sha256=core['stdout_sha256'], stderr_sha256=core['stderr_sha256'])

        lookahead = stage('lookahead', '')
        lookahead.update(analysis_status='PASS',
                         analysis_artifacts=[dict(bytes=len(csv.encode()), sha256=sha256(csv.encode()))])
        recursive = stage('recursive', '')
        trace = native_json(dict(packet_sha256=packet_sha, clock_ms=clock, samples=rows))
        sample = stage(f'generic_recursive_{clock}',
                       'QF_V4_STARTUP_BINDING_V1 ' + native_json(marker) + '\nQF_GENERIC_RECURSIVE_V1 ' + trace)
        coverage = dict(status='PASS', scope='ORIGINAL_DECISIONS_FULL_POOL_DECLARED_AND_STRATEGY',
                        qualification='NOT_GRANTED', decision_count=1, pair_count=30, samples=120,
                        startup_candles=startups)
        result_raw = native_json(dict(schema='qf.fine-analysis-result.v1', execution_status='COMPLETE',
                                      qualification='NOT_GRANTED', diagnostic_scope='GENERIC_ADAPTED_FULL_POOL',
                                      attempt_id=attempt, candidate_hash=candidate, analysis_request_id='f' * 64,
                                      reports=dict(lookahead=lookahead, recursive=recursive), bounded_recursive=coverage,
                                      decision_coverage=dict(coverage=coverage, stages=[sample])))
        freeze = dict(schema='qf.live.development-freeze.v1', engine='2026.11', candidate_sha256='1' * 64,
                      cost_model_sha256='2' * 64, history_sha256='3' * 64, start='2026-01-15T00:00:00Z',
                      end='2026-01-15T02:00:00Z', preregistered_at='2026-01-15T03:00:00Z',
                      training_cutoff='NOT_APPLICABLE', pool_input_version=input_version,
                      pool_packet_sha256=packet_sha, pool_result_sha256=sha256(result_raw.encode()))
        diagnostics = dict(schema='qf.live.development-pool-diagnostics.v1',
                           freeze_sha256=sha256(canonical(freeze)), strategy=strategy, engine='2026.11',
                           lookahead=dict(exit_code=0, csv=csv), recursive=stages,
                           packet_original=packet_raw, result_original=result_raw)
        return (freeze, diagnostics, pairs, strategy_hash)

    def validate(self, freeze, diagnostics, pairs, strategy_hash):
        freeze_raw = canonical(freeze)
        _holdout_freeze(freeze_raw)
        _holdout_diagnostics(freeze_raw, canonical(diagnostics), diagnostics['strategy'], '2026.11',
                             development_pairs=pairs, strategy_source_sha256=strategy_hash)

    def test_same_attempt_through_root_diagnostic_entry(self):
        self.validate(*self.originals())

    def test_even_rehashed_originals_must_preserve_decisions(self):
        for mutation in ('different_score', 'wrong_direction', 'duplicate_sample'):
            with self.subTest(mutation=mutation), self.assertRaisesRegex(ContractError, 'live_development_pool_'):
                self.validate(*self.originals(mutation=mutation))

    def test_missing_freeze_pin_cannot_enable_pool_format(self):
        freeze, diagnostics, pairs, strategy_hash = self.originals()
        del freeze['pool_result_sha256']
        with self.assertRaisesRegex(ContractError, 'live_development_pool_freeze_binding'):
            self.validate(freeze, diagnostics, pairs, strategy_hash)
