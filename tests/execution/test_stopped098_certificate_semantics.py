"""Keyless test incident Root source: what the stopped 098 certificate's originals must say before its stopped run row
is accepted.  The documents are built in memory and the row, event and empty-table checks are stand-ins; no process,
unit, account, venue, order, credential or real control file is touched."""
import copy
from unittest import mock
import unittest

from executor import keyless_test_incident_root_source_v1 as P

RUN = P.STOPPED098_RUN
PACKAGE = P.STOPPED098_PACKAGE
UNIT = 'qf-native-' + RUN + '.service'


class Semantics(unittest.TestCase):
    def setUp(self):
        self.log = []
        for name in ('_stopped098_record', '_stopped098_no_events', '_stopped098_empty'):
            patcher = mock.patch.object(P, name, self.recorder(name))
            patcher.start()
            self.addCleanup(patcher.stop)
        self.docs = self.documents()

    def recorder(self, name):
        def record(*args):
            self.log.append((name,) + args)
        return record

    def documents(self):
        members = {'3062013': 167102000, '3062020': 167102025}
        runtime = {'pid': 3062013, 'birth': 167102000, 'members': dict(members), 'bootstrap': 3062020,
                   'bootstrap_inner_pid': 2, 'uid_processes': dict(members), 'parent_quiet': True,
                   'account_request_exists': False,
                   'gate': {'run_id': RUN, 'package_sha256': PACKAGE, 'new_entries_allowed': False},
                   'heartbeat': {'run_id': RUN, 'new_entries_allowed': False}}
        row = {'digest': PACKAGE, 'run_id': RUN, 'status': 'STOPPED'}
        business = {'root': {'tables': {'runs': [{'digest': 'e' * 64, 'run_id': 'dry-other', 'status': 'RUNNING'},
                                                 row]}, 'events': []},
                    'trades': {'rows': []}, 'journal': {'rows': []}}
        pre = {'business': business, 'protected': {'control': 'p'}, 'healthy': {'health': 'h'}, 'runtime': runtime}
        post = {'business': copy.deepcopy(business), 'protected': {'control': 'p'}, 'healthy': {'health': 'h'},
                'runtime': {'after': True}}
        result = {'disposition': 'STOP_UNRECONCILED', 'target_status': 'UNVERIFIED', 'entire_original_child_quiet': True,
                  'old_history_and_financial_ledger_unchanged': True, 'restore_authorized': False,
                  'admission_authorized': False, 'LIVE': False}
        intent = {'unit': UNIT, 'argv': ['/usr/bin/systemctl', 'stop', '--no-block', UNIT], 'members': dict(members),
                  'pre_sha256': P.sha(P.canonical(pre)), 'disposition': 'ONE_EXACT_CHILD_STOP_UNRECONCILED',
                  'restore_authorized': False}
        return {'PRE.json': pre, 'POST.json': post, 'RESULT.json': result, 'STOP_INTENT.json': intent,
                'SUBMITTED.json': {'returncode': 0}}

    def call(self, docs=None):
        return P._stopped098_certificate_semantics(self.docs if docs is None else docs)

    def refused(self, code, docs=None):
        with self.assertRaises(P.SourceError) as caught:
            self.call(docs)
        self.assertEqual(str(caught.exception), code)

    def changed(self, code, path, value, rehash=True):
        docs = copy.deepcopy(self.docs)
        target = docs
        for key in path[:-1]:
            target = target[key]
        if value is DELETE:
            del target[path[-1]]
        else:
            target[path[-1]] = value
        if rehash and path[0] == 'PRE.json':
            docs['STOP_INTENT.json']['pre_sha256'] = P.sha(P.canonical(docs['PRE.json']))
        self.refused(code, docs)
        self.assertEqual(self.log, [])

    def test_complete_certificate_returns_the_one_post_row_after_checking_it(self):
        post = self.docs['POST.json']['business']
        row = self.call()
        self.assertIs(row, post['root']['tables']['runs'][1])
        self.assertEqual(self.log, [('_stopped098_record', row), ('_stopped098_no_events', post['root']),
                                    ('_stopped098_empty', post['trades'], post['journal'])])
        self.assertIs(self.log[1][1], post['root'])
        self.assertIs(self.log[2][1], post['trades'])
        self.assertIs(self.log[2][2], post['journal'])

    def test_result_must_be_exactly_the_unreconciled_stop(self):
        result = self.docs['RESULT.json']
        for key in result:
            for value in (DELETE, None, 'other'):
                with self.subTest(key=key, value=value):
                    self.changed('source_stopped098_complete_result', ('RESULT.json', key), value)
        self.changed('source_stopped098_complete_result', ('RESULT.json', 'extra'), True)

    def test_pre_and_post_must_preserve_business_protected_and_health_state(self):
        for key in ('business', 'protected', 'healthy'):
            with self.subTest(key=key):
                docs = copy.deepcopy(self.docs)
                docs['POST.json'][key] = {'changed': key}
                self.refused('source_stopped098_pre_post_complete_preservation', docs)
        self.assertEqual(self.log, [])

    def test_runtime_is_not_part_of_the_preservation(self):
        docs = copy.deepcopy(self.docs)
        docs['POST.json']['runtime'] = {'anything': 'else'}
        self.call(docs)

    def test_stop_intent_must_name_exactly_one_no_block_stop_of_this_unit(self):
        other = 'qf-native-dry-' + '0' * 32 + '.service'
        cases = ((('STOP_INTENT.json', 'unit'), other),
                 (('STOP_INTENT.json', 'argv'), ['/usr/bin/systemctl', 'stop', UNIT]),
                 (('STOP_INTENT.json', 'argv'), ['/usr/bin/systemctl', 'stop', '--no-block', other]),
                 (('STOP_INTENT.json', 'argv'), ['/usr/bin/systemctl', 'kill', '--no-block', UNIT]),
                 (('STOP_INTENT.json', 'members'), {'3062013': 167102000}),
                 (('STOP_INTENT.json', 'pre_sha256'), '0' * 64),
                 (('STOP_INTENT.json', 'disposition'), 'STOP'),
                 (('STOP_INTENT.json', 'restore_authorized'), 0),
                 (('STOP_INTENT.json', 'restore_authorized'), None),
                 (('SUBMITTED.json', 'returncode'), 1), (('SUBMITTED.json', 'returncode'), None))
        for path, value in cases:
            with self.subTest(path=path, value=value):
                self.changed('source_stopped098_exact_one_stop_intent', path, value)

    def test_stop_intent_is_bound_to_the_exact_pre_document(self):
        docs = copy.deepcopy(self.docs)
        docs['PRE.json']['protected'] = {'control': 'q'}
        docs['POST.json']['protected'] = {'control': 'q'}
        self.refused('source_stopped098_exact_one_stop_intent', docs)
        docs['STOP_INTENT.json']['pre_sha256'] = P.sha(P.canonical(docs['PRE.json']))
        self.call(docs)

    def test_original_kernel_identity_is_the_exact_child_and_bootstrap(self):
        r = ('PRE.json', 'runtime')
        cases = ((r + ('pid',), 3062014), (r + ('birth',), 167102001), (r + ('members', '3062013'), 167102001),
                 (r + ('members', '3062020'), 167102026), (r + ('bootstrap',), 3062021),
                 (r + ('bootstrap_inner_pid',), 1), (r + ('uid_processes',), {'3062013': 167102000}),
                 (r + ('parent_quiet',), 1), (r + ('parent_quiet',), False),
                 (r + ('account_request_exists',), 0), (r + ('account_request_exists',), True))
        for path, value in cases:
            with self.subTest(path=path, value=value):
                docs = copy.deepcopy(self.docs)
                target = docs
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value
                if path[-2] == 'members':
                    docs['STOP_INTENT.json']['members'] = copy.deepcopy(target)
                    docs['PRE.json']['runtime']['uid_processes'] = copy.deepcopy(target)
                docs['STOP_INTENT.json']['pre_sha256'] = P.sha(P.canonical(docs['PRE.json']))
                self.refused('source_stopped098_original_kernel_identity', docs)

    def test_member_count_is_bounded(self):
        for members, ok in ((17, False), (16, True)):
            with self.subTest(members=members):
                docs = copy.deepcopy(self.docs)
                group = {'3062013': 167102000, '3062020': 167102025}
                group.update({str(4000000 + i): i for i in range(members - 2)})
                docs['PRE.json']['runtime']['members'] = copy.deepcopy(group)
                docs['PRE.json']['runtime']['uid_processes'] = copy.deepcopy(group)
                docs['STOP_INTENT.json']['members'] = copy.deepcopy(group)
                docs['STOP_INTENT.json']['pre_sha256'] = P.sha(P.canonical(docs['PRE.json']))
                if ok:
                    self.call(docs)
                else:
                    self.refused('source_stopped098_original_kernel_identity', docs)

    def test_gate_and_heartbeat_receipts_must_be_closed_for_this_run(self):
        r = ('PRE.json', 'runtime')
        cases = ((r + ('gate', 'run_id'), 'dry-other'), (r + ('heartbeat', 'run_id'), 'dry-other'),
                 (r + ('gate', 'package_sha256'), '0' * 64), (r + ('gate', 'new_entries_allowed'), 0),
                 (r + ('gate', 'new_entries_allowed'), True), (r + ('heartbeat', 'new_entries_allowed'), None),
                 (r + ('heartbeat', 'new_entries_allowed'), True), (r + ('heartbeat', 'new_entries_allowed'), 0),
                 (r + ('heartbeat', 'new_entries_allowed'), 0.0), (r + ('gate', 'new_entries_allowed'), 0.0))
        for path, value in cases:
            with self.subTest(path=path, value=value):
                self.changed('source_stopped098_closed_receipts', path, value)

    def test_post_must_hold_exactly_one_row_of_this_package_or_run(self):
        extra = {'digest': PACKAGE, 'run_id': 'dry-other', 'status': 'STOPPED'}
        by_run = {'digest': '0' * 64, 'run_id': RUN, 'status': 'STOPPED'}
        cases = ([], [{'digest': 'e' * 64, 'run_id': 'dry-other'}],
                 [{'digest': PACKAGE, 'run_id': RUN}, extra], [{'digest': PACKAGE, 'run_id': RUN}, by_run])
        for rows in cases:
            with self.subTest(rows=rows):
                docs = copy.deepcopy(self.docs)
                for doc in ('PRE.json', 'POST.json'):
                    docs[doc]['business']['root']['tables']['runs'] = copy.deepcopy(rows)
                docs['STOP_INTENT.json']['pre_sha256'] = P.sha(P.canonical(docs['PRE.json']))
                self.refused('source_stopped098_exact_post_row', docs)
        self.assertEqual(self.log, [])

    def test_a_row_named_only_by_run_or_only_by_package_is_the_one_row(self):
        for row in ({'digest': '0' * 64, 'run_id': RUN}, {'digest': PACKAGE, 'run_id': 'dry-other'}):
            with self.subTest(row=row):
                docs = copy.deepcopy(self.docs)
                for doc in ('PRE.json', 'POST.json'):
                    docs[doc]['business']['root']['tables']['runs'] = [dict(row)]
                docs['STOP_INTENT.json']['pre_sha256'] = P.sha(P.canonical(docs['PRE.json']))
                self.log.clear()
                self.assertEqual(self.call(docs), row)
                self.assertEqual(self.log[0], ('_stopped098_record', row))

    def test_checks_run_in_order_and_stop_at_the_first_failure(self):
        docs = copy.deepcopy(self.docs)
        docs['RESULT.json']['LIVE'] = True
        docs['POST.json']['healthy'] = {'changed': True}
        self.refused('source_stopped098_complete_result', docs)
        docs = copy.deepcopy(self.docs)
        docs['POST.json']['healthy'] = {'changed': True}
        docs['SUBMITTED.json']['returncode'] = 1
        self.refused('source_stopped098_pre_post_complete_preservation', docs)
        docs = copy.deepcopy(self.docs)
        docs['SUBMITTED.json']['returncode'] = 1
        docs['PRE.json']['runtime']['parent_quiet'] = False
        docs['STOP_INTENT.json']['pre_sha256'] = P.sha(P.canonical(docs['PRE.json']))
        self.refused('source_stopped098_exact_one_stop_intent', docs)

    def test_row_event_and_empty_checks_can_refuse(self):
        def refuse(*args):
            raise P.SourceError('stand_in_refusal')
        for name in ('_stopped098_record', '_stopped098_no_events', '_stopped098_empty'):
            with self.subTest(name=name), mock.patch.object(P, name, refuse):
                with self.assertRaises(P.SourceError) as caught:
                    self.call()
                self.assertEqual(str(caught.exception), 'stand_in_refusal')


class _Delete:
    def __repr__(self):
        return 'DELETE'


DELETE = _Delete()


if __name__ == '__main__':
    unittest.main()
