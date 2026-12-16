"""Native profile support set: which daily support files a native run must carry.  An unprofiled historical package
keeps exactly the support it was signed with; every other run needs the current test or live set, plus the
commission reader when the record reads the current commission.  Plain dictionaries only; no file, process, account,
venue or order is touched."""
import copy
import unittest

from executor import native_prepare_profile as P

LEGACY = {'executor/__init__.py', 'executor/daily_probe_ctl.py', 'executor/daily_native_intents.py',
          'executor/daily_native_bridge.py', 'qf_daily_readonly_support.py', 'executor/account_native_client.py',
          'executor/account_native_ordinary.py'}
ENVIRONMENT = {'executor/execution_environment.py'}
POLICY = {'executor/position_policy.py'}
LIVE = {'executor/live_credentials_v1.py', 'executor/live_orders_v1.py'}
COMMISSION = {'executor/current_commission.py'}
TEST_SET = LEGACY | ENVIRONMENT | POLICY
LIVE_SET = TEST_SET | LIVE
HISTORICAL = (LEGACY, LEGACY | ENVIRONMENT, LEGACY | ENVIRONMENT | LIVE)
DYNAMIC = ({'account_policy': {'schema_version': 2}},
           {'account_gate_scope': {'account_policy': {'schema_version': 2}}},
           {'schema_version': 2})


def record(support=(), **extra):
    value = {'daily_support_sha256': {name: 'a' * 64 for name in support}}
    value.update(extra)
    return value


class Constants(unittest.TestCase):
    def test_the_module_sets_are_the_named_files(self):
        self.assertEqual(P.LEGACY_SUPPORT, LEGACY)
        self.assertEqual(P.SUPPORT, TEST_SET)
        self.assertEqual(P.LIVE_SUPPORT, LIVE_SET)


class Historical(unittest.TestCase):
    def test_each_signed_historical_set_is_kept_as_signed(self):
        for support in HISTORICAL:
            for extra in ({}, {'mode': 'LIVE'}, {'mode': 'TEST'}, {'execution_commission_read': {'x': 1}},
                          {'account_policy': {'schema_version': 1}}, {'mode': 'LIVE', 'execution_commission_read': 0}):
                with self.subTest(support=sorted(support), extra=extra):
                    self.assertEqual(P.expected_support(record(support, **extra)), support)

    def test_a_dynamic_policy_never_uses_the_historical_set(self):
        for support in HISTORICAL:
            for policy in DYNAMIC:
                with self.subTest(support=sorted(support), policy=policy):
                    self.assertEqual(P.expected_support(record(support, **policy)), TEST_SET)
                    self.assertEqual(P.expected_support(record(support, mode='LIVE', **policy)), LIVE_SET)
                    self.assertEqual(P.expected_support(record(support, execution_commission_read=None, **policy)),
                                     TEST_SET)
                    self.assertEqual(P.expected_support(record(support, execution_commission_read={}, **policy)),
                                     TEST_SET | COMMISSION)

    def test_only_the_three_exact_historical_sets_are_kept(self):
        near = (LEGACY - {'executor/__init__.py'}, LEGACY | {'executor/other.py'},
                LEGACY | {'executor/live_credentials_v1.py'}, LEGACY | ENVIRONMENT | {'executor/live_orders_v1.py'},
                LEGACY | LIVE, LEGACY | ENVIRONMENT | LIVE | POLICY, LEGACY | ENVIRONMENT | COMMISSION,
                TEST_SET, LIVE_SET, set())
        for support in near:
            with self.subTest(support=sorted(support)):
                self.assertEqual(P.expected_support(record(support)), TEST_SET)
                self.assertEqual(P.expected_support(record(support, mode='LIVE')), LIVE_SET)

    def test_a_non_dict_policy_is_not_dynamic(self):
        for policy in ({'account_policy': {'schema_version': '2'}}, {'account_policy': {'schema_version': 3}},
                       {'account_policy': [2]}, {'account_gate_scope': {'account_policy': {'schema_version': 1}}}):
            with self.subTest(policy=policy):
                self.assertEqual(P.expected_support(record(LEGACY, **policy)), LEGACY)


class Current(unittest.TestCase):
    def test_a_run_without_support_needs_the_test_set(self):
        self.assertEqual(P.expected_support({}), TEST_SET)
        self.assertEqual(P.expected_support({'mode': 'TEST'}), TEST_SET)

    def test_only_the_live_mode_needs_the_live_set(self):
        for mode, expected in (('LIVE', LIVE_SET), ('TEST', TEST_SET), ('live', TEST_SET), (None, TEST_SET),
                               ('LIVE ', TEST_SET)):
            with self.subTest(mode=mode):
                self.assertEqual(P.expected_support(record(TEST_SET, mode=mode)), expected)

    def test_any_present_commission_read_adds_the_reader(self):
        for value in ({'source': 'x'}, {}, 0, False, '', []):
            for mode, base in (('TEST', TEST_SET), ('LIVE', LIVE_SET)):
                with self.subTest(value=value, mode=mode):
                    self.assertEqual(P.expected_support(record(TEST_SET, mode=mode, execution_commission_read=value)),
                                     base | COMMISSION)

    def test_an_absent_or_null_commission_read_adds_nothing(self):
        for extra in ({}, {'execution_commission_read': None}):
            with self.subTest(extra=extra):
                self.assertEqual(P.expected_support(record(TEST_SET, **extra)), TEST_SET)
                self.assertEqual(P.expected_support(record(TEST_SET, mode='LIVE', **extra)), LIVE_SET)

    def test_the_answer_does_not_follow_the_carried_files(self):
        for support in (TEST_SET | {'executor/extra.py'}, {'executor/only.py'}, LIVE_SET | COMMISSION):
            with self.subTest(support=sorted(support)):
                self.assertEqual(P.expected_support(record(support)), TEST_SET)


class Effects(unittest.TestCase):
    def test_the_record_and_the_module_sets_are_not_changed(self):
        sets = (set(P.LEGACY_SUPPORT), set(P.SUPPORT), set(P.LIVE_SUPPORT))
        for value in (record(LEGACY), record(TEST_SET, mode='LIVE', execution_commission_read={}),
                      record(LEGACY, account_policy={'schema_version': 2})):
            with self.subTest(value=value):
                before = copy.deepcopy(value)
                P.expected_support(value)
                self.assertEqual(value, before)
        self.assertEqual((set(P.LEGACY_SUPPORT), set(P.SUPPORT), set(P.LIVE_SUPPORT)), sets)

    def test_the_historical_answer_is_a_fresh_set(self):
        value = record(LEGACY)
        answer = P.expected_support(value)
        answer.add('executor/later.py')
        self.assertEqual(set(value['daily_support_sha256']), LEGACY)
        self.assertEqual(P.expected_support(value), LEGACY)


if __name__ == '__main__':
    unittest.main()
