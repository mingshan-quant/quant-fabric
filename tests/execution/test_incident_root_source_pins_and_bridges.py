"""Incident Root source helpers on synthetic in-memory facts: the stat identity tuple, logical table pins, the pin row
schema, the inactive E1A8 bridge back to the original root, the stopped 098 retained row and its no-execution check,
the preserved small-receipt certificate and the fifteen backup sources.  Fixed pins are replaced by pins computed in
the test from fixture bytes; nothing here reads a Root file, a key, a service, a process or the network."""
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import copy
import hashlib
import json
import os
import unittest

from executor import keyless_test_incident_root_source_v1 as P

PKG = P.STOPPED098_PACKAGE
RUN = P.STOPPED098_RUN


def body(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode() + b'\n'


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def pin(raw):
    return {'bytes': len(raw), 'sha256': digest(raw)}


class StatTuple(unittest.TestCase):
    FIELDS = ('st_dev', 'st_ino', 'st_mode', 'st_uid', 'st_gid', 'st_nlink', 'st_size', 'st_mtime_ns', 'st_ctime_ns')

    def test_identity_fields_in_fixed_order_without_access_time(self):
        values = {name: index + 10 for index, name in enumerate(self.FIELDS)}
        s = SimpleNamespace(st_atime_ns=1, **values)
        self.assertEqual(P._stat(s), tuple(range(10, 19)))
        self.assertEqual(P._stat(s), P._stat(SimpleNamespace(st_atime_ns=2, **values)))

    def test_each_field_changes_the_identity(self):
        values = {name: 1 for name in self.FIELDS}
        base = P._stat(SimpleNamespace(**values))
        for name in self.FIELDS:
            with self.subTest(name):
                self.assertNotEqual(P._stat(SimpleNamespace(**dict(values, **{name: 2}))), base)

    def test_real_stat_result(self):
        s = os.stat(__file__)
        self.assertEqual(P._stat(s), tuple(getattr(s, name) for name in self.FIELDS))


class LogicalPins(unittest.TestCase):
    def test_schema_and_each_table_are_pinned_as_canonical_lines(self):
        value = {'schema': [{'type': 'table', 'name': 'b', 'tbl_name': 'b', 'sql': 'CREATE TABLE b(x)'}],
                 'tables': {'b': [{'x': 1, 'a': 'é'}], 'a': []}}
        self.assertEqual(P.logical_pins(value), {
            'schema_sha256': digest(body(value['schema'])),
            'tables_sha256': {'b': digest(b'[{"a":"\\u00e9","x":1}]\n'), 'a': digest(b'[]\n')}})

    def test_rows_are_pinned_in_the_order_given(self):
        rows = [{'x': 2}, {'x': 1}]
        self.assertEqual(P.logical_pins({'schema': [], 'tables': {'t': rows}})['tables_sha256'],
                         {'t': digest(b'[{"x":2},{"x":1}]\n')})

    def test_no_tables_gives_an_empty_map(self):
        self.assertEqual(P.logical_pins({'schema': [], 'tables': {}}),
                         {'schema_sha256': digest(b'[]\n'), 'tables_sha256': {}})


class PinRow(unittest.TestCase):
    GOOD = {'bytes': 1, 'sha256': 'a' * 64}

    def test_valid_row_is_returned_unchanged(self):
        row = dict(self.GOOD)
        self.assertIs(P._pin_row(row), row)
        self.assertIs(P._pin_row({'bytes': 10 ** 9, 'sha256': '0123456789abcdef' * 4}).__class__, dict)

    def test_subclassed_row_or_digest_is_refused(self):
        class Row(dict):
            pass

        class Text(str):
            pass
        for row in (Row(GOOD), dict(GOOD, sha256=Text('a' * 64))):
            with self.subTest(row=type(row)):
                with self.assertRaisesRegex(P.SourceError, r'^source_pin_schema$'):
                    P._pin_row(row)

    def test_schema_is_exact(self):
        bad = [None, [], 'x', {'bytes': 1}, {'sha256': 'a' * 64}, dict(GOOD, extra=1),
               dict(GOOD, bytes=0), dict(GOOD, bytes=-1), dict(GOOD, bytes=True), dict(GOOD, bytes=1.0),
               dict(GOOD, bytes='1'), dict(GOOD, sha256='A' * 64), dict(GOOD, sha256='a' * 63),
               dict(GOOD, sha256='a' * 65), dict(GOOD, sha256='a' * 64 + '\n'), dict(GOOD, sha256=b'a' * 64),
               dict(GOOD, sha256='g' + 'a' * 63)]
        for row in bad:
            with self.subTest(row=row):
                with self.assertRaisesRegex(P.SourceError, r'^source_pin_schema$'):
                    P._pin_row(row)


GOOD = PinRow.GOOD


def inactive_fixture():
    row = {'digest': P.INACTIVE_PACKAGE, 'run_id': P.INACTIVE_RUN, 'status': 'PREPARED', 'record': 'r'}
    other = {'digest': 'b' * 64, 'run_id': 'dry-other', 'status': 'STOPPED', 'record': 'o'}
    logical = {'schema': [{'name': 'runs'}], 'tables': {'runs': [other, row], 'order_events': [{'body': '{}'}]}}
    out = {'schema': logical['schema'], 'tables': {'runs': [other], 'order_events': [{'body': '{}'}]}}
    raw = body(logical)
    ref = {'root_after': pin(raw), 'row': copy.deepcopy(row), 'original386_root_sha256': digest(body(out))}
    oldroot = {'schema': copy.deepcopy(logical['schema']), 'POST_logical_sha256': digest(body(out))}
    return logical, ref, oldroot, out


class InactiveBridge(unittest.TestCase):
    def test_retained_inactive_row_is_removed_to_reach_the_original_root(self):
        logical, ref, oldroot, out = inactive_fixture()
        before = copy.deepcopy(logical)
        self.assertEqual(P._inactive_bridge(logical, ref, oldroot), out)
        self.assertEqual(logical, before)

    def refused(self, reason, logical, ref, oldroot):
        with self.assertRaisesRegex(P.SourceError, '^source_inactive_' + reason + '$'):
            P._inactive_bridge(logical, ref, oldroot)

    def test_forward_preimage_must_match_schema_digest_and_length(self):
        logical, ref, oldroot, _ = inactive_fixture()
        self.refused('forward_preimage', logical, ref, dict(oldroot, schema=[{'name': 'other'}]))
        self.refused('forward_preimage', logical, dict(ref, root_after=dict(ref['root_after'], sha256='0' * 64)),
                     oldroot)
        self.refused('forward_preimage', logical,
                     dict(ref, root_after=dict(ref['root_after'], bytes=ref['root_after']['bytes'] + 1)), oldroot)

    def rebuilt(self, runs):
        logical, ref, oldroot, _ = inactive_fixture()
        logical['tables']['runs'] = runs
        return logical, dict(ref, root_after=pin(body(logical))), oldroot

    def test_exactly_one_row_named_by_run_or_package_must_equal_the_reference(self):
        _, ref, _, _ = inactive_fixture()
        row = ref['row']
        cases = {
            'missing': [],
            'run only twice': [row, dict(row, digest='c' * 64)],
            'package under another run': [row, dict(row, run_id='dry-x')],
            'changed status': [dict(row, status='STOPPED')],
            'extra field': [dict(row, extra=1)],
        }
        for name, runs in cases.items():
            with self.subTest(name):
                self.refused('row_changed', *self.rebuilt(runs))

    def test_row_found_by_run_alone_or_package_alone_counts(self):
        logical, ref, oldroot = self.rebuilt([{'digest': 'c' * 64, 'run_id': P.INACTIVE_RUN}])
        self.refused('row_changed', logical, ref, oldroot)
        logical, ref, oldroot = self.rebuilt([{'digest': P.INACTIVE_PACKAGE, 'run_id': 'dry-x'}])
        self.refused('row_changed', logical, ref, oldroot)

    def test_result_must_equal_both_original_pins(self):
        logical, ref, oldroot, _ = inactive_fixture()
        self.refused('original386_bridge', logical, ref, dict(oldroot, POST_logical_sha256='0' * 64))
        self.refused('original386_bridge', logical, dict(ref, original386_root_sha256='0' * 64), oldroot)


def stopped_record(**changes):
    record = {'package_sha256': PKG, 'run_id': RUN, 'mode': 'DRYRUN'}
    record.update(changes)
    return record


def stopped_row(raw, **changes):
    row = {'digest': PKG, 'run_id': RUN, 'status': 'UNVERIFIED', 'prepared_at': P.STOPPED098_PREPARED,
           'record': {'sqlite_blob_hex': raw.hex()}}
    row.update(changes)
    return row


class StoppedRecord(unittest.TestCase):
    def check(self, row, raw):
        with mock.patch.object(P, 'STOPPED098_RECORD_PIN', pin(raw)):
            return P._stopped098_record(row)

    def refused(self, reason, row, raw):
        with self.assertRaisesRegex(P.SourceError, '^source_stopped098_' + reason + '$'):
            self.check(row, raw)

    def test_exact_unverified_row_returns_its_record(self):
        raw = P.canonical(stopped_record())
        self.assertEqual(self.check(stopped_row(raw), raw), stopped_record())

    def test_row_schema_is_exact(self):
        raw = P.canonical(stopped_record())
        row = stopped_row(raw)
        for bad in (None, [row], {k: v for k, v in row.items() if k != 'record'}, dict(row, extra=1)):
            with self.subTest(bad=bad):
                self.refused('exact_row_schema', bad, raw)

    def test_identity_status_and_prepared_time_are_fixed(self):
        raw = P.canonical(stopped_record())
        for change in ({'digest': 'c' * 64}, {'run_id': 'dry-x'}, {'status': 'STOPPED'},
                       {'prepared_at': '2026-10-26T13:41:34.201969Z'}):
            with self.subTest(change=change):
                self.refused('original_UNVERIFIED', stopped_row(raw, **change), raw)

    def test_record_must_be_the_original_blob(self):
        raw = P.canonical(stopped_record())
        for record in (raw.decode(), raw, {'sqlite_blob_hex': raw.hex(), 'extra': 1}, {'hex': raw.hex()}):
            with self.subTest(record=record):
                self.refused('original_BLOB', stopped_row(raw, record=record), raw)

    def test_blob_bytes_must_match_the_pin(self):
        raw = P.canonical(stopped_record())
        with mock.patch.object(P, 'STOPPED098_RECORD_PIN', dict(pin(raw), bytes=len(raw) + 1)):
            with self.assertRaisesRegex(P.SourceError, '^source_stopped098_record_pin$'):
                P._stopped098_record(stopped_row(raw))
        with mock.patch.object(P, 'STOPPED098_RECORD_PIN', dict(pin(raw), sha256='0' * 64)):
            with self.assertRaisesRegex(P.SourceError, '^source_stopped098_record_pin$'):
                P._stopped098_record(stopped_row(raw))

    def test_record_must_be_canonical_and_name_the_stopped_run(self):
        spaced = json.dumps(stopped_record(), sort_keys=True).encode()
        self.refused('record_binding', stopped_row(spaced), spaced)
        for record in (stopped_record(package_sha256='c' * 64), stopped_record(run_id='dry-x')):
            raw = P.canonical(record)
            with self.subTest(record=record):
                self.refused('record_binding', stopped_row(raw), raw)


class StoppedNoEvents(unittest.TestCase):
    def logical(self, events=(), intents=()):
        return {'tables': {'order_events': list(events), 'account_gate_intents': list(intents), 'runs': []}}

    def test_other_runs_events_are_allowed(self):
        other = {'run_id': 'dry-other', 'body': json.dumps({'run_id': 'dry-other', 'package_sha256': 'c' * 64})}
        blob = {'run_id': None, 'body': {'sqlite_blob_hex': b'{"run_id":"dry-x"}'.hex()}}
        self.assertIsNone(P._stopped098_no_events(self.logical([other, blob], [other])))
        self.assertIsNone(P._stopped098_no_events(self.logical()))

    def test_both_root_tables_are_required(self):
        for table in ('order_events', 'account_gate_intents'):
            logical = self.logical()
            del logical['tables'][table]
            with self.subTest(table=table):
                with self.assertRaisesRegex(P.SourceError, '^source_stopped098_complete_Root_tables$'):
                    P._stopped098_no_events(logical)

    def test_body_must_be_an_object(self):
        for value in ('[]', '"x"', b'1', {'sqlite_blob_hex': b'[]'.hex()}):
            with self.subTest(value=value):
                with self.assertRaisesRegex(P.SourceError, '^source_stopped098_Root_body$'):
                    P._stopped098_no_events(self.logical(intents=[{'body': value}]))

    def test_any_event_of_the_stopped_run_or_package_is_refused(self):
        rows = [{'run_id': RUN, 'body': '{}'},
                {'run_id': None, 'body': json.dumps({'run_id': RUN})},
                {'body': json.dumps({'package_sha256': PKG})},
                {'body': {'sqlite_blob_hex': json.dumps({'package_sha256': PKG}).encode().hex()}}]
        for row in rows:
            for table in ('events', 'intents'):
                with self.subTest(row=row, table=table):
                    logical = self.logical(**{table: [{'run_id': 'x', 'body': '{}'}, row]})
                    with self.assertRaisesRegex(P.SourceError, '^source_stopped098_any_execution_forbidden$'):
                        P._stopped098_no_events(logical)


SMALL = {'RESULT.json': {'disposition': 'STOP_UNRECONCILED'}, 'STOP_INTENT.json': {'unit': 'u'},
         'SUBMITTED.json': {'returncode': 0}}


def certificate():
    value = {name: pin(body(doc)) for name, doc in SMALL.items()}
    value['PRE.json'] = dict(GOOD, bytes=5)
    value['POST.json'] = dict(GOOD, bytes=6)
    return value


def backups(logical_shift=0, files=None, count=15):
    files = files or [str(i) + '.sqlite3' for i in range(count)]
    return {str(i): {'file': name, 'pin': {'bytes': 100 + i, 'sha256': 'b' * 64},
                     'logical': {'bytes': 200 + i + logical_shift, 'sha256': 'c' * 64}}
            for i, name in enumerate(files)}


class PreservedCertificate(unittest.TestCase):
    def ref(self, **changes):
        value = {'closure_receipts': copy.deepcopy(SMALL), 'certificate': certificate(),
                 'backups': {'sqlite': backups(), 'sqlite_post': backups()}}
        value.update(changes)
        return value

    def check(self, ref):
        with mock.patch.object(P, 'STOPPED098_CERTIFICATE', certificate()):
            return P._stopped098_preserved_certificate(ref)

    def refused(self, reason, ref):
        with self.assertRaisesRegex(P.SourceError, '^source_' + reason + '$'):
            self.check(ref)

    def test_complete_preserved_certificate_is_accepted(self):
        self.assertIsNone(self.check(self.ref()))
        post = backups()
        for value in post.values():
            value['pin'] = {'bytes': 1, 'sha256': 'd' * 64}
        self.assertIsNone(self.check(self.ref(backups={'sqlite': backups(), 'sqlite_post': post})))

    def test_exactly_the_three_small_receipts(self):
        for receipts in ({k: v for k, v in SMALL.items() if k != 'SUBMITTED.json'},
                         dict(SMALL, **{'PRE.json': {}})):
            with self.subTest(receipts=list(receipts)):
                self.refused('stopped098_complete_small_receipts', self.ref(closure_receipts=receipts))

    def test_each_small_receipt_must_match_its_pin(self):
        for name in SMALL:
            receipts = copy.deepcopy(SMALL)
            receipts[name]['changed'] = True
            with self.subTest(name):
                self.refused('stopped098_original_small_receipt_pin', self.ref(closure_receipts=receipts))

    def test_same_length_change_is_caught_by_the_digest(self):
        receipts = copy.deepcopy(SMALL)
        receipts['RESULT.json']['disposition'] = 'STOP_UNRECONCILEX'
        self.assertEqual(len(body(receipts['RESULT.json'])), len(body(SMALL['RESULT.json'])))
        self.refused('stopped098_original_small_receipt_pin', self.ref(closure_receipts=receipts))

    def test_receipt_length_is_also_checked(self):
        receipts = copy.deepcopy(SMALL)
        cert = certificate()
        cert['RESULT.json'] = dict(cert['RESULT.json'], bytes=cert['RESULT.json']['bytes'] + 1)
        with mock.patch.object(P, 'STOPPED098_CERTIFICATE', cert):
            with self.assertRaisesRegex(P.SourceError, '^source_stopped098_original_small_receipt_pin$'):
                P._stopped098_preserved_certificate(self.ref(closure_receipts=receipts, certificate=cert))

    def test_certificate_and_backup_phases_are_the_original_ones(self):
        changed = certificate()
        changed['PRE.json'] = dict(GOOD, bytes=7)
        self.refused('stopped098_original_provenance', self.ref(certificate=changed))
        self.refused('stopped098_original_provenance', self.ref(backups={'sqlite': backups()}))
        self.refused('stopped098_original_provenance',
                     self.ref(backups={'sqlite': backups(), 'sqlite_post': backups(), 'extra': {}}))

    def test_each_phase_has_the_fifteen_numbered_files(self):
        names = [str(i) + '.sqlite3' for i in range(15)]
        for phase in ('sqlite', 'sqlite_post'):
            for files in (names[:14], names[:14] + ['15.sqlite3'], names[:14] + ['0.sqlite3'], names + ['15.sqlite3'],
                          names + ['0.sqlite3']):
                value = {'sqlite': backups(), 'sqlite_post': backups()}
                value[phase] = backups(files=files)
                with self.subTest(phase=phase, files=files[-1], count=len(files)):
                    self.refused('stopped098_complete15_backup_provenance', self.ref(backups=value))

    def test_every_backup_pin_and_logical_pin_has_the_pin_schema(self):
        for phase in ('sqlite', 'sqlite_post'):
            for field in ('pin', 'logical'):
                value = {'sqlite': backups(), 'sqlite_post': backups()}
                value[phase]['14'][field] = {'bytes': 0, 'sha256': 'c' * 64}
                with self.subTest(phase=phase, field=field):
                    self.refused('pin_schema', self.ref(backups=value))

    def test_logical_content_must_be_preserved_between_phases(self):
        self.refused('stopped098_15_preserved_logical_provenance',
                     self.ref(backups={'sqlite': backups(), 'sqlite_post': backups(logical_shift=1)}))
        post = backups()
        post['15'] = post.pop('14')
        self.refused('stopped098_15_preserved_logical_provenance',
                     self.ref(backups={'sqlite': backups(), 'sqlite_post': post}))


class BackupExpected(unittest.TestCase):
    BUSINESS = {'root': 'R', 'trades': 'T', 'journal': 'J'}

    def baseline(self, packages):
        return {'runs': {str(i): {'run': {'record': {'package_sha256': package}}}
                         for i, package in enumerate(packages)}}

    def test_three_business_databases_and_two_state_files_per_baseline_run(self):
        packages = ['p%d' % i for i in range(6)]
        with mock.patch.object(P, 'BASE', Path('/b')):
            got = P._stopped098_backup_expected(self.BUSINESS, self.baseline(packages))
        expected = {'/b/consumer.sqlite3': 'R', '/b/' + PKG + '/state/trades.dryrun.sqlite': 'T',
                    '/b/' + PKG + '/state/entry_attempts.sqlite3': 'J'}
        for package in packages:
            expected['/b/' + package + '/state/trades.dryrun.sqlite'] = None
            expected['/b/' + package + '/state/entry_attempts.sqlite3'] = None
        self.assertEqual(got, expected)

    def test_a_baseline_run_of_the_stopped_package_overrides_its_business_entries(self):
        packages = [PKG] + ['p%d' % i for i in range(6)]
        with mock.patch.object(P, 'BASE', Path('/b')):
            got = P._stopped098_backup_expected(self.BUSINESS, self.baseline(packages))
        self.assertEqual(len(got), 15)
        self.assertEqual(got['/b/consumer.sqlite3'], 'R')
        self.assertIsNone(got['/b/' + PKG + '/state/trades.dryrun.sqlite'])
        self.assertIsNone(got['/b/' + PKG + '/state/entry_attempts.sqlite3'])

    def test_anything_but_exactly_fifteen_sources_is_refused(self):
        cases = {'five runs': ['p%d' % i for i in range(5)], 'seven runs': ['p%d' % i for i in range(7)],
                 'repeated package': ['p0', 'p0', 'p1', 'p2', 'p3', 'p4'],
                 'stopped package again': [PKG, 'p1', 'p2', 'p3', 'p4', 'p5']}
        for name, packages in cases.items():
            with self.subTest(name):
                with mock.patch.object(P, 'BASE', Path('/b')):
                    with self.assertRaisesRegex(P.SourceError, '^source_stopped098_exact15_backup_sources$'):
                        P._stopped098_backup_expected(self.BUSINESS, self.baseline(packages))


if __name__ == '__main__':
    unittest.main()
