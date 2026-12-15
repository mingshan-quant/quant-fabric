"""Native account Root isolated history: deriving the two unassigned legacy rows' owner from the old run's original
protected profile.  The source module is a stand-in with fixed run and scope names; the history, profile and rows are
built here.  No account, venue, order, credential or real stopped file is touched."""
from types import SimpleNamespace
from unittest import mock
import copy
import hashlib
import json
import unittest

from executor import account_native_root as A
from executor.account_gate_v1 import encoded
from producer.contract_v1 import ContractError

OLD = 'old-run'
GATE = {'environment': 'TEST', 'exchange': 'binance', 'account_id': 'acct-1'}
SCOPE = encoded(['TEST', 'binance', 'acct-1'])
LEGACY = ['u1', 'u2', 's1', 's2', 's3']
SUPPORT = 'e' * 64


def source():
    return SimpleNamespace(OLD_RUN=OLD, SCOPE=SCOPE, sha=lambda raw: hashlib.sha256(raw).hexdigest(),
                           parse=json.loads, _json_sql=json.loads)


class OldOwnership(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(A, '_isolated_source', source)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cfg = dict(GATE, source_commit='c' * 40, signal_ttl_seconds=60, legacy_run_ids=list(LEGACY))
        self.profile = dict({k: self.cfg[k] for k in ('environment', 'exchange', 'account_id', 'source_commit',
                                                      'signal_ttl_seconds', 'legacy_run_ids')},
                            daily_diagnostic=False, support_sha256=SUPPORT)
        records = {OLD: {'run_id': OLD, 'account_gate_scope': self.cfg, 'daily_support_sha256': SUPPORT}}
        for rid in ('u1', 'u2'):
            records[rid] = {'run_id': rid}
        for rid in ('s1', 's2', 's3'):
            records[rid] = {'run_id': rid, 'account_gate_scope': dict(GATE)}
        self.history = {rid: {'run': {'record': record, 'status': 'STOPPED', 'prepared_at': 'P-' + rid}}
                        for rid, record in records.items()}

    def raw(self):
        return json.dumps(self.profile).encode()

    def baseline(self):
        old = self.history[OLD]['run']['record']
        old['native_profile_sha256'] = hashlib.sha256(self.raw()).hexdigest()
        return {'runs': self.history}

    def rows(self, history=None):
        self.baseline()
        history = self.history if history is None else history
        return [{'run_id': rid, 'record': json.dumps(item['run']['record']), 'status': item['run']['status'],
                 'prepared_at': item['run']['prepared_at']} for rid, item in history.items()]

    def derive(self, rows=None):
        baseline = self.baseline()
        return A._isolated_old_ownership(baseline, self.raw(), self.rows() if rows is None else rows)

    def refused(self, reason, rows=None):
        with self.assertRaisesRegex(ContractError, '^' + reason + '$'):
            self.derive(rows)

    def test_the_two_unassigned_rows_belong_to_the_old_scope(self):
        self.assertEqual(self.derive(), {'u1': SCOPE, 'u2': SCOPE})

    def test_extra_rows_and_legacy_order_do_not_matter(self):
        self.profile['legacy_run_ids'] = list(reversed(LEGACY))
        self.cfg['legacy_run_ids'] = list(reversed(LEGACY))
        rows = self.rows() + [{'run_id': 'later', 'record': '{}', 'status': 'RUNNING', 'prepared_at': 'X'}]
        self.assertEqual(self.derive(rows), {'u1': SCOPE, 'u2': SCOPE})

    def test_history_must_hold_exactly_six_runs(self):
        extra = copy.deepcopy(self.history['s3'])
        self.history['s4'] = extra
        self.refused('isolated_original_profile_pin')
        del self.history['s4']
        del self.history['s3']
        self.refused('isolated_original_profile_pin')

    def test_the_profile_must_be_the_pinned_original(self):
        baseline = self.baseline()
        with self.assertRaisesRegex(ContractError, '^isolated_original_profile_pin$'):
            A._isolated_old_ownership(baseline, self.raw() + b' ', self.rows())

    def test_profile_must_repeat_the_old_scope_configuration(self):
        changes = {'environment': 'LIVE', 'exchange': 'other', 'account_id': 'acct-2', 'source_commit': 'd' * 40,
                   'signal_ttl_seconds': 61}
        for key, value in changes.items():
            with self.subTest(key=key):
                self.setUp()
                self.profile[key] = value
                self.refused('isolated_original_unique_legacy_ownership')

    def test_profile_must_not_be_a_daily_diagnostic_and_must_name_the_old_support(self):
        for value in (True, 0, None, 'false'):
            with self.subTest(daily=value):
                self.setUp()
                self.profile['daily_diagnostic'] = value
                self.refused('isolated_original_unique_legacy_ownership')
        self.setUp()
        self.profile['support_sha256'] = 'f' * 64
        self.refused('isolated_original_unique_legacy_ownership')

    def test_old_run_must_hold_the_fixed_scope(self):
        self.cfg['account_id'] = 'acct-9'
        self.profile['account_id'] = 'acct-9'
        self.refused('isolated_original_unique_legacy_ownership')

    def test_profile_legacy_runs_must_be_every_other_history_run(self):
        for ids in (LEGACY[:-1], LEGACY + ['zz'], LEGACY[:-1] + [OLD]):
            with self.subTest(ids=ids):
                self.setUp()
                self.profile['legacy_run_ids'] = list(ids)
                self.cfg['legacy_run_ids'] = list(ids)
                self.refused('isolated_original_unique_legacy_ownership')

    def test_profile_legacy_list_must_equal_the_old_configuration(self):
        self.profile['legacy_run_ids'] = list(reversed(LEGACY))
        self.refused('isolated_original_unique_legacy_ownership')

    def test_every_history_run_needs_its_row(self):
        rows = [row for row in self.rows() if row['run_id'] != 'u2']
        self.refused('isolated_history_row_missing', rows)

    def test_rows_must_repeat_the_original_record_status_and_preparation(self):
        for field, value in (('record', json.dumps({'run_id': 'u1', 'x': 1})), ('status', 'RUNNING'),
                             ('prepared_at', 'P-other')):
            with self.subTest(field=field):
                rows = self.rows()
                next(row for row in rows if row['run_id'] == 'u1')[field] = value
                self.refused('isolated_H6_record_changed', rows)

    def test_a_scoped_history_run_must_hold_the_old_scope(self):
        self.history['s2']['run']['record']['account_gate_scope'] = dict(GATE, account_id='acct-2')
        self.refused('isolated_conflicting_history_scope')

    def test_legacy_claims_must_name_history_runs(self):
        self.history['s1']['run']['record']['account_gate_scope'] = dict(GATE, legacy_run_ids=['u1', 'u2'])
        self.assertEqual(self.derive(), {'u1': SCOPE, 'u2': SCOPE})
        self.history['s1']['run']['record']['account_gate_scope'] = dict(GATE, legacy_run_ids=['u1', 'elsewhere'])
        self.refused('isolated_conflicting_legacy_claim')

    def test_exactly_two_rows_may_be_unassigned(self):
        del self.history['s3']['run']['record']['account_gate_scope']
        self.refused('isolated_exact_two_legacy_rows')
        self.setUp()
        self.history['u2']['run']['record']['account_gate_scope'] = dict(GATE)
        self.refused('isolated_exact_two_legacy_rows')

    def test_a_missing_old_run_raises(self):
        baseline, raw, rows = self.baseline(), self.raw(), self.rows()
        del baseline['runs'][OLD]
        with self.assertRaises(KeyError) as caught:
            A._isolated_old_ownership(baseline, raw, rows)
        self.assertEqual(caught.exception.args, (OLD,))


if __name__ == '__main__':
    unittest.main()
