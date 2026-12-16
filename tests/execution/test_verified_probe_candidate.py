"""Execution-cost probe candidate: the signed probe plan must name the exact preregistration bytes the evidence
points to, the record digest those bytes carry under the declared algorithm, the same experiment and origin trial,
the frozen strategy inputs, pairs that narrow from registration to plan to configuration, a plan window inside the
registered sampling window, and a registration no later than the signature.  Everything is built in memory; no
engine, process, file, account, venue or order is touched."""
import copy
from datetime import datetime, timedelta, timezone
import json
import unittest

from executor import live_first_entry_v1 as L
from producer.contract_v1 import ContractError, canonical, sha256

SOURCE = 'OWNER_PROBE_AUTHORIZATION'
EXPERIMENT = 'experiment-7'
SIGNED = datetime(2026, 12, 10, tzinfo=timezone.utc)


def core_wire(body):
    return json.dumps(body, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


def default_wire(body):
    return json.dumps(body, sort_keys=True, allow_nan=False)


class Fixture:
    """A candidate that passes; each test breaks one part of it and calls again."""

    def __init__(self, algorithm='CORE_CANONICAL_V1', engine=None):
        self.algorithm = algorithm
        self.files = {'strategy.py': b'class ProbeStrategy:\n    pass\n',
                      'params.json': canonical({'buy': {'threshold': 3}}),
                      'config_fragment.json': canonical({'pairs': ['BTC/USDT:USDT']})}
        self.result = {'classification': 'FORWARD_PREREGISTRATION', 'experiment_id': EXPERIMENT,
                       'pairs': ['BTC/USDT:USDT', 'ETH/USDT:USDT', 'SOL/USDT:USDT'], 'note': 'café',
                       'execution_cost_sampling': {'purpose': L.PROBE, 'authorization_source': SOURCE,
                                                   'entry_sizing': 'VENUE_MINIMUM',
                                                   'start': '2026-12-01T00:00:00Z', 'end': '2026-12-31T00:00:00Z'}}
        if engine is not None:
            self.result['parent_paper'] = {'engine': engine}
        self.row = {'classification': 'FREQAI_EXPERIMENT', 'experiment_id': EXPERIMENT, 'result': self.result}
        self.plan = {'authorization_source': SOURCE, 'experiment_id': EXPERIMENT,
                     'pairs': ['BTC/USDT:USDT', 'ETH/USDT:USDT'],
                     'start': '2026-12-05T00:00:00Z', 'end': '2026-12-20T00:00:00Z'}
        if engine is not None:
            self.plan['engine'] = engine
        self.reference = {'record_digest_algorithm': algorithm}
        self.evidence = {'forward_refs': {'prereg_ref': self.reference}}
        self.prereg = None
        self.evidence_raw = None
        self.repin = True
        self.signed_at = SIGNED
        self.registered_at = SIGNED - timedelta(days=1)

    def pin(self):
        """Recompute every digest from the current parts, as an honest producer would."""
        wire = core_wire if self.algorithm == 'CORE_CANONICAL_V1' else default_wire
        body = {k: v for k, v in self.row.items() if k != 'record_id'}
        self.row['record_id'] = L.sha256(wire(body).encode())
        prereg = json.dumps(self.row, indent=1).encode()
        self.reference['sha256'] = sha256(prereg)
        self.plan.update(prereg_sha256=sha256(prereg), origin_trial_record_id=self.row['record_id'],
                         candidate_sha256=L.holdout_candidate_sha256(self.files))
        self.evidence['execution_probe'] = {'source': SOURCE, 'purpose': L.PROBE, 'experiment_id': EXPERIMENT,
                                            'origin_trial_record_id': self.row['record_id']}
        self.evidence['origin_trial_record_id'] = self.row['record_id']
        return prereg

    def call(self):
        if self.repin:
            self.prereg = self.pin()
            self.repin = False
        files = dict(self.files)
        files['evidence.json'] = (json.dumps(self.evidence).encode() if self.evidence_raw is None
                                  else self.evidence_raw)
        prereg = json.dumps(self.row, indent=1).encode() if self.prereg is None else self.prereg
        return L.verified_probe_candidate(files, self.plan, prereg, self.signed_at, self.registered_at)


class Base(unittest.TestCase):
    def refused(self, fx, reason='live_probe_candidate_binding'):
        with self.assertRaises(ContractError) as caught:
            fx.call()
        self.assertIs(type(caught.exception), ContractError)
        self.assertEqual(str(caught.exception), reason)

    def pinned(self, *args, **kwargs):
        fx = Fixture(*args, **kwargs)
        fx.call()
        return fx


class Passing(Base):
    def test_each_algorithm_and_engine_passes_and_returns_nothing(self):
        for algorithm in ('CORE_CANONICAL_V1', 'FREQAI_DEFAULT_JSON_V1'):
            for engine in (None, '2026.10', '2026.11'):
                with self.subTest(algorithm=algorithm, engine=engine):
                    self.assertIsNone(Fixture(algorithm, engine).call())

    def test_the_inputs_are_not_changed(self):
        fx = self.pinned()
        before = copy.deepcopy((fx.files, fx.plan, fx.row, fx.evidence))
        fx.call()
        self.assertEqual((fx.files, fx.plan, fx.row, fx.evidence), before)

    def test_a_plan_window_on_the_registered_bounds_passes(self):
        fx = self.pinned()
        fx.plan.update(start='2026-12-01T00:00:00Z', end='2026-12-31T00:00:00Z')
        self.assertIsNone(fx.call())

    def test_equal_pair_sets_pass(self):
        fx = Fixture()
        fx.plan['pairs'] = ['BTC/USDT:USDT']
        fx.result['pairs'] = ['BTC/USDT:USDT']
        self.assertIsNone(fx.call())

    def test_a_registration_at_the_signature_time_passes(self):
        fx = self.pinned()
        fx.registered_at = fx.signed_at
        self.assertIsNone(fx.call())

    def test_evidence_json_does_not_enter_the_candidate_digest(self):
        fx = self.pinned()
        fx.evidence['unrelated'] = [1, 2.5, 'x']
        self.assertIsNone(fx.call())

    def test_an_extra_reference_field_is_allowed(self):
        fx = self.pinned()
        fx.reference['note'] = 'kept'
        self.assertIsNone(fx.call())


class Reference(Base):
    def test_evidence_must_be_strict_json(self):
        for raw, reason in ((b'{"forward_refs":', 'invalid_data_json'), (b'\xff', 'invalid_data_json'),
                            (b'{"a":1,"a":2}', 'duplicate_data_key'), (b'{"a":NaN}', 'nonfinite_data_number'),
                            (b'{"a":1e999}', 'nonfinite_data_number')):
            with self.subTest(raw=raw):
                fx = self.pinned()
                fx.evidence_raw = raw
                self.refused(fx, reason)

    def test_evidence_must_carry_a_prereg_reference_object(self):
        for evidence in ({}, {'forward_refs': None}, {'forward_refs': []}, {'forward_refs': {}},
                         {'forward_refs': {'prereg_ref': 'x'}}, {'forward_refs': {'prereg_ref': ['x']}}):
            with self.subTest(evidence=evidence):
                fx = self.pinned()
                fx.evidence_raw = json.dumps(evidence).encode()
                self.refused(fx, 'live_probe_prereg_reference')

    def test_the_algorithm_must_be_one_of_the_two_declared(self):
        for algorithm in (None, 'core_canonical_v1', 'SHA256', '', ['CORE_CANONICAL_V1']):
            with self.subTest(algorithm=algorithm):
                fx = self.pinned()
                if algorithm is None:
                    del fx.reference['record_digest_algorithm']
                else:
                    fx.reference['record_digest_algorithm'] = algorithm
                self.refused(fx, 'live_probe_prereg_algorithm')

    def test_the_record_digest_must_use_the_declared_algorithm(self):
        for declared, used in (('CORE_CANONICAL_V1', 'FREQAI_DEFAULT_JSON_V1'),
                               ('FREQAI_DEFAULT_JSON_V1', 'CORE_CANONICAL_V1')):
            with self.subTest(declared=declared):
                fx = Fixture(used)
                fx.call()
                fx.reference['record_digest_algorithm'] = declared
                self.refused(fx)

    def test_the_record_digest_leaves_out_only_the_record_id(self):
        fx = self.pinned()
        body = dict(fx.row)
        fx.row['record_id'] = L.sha256(core_wire(body).encode())
        fx.repin = False
        fx.prereg = None
        self.refused(fx)

    def test_the_core_wire_keeps_non_ascii_text_as_is(self):
        fx = self.pinned()
        body = {k: v for k, v in fx.row.items() if k != 'record_id'}
        escaped = json.dumps(body, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(',', ':'))
        self.assertNotEqual(escaped, core_wire(body))
        fx.algorithm = 'CORE_CANONICAL_V1'
        fx.row['record_id'] = L.sha256(escaped.encode())
        fx.prereg = json.dumps(fx.row, indent=1).encode()
        fx.reference['sha256'] = fx.plan['prereg_sha256'] = sha256(fx.prereg)
        fx.plan['origin_trial_record_id'] = fx.row['record_id']
        fx.evidence['execution_probe']['origin_trial_record_id'] = fx.row['record_id']
        fx.evidence['origin_trial_record_id'] = fx.row['record_id']
        self.refused(fx)

    def test_the_default_wire_uses_the_json_defaults(self):
        for wire in (lambda b: json.dumps(b, sort_keys=True, allow_nan=False, ensure_ascii=False),
                     lambda b: json.dumps(b, sort_keys=True, allow_nan=False, separators=(',', ':')),
                     lambda b: json.dumps(b, allow_nan=False)):
            with self.subTest(wire=wire):
                fx = Fixture('FREQAI_DEFAULT_JSON_V1')
                fx.row = {'experiment_id': EXPERIMENT, 'result': fx.result, 'classification': 'FREQAI_EXPERIMENT'}
                fx.call()
                body = {k: v for k, v in fx.row.items() if k != 'record_id'}
                self.assertNotEqual(wire(body), default_wire(body))
                fx.row['record_id'] = L.sha256(wire(body).encode())
                fx.prereg = json.dumps(fx.row, indent=1).encode()
                fx.reference['sha256'] = fx.plan['prereg_sha256'] = sha256(fx.prereg)
                fx.plan['origin_trial_record_id'] = fx.row['record_id']
                fx.evidence['execution_probe']['origin_trial_record_id'] = fx.row['record_id']
                fx.evidence['origin_trial_record_id'] = fx.row['record_id']
                self.refused(fx)


class Preregistration(Base):
    def test_the_prereg_bytes_must_be_strict_json(self):
        for raw, reason in ((b'[', 'invalid_data_json'), (b'{"a":1,"a":1}', 'duplicate_data_key'),
                            (b'{"a":Infinity}', 'nonfinite_data_number')):
            with self.subTest(raw=raw):
                fx = self.pinned()
                fx.prereg = raw
                self.refused(fx, reason)

    def test_the_row_must_be_a_forward_preregistration(self):
        for row in ([], 'x', {}, {'result': None}, {'result': []},
                    {'result': {'classification': 'FREQAI_EXPERIMENT'}}, {'result': {}}):
            with self.subTest(row=row):
                fx = self.pinned()
                fx.prereg = json.dumps(row).encode()
                self.refused(fx)

    def test_the_prereg_bytes_must_match_the_reference_and_the_plan(self):
        fx = self.pinned()
        fx.prereg = fx.prereg + b'\n'
        self.refused(fx)
        fx = self.pinned()
        fx.reference['sha256'] = 'f' * 64
        self.refused(fx)
        fx = self.pinned()
        fx.plan['prereg_sha256'] = 'f' * 64
        self.refused(fx)
        fx = self.pinned()
        fx.plan['prereg_sha256'] = fx.reference['sha256'] = 'f' * 64
        self.refused(fx)
        fx = self.pinned()
        del fx.reference['sha256']
        self.refused(fx)

    def test_the_row_must_be_an_experiment_record(self):
        for classification in ('FORWARD_PREREGISTRATION', None, 'freqai_experiment'):
            with self.subTest(classification=classification):
                fx = Fixture()
                fx.row['classification'] = classification
                self.refused(fx)

    def test_the_record_id_must_match_the_body_and_the_plan(self):
        fx = self.pinned()
        fx.row['record_id'] = 'f' * 64
        fx.prereg = json.dumps(fx.row, indent=1).encode()
        fx.reference['sha256'] = fx.plan['prereg_sha256'] = sha256(fx.prereg)
        self.refused(fx)
        fx = self.pinned()
        fx.plan['origin_trial_record_id'] = 'f' * 64
        fx.evidence['execution_probe']['origin_trial_record_id'] = 'f' * 64
        fx.evidence['origin_trial_record_id'] = 'f' * 64
        self.refused(fx)

    def test_the_experiment_must_be_the_same_everywhere(self):
        for where in ('row', 'result', 'plan'):
            with self.subTest(where=where):
                fx = Fixture()
                {'row': fx.row, 'result': fx.result, 'plan': fx.plan}[where]['experiment_id'] = 'experiment-8'
                fx.prereg = fx.pin()
                fx.repin = False
                fx.evidence['execution_probe']['experiment_id'] = fx.plan['experiment_id']
                self.refused(fx)

    def test_an_experiment_changed_everywhere_together_passes(self):
        fx = Fixture()
        fx.row['experiment_id'] = fx.result['experiment_id'] = fx.plan['experiment_id'] = 'experiment-8'
        fx.prereg = fx.pin()
        fx.repin = False
        fx.evidence['execution_probe']['experiment_id'] = 'experiment-8'
        self.assertIsNone(fx.call())


class Evidence(Base):
    def test_the_execution_probe_must_be_exactly_the_plan_scope(self):
        changes = {'source': 'OTHER', 'purpose': 'ECONOMIC', 'experiment_id': 'experiment-8',
                   'origin_trial_record_id': 'f' * 64}
        for key, value in changes.items():
            with self.subTest(key=key):
                fx = self.pinned()
                fx.evidence['execution_probe'][key] = value
                self.refused(fx)
        for probe in ({'extra': 1}, None):
            with self.subTest(probe=probe):
                fx = self.pinned()
                if probe is None:
                    del fx.evidence['execution_probe']
                else:
                    fx.evidence['execution_probe'].update(probe)
                self.refused(fx)
        fx = self.pinned()
        del fx.evidence['execution_probe']['source']
        self.refused(fx)

    def test_the_evidence_must_name_the_origin_trial(self):
        for value in ('f' * 64, None):
            with self.subTest(value=value):
                fx = self.pinned()
                if value is None:
                    del fx.evidence['origin_trial_record_id']
                else:
                    fx.evidence['origin_trial_record_id'] = value
                self.refused(fx)

    def test_the_frozen_strategy_inputs_must_match_the_plan(self):
        for name in ('strategy.py', 'params.json'):
            with self.subTest(name=name):
                fx = self.pinned()
                fx.files[name] = fx.files[name] + b' '
                self.refused(fx)
        fx = self.pinned()
        fx.plan['candidate_sha256'] = 'f' * 64
        self.refused(fx)


class Pairs(Base):
    def test_the_registered_pairs_must_be_a_list_of_text(self):
        for pairs in (None, 'BTC/USDT:USDT', {'BTC/USDT:USDT': 1}, ['BTC/USDT:USDT', 'ETH/USDT:USDT', 1],
                      ['BTC/USDT:USDT', 'ETH/USDT:USDT', None]):
            with self.subTest(pairs=pairs):
                fx = Fixture()
                if pairs is None:
                    del fx.result['pairs']
                else:
                    fx.result['pairs'] = pairs
                self.refused(fx)

    def test_the_plan_pairs_must_be_registered(self):
        fx = Fixture()
        fx.result['pairs'] = ['BTC/USDT:USDT']
        self.refused(fx)

    def test_the_configured_pairs_must_be_in_the_plan(self):
        fx = Fixture()
        fx.files['config_fragment.json'] = canonical({'pairs': ['BTC/USDT:USDT', 'SOL/USDT:USDT']})
        self.refused(fx)
        fx = Fixture()
        fx.plan['pairs'] = ['ETH/USDT:USDT']
        self.refused(fx)

    def test_the_configuration_must_be_strict_json(self):
        fx = Fixture()
        fx.call()
        fx.files['config_fragment.json'] = b'{"pairs": ["BTC/USDT:USDT"], "pairs": []}'
        fx.repin = True
        with self.assertRaises(ContractError):
            fx.call()


class Window(Base):
    def test_the_plan_window_must_lie_inside_the_registered_window(self):
        for start, end in (('2026-11-30T23:59:59Z', '2026-12-20T00:00:00Z'),
                           ('2026-12-05T00:00:00Z', '2026-12-31T00:00:00.000001Z'),
                           ('2026-12-10T00:00:00Z', '2026-12-10T00:00:00Z'),
                           ('2026-12-11T00:00:00Z', '2026-12-10T00:00:00Z')):
            with self.subTest(start=start, end=end):
                fx = self.pinned()
                fx.plan.update(start=start, end=end)
                self.refused(fx)

    def test_plan_times_must_be_utc_text(self):
        for value in ('2026-12-05T00:00:00+00:00', '2026-12-05', 1765000000):
            with self.subTest(value=value):
                fx = self.pinned()
                fx.plan['start'] = value
                with self.assertRaises(ContractError) as caught:
                    fx.call()
                self.assertEqual(str(caught.exception), 'utc_z_required')

    def test_the_registered_sampling_scope_must_be_the_owner_probe(self):
        for key, value in (('purpose', 'ECONOMIC'), ('authorization_source', 'OTHER'),
                           ('entry_sizing', 'FULL'), ('extra', 1)):
            with self.subTest(key=key):
                fx = Fixture()
                fx.result['execution_cost_sampling'][key] = value
                self.refused(fx, 'live_probe_trial_scope')
        for scope in (None, [], 'x'):
            with self.subTest(scope=scope):
                fx = Fixture()
                fx.result['execution_cost_sampling'] = scope
                self.refused(fx, 'live_probe_trial_scope')
        fx = Fixture()
        fx.plan['authorization_source'] = 'OTHER'
        self.refused(fx, 'live_probe_trial_scope')

    def test_registered_bounds_must_be_ordered_utc_text(self):
        cases = ((('2026-12-01', '2026-12-31T00:00:00Z'), 'utc_z_required'),
                 (('2026-12-01T00:00:00Z', 20261231), 'utc_z_required'),
                 (('2026-13-01T00:00:00Z', '2026-12-31T00:00:00Z'), 'invalid_utc'),
                 (('2026-12-31T00:00:00Z', '2026-12-31T00:00:00Z'), 'live_probe_trial_window'),
                 (('2026-12-31T00:00:00Z', '2026-12-01T00:00:00Z'), 'live_probe_trial_window'))
        for (start, end), reason in cases:
            with self.subTest(start=start, end=end):
                fx = Fixture()
                fx.result['execution_cost_sampling'].update(start=start, end=end)
                self.refused(fx, reason)

    def test_the_registration_must_not_follow_the_signature(self):
        fx = self.pinned()
        fx.registered_at = fx.signed_at + timedelta(microseconds=1)
        self.refused(fx)


class Engine(Base):
    def test_the_registered_engine_must_be_the_plan_engine(self):
        for registered, planned in ((None, '2026.11'), ('2026.11', None), ('2026.10', '2026.11'),
                                    ('2026.11', '2026.10')):
            with self.subTest(registered=registered, planned=planned):
                fx = Fixture(engine=registered)
                if planned is None:
                    fx.plan.pop('engine', None)
                else:
                    fx.plan['engine'] = planned
                self.refused(fx, 'live_probe_engine_binding')

    def test_a_plan_engine_mismatch_is_raised_directly_and_reader_reasons_keep_their_cause(self):
        fx = Fixture(engine='2026.11')
        fx.plan['engine'] = '2026.10'
        with self.assertRaises(ContractError) as caught:
            fx.call()
        self.assertEqual(str(caught.exception), 'live_probe_engine_binding')
        self.assertIsNone(caught.exception.__cause__)
        for change, reason in (({'parent_paper': {'engine': '2026.12'}}, 'live_probe_engine_binding'),
                               ({'parent_paper': []}, 'live_probe_paper_binding')):
            with self.subTest(reason=reason):
                fx = Fixture()
                fx.result.update(change)
                with self.assertRaises(ContractError) as caught:
                    fx.call()
                self.assertEqual(str(caught.exception), reason)
                self.assertIs(type(caught.exception.__cause__), L.QuoteError)
                self.assertEqual(str(caught.exception.__cause__), reason)

    def test_an_unknown_registered_engine_is_refused(self):
        for engine in ('2026.12', '', None):
            with self.subTest(engine=engine):
                fx = Fixture()
                fx.result['parent_paper'] = {'engine': engine}
                fx.plan['engine'] = engine
                self.refused(fx, 'live_probe_engine_binding')

    def test_the_parent_paper_must_be_an_object(self):
        for paper in ([], 'x', None):
            with self.subTest(paper=paper):
                fx = Fixture()
                fx.result['parent_paper'] = paper
                self.refused(fx, 'live_probe_paper_binding')

    def test_the_window_is_read_before_the_engine(self):
        fx = Fixture(engine='2026.11')
        fx.plan['engine'] = '2026.10'
        fx.result['execution_cost_sampling']['entry_sizing'] = 'FULL'
        self.refused(fx, 'live_probe_trial_scope')


class Order(Base):
    def test_the_reference_is_read_before_the_preregistration(self):
        fx = self.pinned()
        fx.evidence_raw = b'{}'
        fx.prereg = b'['
        self.refused(fx, 'live_probe_prereg_reference')

    def test_the_row_shape_is_read_before_the_window(self):
        fx = self.pinned()
        fx.prereg = json.dumps({'result': {'classification': 'X', 'execution_cost_sampling': None}}).encode()
        self.refused(fx, 'live_probe_candidate_binding')

    def test_the_engine_is_read_before_the_algorithm(self):
        fx = Fixture(engine='2026.11')
        fx.call()
        fx.plan['engine'] = '2026.10'
        fx.reference['record_digest_algorithm'] = 'SHA256'
        self.refused(fx, 'live_probe_engine_binding')


if __name__ == '__main__':
    unittest.main()
