"""Account root engine upgrade stop certificate: which recomputed final risk, flat snapshot, database pins and account
scope a stopped F70 run must carry before its successor may start.  The original record check, the risk recompute,
the scope basis check and the collected-unit evidence are stand-ins; no account, venue, order, process, credential or
real control file is touched."""
from datetime import datetime, timedelta, timezone
import copy
import json
from unittest import mock
import unittest

from executor import account_native_root as R
from executor import keyless_test_incident_root_source_v1 as P

STOPPED = datetime(2026, 11, 2, 3, 4, 5, tzinfo=timezone.utc)
OBSERVED = STOPPED + timedelta(seconds=30)


def z(t):
    return t.isoformat().replace('+00:00', 'Z')


def pin(n, nbytes=10):
    return {'bytes': nbytes, 'sha256': format(n, 'x') * 64}


class Stop(unittest.TestCase):
    def setUp(self):
        self.log = []
        self.old = {'old': 'record'}
        self.evidence = {'gc': 'evidence'}
        self.consumer = object()
        self.computed = {'observed_at': z(OBSERVED), 'equity': '1000', 'risk': 'basis'}
        for name, value in (('_engine_upgrade_old', self.old_check), ('risk_control', self.risk),
                            ('_engine_upgrade_basis', self.basis), ('_engine_upgrade_gc_evidence', self.gc)):
            patcher = mock.patch.object(R, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.cert = self.certificate()

    def old_check(self, record):
        self.log.append(('old', record))
        return self.old

    def risk(self, snapshot, quotes, old, prior, *, now):
        self.log.append(('risk', snapshot, quotes, old, prior, now))
        return copy.deepcopy(self.computed)

    def basis(self, current, stopped):
        self.log.append(('basis', current, stopped))

    def gc(self, consumer):
        self.log.append(('gc', consumer))
        return copy.deepcopy(self.evidence)

    def certificate(self):
        trades = [{'id': 1, 'is_open': 0}, {'id': 2, 'is_open': False}]
        orders = [{'id': 1, 'ft_is_open': 0, 'status': 'closed'}, {'id': 2, 'ft_is_open': False, 'status': 'canceled'}]
        snapshot = {'source': 'native_freqtrade_sqlite_readonly', 'trades': trades, 'orders': orders,
                    'snapshot_sha256': P.sha(P.canonical({'trades': trades, 'orders': orders}))}
        databases = {
            'trades.dryrun.sqlite': {'logical': pin(1), 'files': {
                'trades.dryrun.sqlite': pin(2), 'trades.dryrun.sqlite-wal': pin(3, 0)}},
            'entry_attempts.sqlite3': {'logical': pin(4), 'files': {
                'entry_attempts.sqlite3': pin(5), 'entry_attempts.sqlite3-wal': pin(8, 0),
                'entry_attempts.sqlite3-shm': pin(6),
                'entry_attempts.sqlite3-journal': pin(7)}}}
        final = dict(self.computed, new_entries_allowed=False, reason='ENGINE_UPGRADE_STOPPED')
        record = {'package_sha256': R._F70_PACKAGE, 'run_id': R._F70_RUN}
        policy = R.digest({**R.POLICY, 'signal_ttl_seconds': 120})
        observation = {'source_sha256': R.digest({'record_sha256': R._F70_RECORD_SHA, 'databases': databases,
                                                  'final_risk': final,
                                                  'snapshot_sha256': snapshot['snapshot_sha256']}),
                       'equity': '1000', 'position_margin': '0', 'unknown_orders': 0, 'pair_notionals': {},
                       'observed_at': self.computed['observed_at']}
        return {
            'schema_version': 1, 'kind': R._F70_KIND, 'reason': 'ENGINE_UPGRADE', 'run_id': R._F70_RUN,
            'package_sha256': R._F70_PACKAGE, 'record_sha256': R._F70_RECORD_SHA,
            'reference2': dict(R._F70_REF2_PIN), 'stopped_at': z(STOPPED), 'pid_births': dict(R._F70_BIRTHS),
            'quiet': True, 'clean_exit': True, 'no_auto_revive': True, 'databases': databases, 'snapshot': snapshot,
            'prior_risk': {'run_id': R._F70_RUN, 'package_sha256': R._F70_PACKAGE, 'reconciliation': 'PASS',
                           'valid_until': z(STOPPED - timedelta(seconds=1))},
            'final_risk': final, 'quotes': {'BTC/USDT:USDT': '50000'}, 'initial_equity': '1000',
            'account_scope_before': {'scope': R._F70_SCOPE, 'policy_hash': policy,
                                     'body': json.dumps({'observation': {'equity': '990'}, 'risk_day': 'before'})},
            'account_scope_final': {'scope': R._F70_SCOPE, 'policy_hash': policy,
                                    'body': json.dumps({'observation': observation, 'risk_day': 'after'})},
            'row': {'digest': R._F70_PACKAGE, 'run_id': R._F70_RUN, 'status': 'STOPPED',
                    'prepared_at': '2026-10-27T00:00:00Z',
                    'record': {'sqlite_blob_hex': json.dumps(record).encode().hex()}},
            'financial_reconciliation': 'UNVERIFIED_HISTORY_RETAINED', 'restore_authorized': False, 'LIVE': False}

    def gc_certificate(self):
        cert = copy.deepcopy(self.cert)
        del cert['clean_exit']
        cert.update(schema_version=2, stop_boundary_verified=True, clean_basis=R._F70_GC_BASIS,
                    exec_status='UNKNOWN_UNIT_GC', gc_evidence=copy.deepcopy(self.evidence))
        return cert

    def call(self, cert=None):
        return R._engine_upgrade_stop(self.consumer, self.cert if cert is None else cert)

    def refused(self, code, cert=None, error=R.ContractError):
        with self.assertRaises(error) as caught:
            self.call(cert)
        self.assertEqual(str(caught.exception), code)

    def changed(self, code, path, value, cert=None):
        cert = copy.deepcopy(self.cert if cert is None else cert)
        target = cert
        for key in path[:-1]:
            target = target[key]
        if value is DELETE:
            del target[path[-1]]
        else:
            target[path[-1]] = value
        self.refused(code, cert)

    def test_clean_exit_certificate_returns_checked_original_and_recomputes_risk_from_its_own_inputs(self):
        self.assertIs(self.call(), self.old)
        cert = self.cert
        self.assertEqual(self.log[0], ('old', {'package_sha256': R._F70_PACKAGE, 'run_id': R._F70_RUN}))
        kind, snapshot, quotes, old, prior, now = self.log[1]
        self.assertEqual(kind, 'risk')
        self.assertIs(snapshot, cert['snapshot'])
        self.assertIs(quotes, cert['quotes'])
        self.assertIs(old, self.old)
        self.assertIs(prior, cert['prior_risk'])
        self.assertEqual(now, OBSERVED)
        self.assertEqual(self.log[2], ('basis', json.loads(cert['account_scope_final']['body']),
                                       json.loads(cert['account_scope_before']['body'])))
        self.assertEqual(len(self.log), 3)

    def test_gc_certificate_compares_its_evidence_with_freshly_collected_evidence(self):
        self.assertIs(self.call(self.gc_certificate()), self.old)
        self.assertIn(('gc', self.consumer), self.log)
        gc = self.gc_certificate()
        gc['gc_evidence'] = {'gc': 'other'}
        self.refused('engine_upgrade_gc_stop_contract', gc)

    def test_certificate_must_be_a_dict_with_integer_schema(self):
        for value in (None, [], 'x'):
            with self.subTest(value=value):
                with self.assertRaises(R.ContractError) as caught:
                    R._engine_upgrade_stop(self.consumer, value)
                self.assertEqual(str(caught.exception), 'engine_upgrade_stop_contract')
        for version in (True, '1', 1.0, None):
            with self.subTest(version=version):
                self.changed('engine_upgrade_stop_contract', ('schema_version',), version)

    def test_schema_one_needs_exact_fields_and_a_clean_exit(self):
        cert = copy.deepcopy(self.cert)
        cert['extra'] = 1
        self.refused('engine_upgrade_stop_contract', cert)
        for value in (False, 1, DELETE):
            with self.subTest(value=value):
                self.changed('engine_upgrade_stop_contract', ('clean_exit',), value)
        gc = self.gc_certificate()
        gc['schema_version'] = 1
        self.refused('engine_upgrade_stop_contract', gc)

    def test_other_schemas_need_version_two_gc_fields_and_basis(self):
        gc = self.gc_certificate()
        cases = ((('schema_version',), 3), (('stop_boundary_verified',), 1), (('stop_boundary_verified',), False),
                 (('clean_basis',), 'F70_GC_SAFE_STOP_V2'), (('exec_status',), 'EXITED'))
        for path, value in cases:
            with self.subTest(path=path, value=value):
                self.changed('engine_upgrade_gc_stop_contract', path, value, gc)
        for extra in ('clean_exit', 'other'):
            with self.subTest(extra=extra):
                self.changed('engine_upgrade_gc_stop_contract', (extra,), True, gc)
        self.changed('engine_upgrade_gc_stop_contract', ('gc_evidence',), DELETE, gc)

    def test_identity_fields_must_name_the_exact_f70_stop(self):
        cases = (('kind', 'OTHER'), ('reason', 'OPERATOR'), ('run_id', 'dry-' + '0' * 32),
                 ('package_sha256', '0' * 64), ('record_sha256', '0' * 64),
                 ('reference2', dict(R._F70_REF2_PIN, bytes=1)), ('pid_births', {'1': 2}),
                 ('quiet', 1), ('quiet', False), ('no_auto_revive', 1),
                 ('financial_reconciliation', 'PASS'), ('restore_authorized', True), ('LIVE', True),
                 ('restore_authorized', 0), ('LIVE', None))
        for key, value in cases:
            with self.subTest(key=key, value=value):
                self.changed('engine_upgrade_stop_contract', (key,), value)

    def test_gc_certificate_also_needs_the_exact_identity(self):
        self.changed('engine_upgrade_stop_contract', ('reason',), 'OPERATOR', self.gc_certificate())

    def test_stopped_row_must_be_the_exact_original_stopped_row(self):
        cases = ((('row', 'digest'), '0' * 64), (('row', 'run_id'), 'dry-other'), (('row', 'status'), 'RUNNING'),
                 (('row', 'extra'), 1), (('row', 'prepared_at'), DELETE))
        for path, value in cases:
            with self.subTest(path=path):
                self.changed('engine_upgrade_stopped_row', path, value)
        plain = {'package_sha256': R._F70_PACKAGE, 'run_id': R._F70_RUN}
        for record in (plain, json.dumps(plain), dict(plain, sqlite_blob_hex='00'), ['sqlite_blob_hex']):
            with self.subTest(record=record):
                self.changed('engine_upgrade_stopped_row', ('row', 'record'), record)

    def test_final_snapshot_must_be_flat_native_and_self_hashed(self):
        snapshot = self.cert['snapshot']
        cases = ((('snapshot', 'source'), 'freqtrade_api'),
                 (('snapshot', 'trades', 0, 'is_open'), 1), (('snapshot', 'trades', 1, 'is_open'), True),
                 (('snapshot', 'orders', 0, 'ft_is_open'), 1), (('snapshot', 'orders', 1, 'status'), 'open'),
                 (('snapshot', 'snapshot_sha256'), P.sha(P.canonical({'trades': snapshot['trades']}))))
        for path, value in cases:
            with self.subTest(path=path, value=value):
                cert = copy.deepcopy(self.cert)
                target = cert
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value
                if path[1] in ('trades', 'orders'):
                    part = {k: cert['snapshot'][k] for k in ('trades', 'orders')}
                    cert['snapshot']['snapshot_sha256'] = P.sha(P.canonical(part))
                self.refused('engine_upgrade_final_not_flat', cert)

    def test_snapshot_hash_covers_only_trades_and_orders(self):
        cert = copy.deepcopy(self.cert)
        cert['snapshot']['note'] = 'ignored'
        self.assertIs(self.call(cert), self.old)

    def test_prior_gate_must_be_this_run_reconciled_and_expired_by_the_stop(self):
        cases = (('run_id', 'dry-other'), ('package_sha256', '0' * 64), ('reconciliation', 'FAIL'),
                 ('valid_until', z(STOPPED + timedelta(microseconds=1))))
        for key, value in cases:
            with self.subTest(key=key):
                self.changed('engine_upgrade_prior_gate_not_expired', ('prior_risk', key), value)
        cert = copy.deepcopy(self.cert)
        cert['prior_risk']['valid_until'] = z(STOPPED)
        self.assertIs(self.call(cert), self.old)

    def test_final_risk_must_equal_recompute_closed_and_after_the_stop(self):
        cases = ((('final_risk', 'new_entries_allowed'), True), (('final_risk', 'reason'), 'STOPPED'),
                 (('final_risk', 'risk'), 'copied'), (('final_risk', 'extra'), 1), (('initial_equity',), '999'))
        for path, value in cases:
            with self.subTest(path=path):
                self.changed('engine_upgrade_final_risk_not_recomputed', path, value)
        self.computed['observed_at'] = z(STOPPED - timedelta(microseconds=1))
        cert = self.certificate()
        self.refused('engine_upgrade_final_risk_not_recomputed', cert)
        self.computed['observed_at'] = z(STOPPED)
        self.assertIs(self.call(self.certificate()), self.old)

    def test_final_equity_must_be_positive(self):
        for equity in ('0', '-1'):
            with self.subTest(equity=equity):
                self.computed['equity'] = equity
                cert = self.certificate()
                cert['initial_equity'] = equity
                self.refused('engine_upgrade_final_risk_not_recomputed', cert)

    def test_both_final_databases_are_required(self):
        self.changed('engine_upgrade_two_final_databases', ('databases', 'entry_attempts.sqlite3'), DELETE)
        self.changed('engine_upgrade_two_final_databases', ('databases', 'other.sqlite'),
                     {'logical': pin(1), 'files': {'other.sqlite': pin(2)}})

    def test_database_pins_name_main_file_and_only_sqlite_sidecars(self):
        name = 'trades.dryrun.sqlite'
        cases = ((('databases', name, 'extra'), 1), (('databases', name, 'files', name), DELETE),
                 (('databases', name, 'files', name + '-backup'), pin(8)), (('databases', name, 'logical'), DELETE))
        for path, value in cases:
            with self.subTest(path=path):
                self.changed('engine_upgrade_database_pins', path, value)

    def test_database_logical_and_file_pins_are_checked(self):
        name = 'entry_attempts.sqlite3'
        cert = copy.deepcopy(self.cert)
        cert['databases'][name]['logical'] = {'bytes': 0, 'sha256': '1' * 64}
        self.refused('source_pin_schema', cert, P.SourceError)
        self.changed('isolated_file_pin', ('databases', name, 'files', name), pin(5, 0))
        self.changed('isolated_file_pin', ('databases', name, 'files', name + '-shm'), {'bytes': 1, 'sha256': 'x'})
        self.assertIs(self.call(), self.old)

    def test_account_scope_and_policy_must_not_change(self):
        policy = R.digest({**R.POLICY, 'signal_ttl_seconds': 60})
        cases = ((('account_scope_before', 'scope'), '["TEST","binance","other"]'),
                 (('account_scope_final', 'scope'), '["TEST","binance","other"]'),
                 (('account_scope_before', 'policy_hash'), policy), (('account_scope_final', 'policy_hash'), policy),
                 (('account_scope_final', 'extra'), 1), (('account_scope_before', 'body'), DELETE))
        for path, value in cases:
            with self.subTest(path=path):
                self.changed('engine_upgrade_account_policy_changed', path, value)
        cert = copy.deepcopy(self.cert)
        for side in ('account_scope_before', 'account_scope_final'):
            cert[side]['scope'] = '["TEST","binance","other"]'
        self.refused('engine_upgrade_account_policy_changed', cert)
        # Both sides agreeing is not enough: each must carry the 120 second policy.
        cert = copy.deepcopy(self.cert)
        for side in ('account_scope_before', 'account_scope_final'):
            cert[side]['policy_hash'] = policy
        self.refused('engine_upgrade_account_policy_changed', cert)

    def test_final_account_observation_must_be_the_recomputed_flat_final(self):
        body = json.loads(self.cert['account_scope_final']['body'])
        cases = (('source_sha256', '0' * 64), ('equity', '999'), ('position_margin', '0.0'),
                 ('unknown_orders', 1), ('unknown_orders', None), ('pair_notionals', {'BTC/USDT:USDT': '0'}), ('pair_notionals', {'BTC/USDT:USDT': 0}),
                 ('observed_at', z(OBSERVED + timedelta(seconds=1))))
        for key, value in cases:
            with self.subTest(key=key, value=value):
                cert = copy.deepcopy(self.cert)
                changed = copy.deepcopy(body)
                changed['observation'][key] = value
                cert['account_scope_final']['body'] = json.dumps(changed)
                self.refused('engine_upgrade_final_account_observation', cert)

    def test_observation_source_binds_database_pins(self):
        cert = copy.deepcopy(self.cert)
        cert['databases']['trades.dryrun.sqlite']['logical'] = pin(9)
        self.refused('engine_upgrade_final_account_observation', cert)


class _Delete:
    def __repr__(self):
        return 'DELETE'


DELETE = _Delete()


if __name__ == '__main__':
    unittest.main()
