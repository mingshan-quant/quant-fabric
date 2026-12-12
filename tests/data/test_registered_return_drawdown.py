"""The original account drawdown policy constrains new registered rule admissions."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core/producer"))

from executor.freqtrade_consumer import Consumer
from executor.intake_v1 import Intake
from executor.position_policy import dynamic_policy, RULE_PROBE
from producer.contract_v1 import ContractError, canonical, sha256


class RegisteredReturnDrawdown(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.consumer = Consumer(Intake(root/'intake'),root/'consumer')
        self.originals = self.consumer.directory/'live_entry_receipts'/'originals'
        self.originals.mkdir(parents=True,mode=0o700)
        self.scope = dict(environment='LIVE', exchange='binance', account_id='fixture',
            account_policy=dynamic_policy('0.1',algorithm=RULE_PROBE,
                                          rule_probe=dict(strategy_sha256='a'*64,plan_sha256='b'*64)))
        self.account = ['LIVE','binance','fixture']
        self.prior = dynamic_policy('0.20',algorithm='FORECAST_HORIZON_EXPOSURE_V1',horizon_minutes=60)
        self.document = dict(
            source='14_ledgers/research_live_consumer_v1/consumer.sqlite3::runs.record.account_gate_scope.account_policy',
            account_scope_sha256=sha256(canonical(self.account)),account_policy=self.prior,
            account_policy_sha256=sha256(canonical(self.prior)))
        self.comparison = dict(drawdown_within_original_limit=True)

    def put(self, doc, *, raw=None):
        raw = canonical(doc) if raw is None else raw
        pin = sha256(raw)
        path = self.originals/(pin+'.json')
        path.write_bytes(raw)
        path.chmod(0o600)
        return pin

    def bind(self, pin, *, promotion=None):
        evidence = dict(comparison_checks=self.comparison,generated_return_replay_ref={})
        if pin is not None:
            evidence['paper_drawdown_policy_sha256'] = pin
        binding = {}
        self.consumer._bind_return_probe_drawdown(dict(account_gate_scope=self.scope),
            {'evidence.json':canonical(evidence)},({},canonical(dict(result=dict(promotion=promotion or {}))),binding))
        return binding

    def test_original_and_scope_are_required_before_recording_the_binding(self):
        pin = self.put(self.document)
        self.assertEqual(self.bind(pin),{'paper_drawdown_policy_sha256':pin})
        for doc in (dict(self.document,account_scope_sha256='0'*64),
                    dict(self.document,account_policy_sha256='1'*64)):
            with self.assertRaisesRegex(ContractError,'live_rule_probe_risk_account_binding'):
                self.bind(self.put(doc))
        with self.assertRaisesRegex(ContractError,'live_rule_probe_risk_registration'):
            self.bind(pin,promotion=dict(drawdown_policy_sha256='f'*64))
        with self.assertRaisesRegex(ContractError,'live_rule_probe_risk_original_binding'):
            self.bind(None)
        self.scope['account_policy']['drawdown_fraction']='0.200000000000000001'
        with self.assertRaisesRegex(ContractError,'live_rule_probe_drawdown_limit'):
            self.bind(pin)

    def test_explicit_preregistered_dynamic_account_policy_keeps_its_pin_and_scope(self):
        doc = dict(policy=self.prior,account_scope=self.account,maximum_drawdown_source='existing_account_drawdown_fraction')
        pin = self.put(doc)
        self.assertEqual(self.bind(pin,promotion=dict(drawdown_policy_sha256=pin))['paper_drawdown_policy_sha256'],pin)
        for changed in (dict(doc,account_scope=['LIVE','binance','other']),
                        dict(doc,maximum_drawdown_source='MODEL_EQUITY'),dict(doc,policy=dict(drawdown_fraction='0.2'))):
            changed_pin=self.put(changed)
            with self.assertRaisesRegex(ContractError,'live_rule_probe_risk_account_binding'):
                self.bind(changed_pin,promotion=dict(drawdown_policy_sha256=changed_pin))

    def test_mini_and_root_agree_on_preregistered_policy_documents(self):
        from generated_return_risk import scoped_policy_limit

        explicit = dict(policy=self.prior, account_scope=self.account,
                        maximum_drawdown_source='existing_account_drawdown_fraction')
        top_level = dict(self.prior, account_scope=self.account,
                         maximum_drawdown_source=explicit['maximum_drawdown_source'])
        for doc in (explicit, top_level, self.document):
            with self.subTest(doc=list(doc)):
                pin = self.put(doc)
                promotion = dict(drawdown_policy_sha256=pin)
                limit = scoped_policy_limit(doc, {'result': {'promotion': promotion}},
                                            {'account_scope': self.account}, None, None, None)
                self.assertEqual(limit, .20)
                self.assertEqual(self.bind(pin, promotion=promotion)['paper_drawdown_policy_sha256'], pin)

        bad = [{k: v for k, v in explicit.items() if k != missing}
               for missing in ('maximum_drawdown_source', 'account_scope')]
        bad.extend([dict(explicit, account_scope=['LIVE', 'binance', 'other']),
                    dict(explicit, policy=dict(drawdown_fraction=.2)),
                    dict(explicit, policy=dict(self.prior, capital_source='PAPER')),
                    dict(self.document, source='paper'),
                    dict(self.document, account_scope_sha256='0' * 64),
                    dict(self.document, account_policy_sha256='0' * 64)])
        bad.extend(dict(explicit, policy=dict(self.prior, drawdown_fraction=x))
                   for x in (.2, 'NaN', 'Inf', '1.000000000000000001', '0', '0.' + '0' * 79))
        for doc in bad:
            with self.subTest(doc=doc):
                raw = json.dumps(doc, sort_keys=True, separators=(',', ':')).encode()
                pin = self.put(doc, raw=raw)
                promotion = dict(drawdown_policy_sha256=pin)
                with self.assertRaises(ValueError):
                    scoped_policy_limit(raw, {'result': {'promotion': promotion}},
                                        {'account_scope': self.account}, None, None, None)
                with self.assertRaises(ContractError):
                    self.bind(pin, promotion=promotion)

    def test_original_wire_contract_handles_duplicate_keys_and_changed_bytes(self):
        from generated_return_risk import scoped_policy_limit

        raw = canonical(self.document).replace(b'"source":', b'"source":"OTHER","source":', 1)
        pin = self.put(self.document, raw=raw)
        registered = {'result': {'promotion': {'drawdown_policy_sha256': pin}}}
        args = (registered, {'account_scope': self.account}, None, None, None)
        with self.assertRaisesRegex(ValueError, 'duplicate_key'):
            scoped_policy_limit(raw, *args)
        with self.assertRaisesRegex(ContractError, 'duplicate_key'):
            self.bind(pin, promotion=registered['result']['promotion'])
        with self.assertRaisesRegex(ValueError, 'original_drawdown_policy_changed'):
            scoped_policy_limit(canonical(self.document), *args)

    def test_mini_compares_preregistered_paper_drawdown_before_rounding(self):
        from generated_return_risk import scoped_policy_limit

        for threshold, accepted in [('0.199999999999999999', False), ('0.200000000000000001', True)]:
            policy = dict(self.prior, drawdown_fraction=threshold)
            doc = dict(self.document, account_policy=policy, account_policy_sha256=sha256(canonical(policy)))
            promotion = {'drawdown_policy_sha256': self.put(doc)}
            args = (canonical(doc), {'result': {'promotion': promotion}}, {'account_scope': self.account}, None, None, None)
            with self.subTest(threshold=threshold):
                if accepted:
                    scoped_policy_limit(*args, pending_drawdown=.2)
                else:
                    with self.assertRaisesRegex(ValueError, 'return_prepare_original_drawdown_limit'):
                        scoped_policy_limit(*args, pending_drawdown=.2)

    def test_prebinding_historical_evidence_keeps_its_read_contract(self):
        from generated_return_risk import scoped_policy_limit

        doc = {'drawdown_fraction': '.20'}
        pin = self.put(doc)
        registration = {'result': {'promotion': {'drawdown_policy_sha256': pin}}}
        self.assertEqual(scoped_policy_limit(doc, registration, {'account_scope': self.account}, None,
                                            None, None, require_reconciled=False), .2)
        with self.assertRaises(ValueError):
            scoped_policy_limit(doc, registration, {'account_scope': self.account}, None, None, None)

    def test_registered_v2_paper_requires_its_drawdown_claim_and_source_pin(self):
        trial = dict(family='GENERATED_PAST_RETURN_1H', parent_paper=dict(schema='generated_return_forward/v2'),
                     promotion=dict(kind='TEST_VALIDATION_NOT_ECONOMIC_QUALIFICATION'))
        probe = ({}, canonical(dict(result=trial)), {})
        record = dict(account_gate_scope=self.scope)
        with self.assertRaisesRegex(ContractError, 'live_rule_probe_paper_drawdown_claim'):
            self.consumer._bind_return_probe_drawdown(record, {'evidence.json': b'{}'}, probe)
        with self.assertRaisesRegex(ContractError, 'live_rule_probe_risk_original_binding'):
            self.consumer._bind_return_probe_drawdown(record,
                {'evidence.json': canonical(dict(comparison_checks=self.comparison))}, probe)
        self.assertEqual(probe[2], {})

    def test_other_algorithms_and_cost_probes_without_the_paper_claim_keep_their_contract(self):
        promotion = dict(kind='TEST_VALIDATION_NOT_ECONOMIC_QUALIFICATION')
        for trial in ({}, dict(promotion=promotion, family='GENERATED_PAST_RETURN_1H',
                               parent_paper=dict(schema='generated_return_forward/v1')),
                      dict(promotion=promotion, family='OTHER', parent_paper=dict(schema='generated_return_forward/v2'))):
            with self.subTest(trial=trial):
                probe = ({}, canonical(dict(result=trial)), {})
                self.consumer._bind_return_probe_drawdown(dict(account_gate_scope=self.scope),
                    {'evidence.json': b'{}'}, probe)
                self.assertEqual(probe[2], {})
        self.scope['account_policy']=self.prior
        probe = ({}, b'', {})
        self.consumer._bind_return_probe_drawdown(dict(account_gate_scope=self.scope),{},probe)
        self.assertEqual(probe[2],{})
