"""Bounded JSONL reads that skip known bad rows and keep unknown ones visible.

`read_jsonl_tail` and `iter_jsonl_stream` read append-only ledgers; rows whose
stripped bytes appear in the sidecar quarantine index are skipped (or replaced
by their recovered object on request), unknown bad rows come back as errors,
and a historical line holding two objects is read but flagged.
`upsert_quarantine_entries` adds newly found bad rows to that sidecar without
touching the ledger.  Every test works in a private temporary folder.
"""
import hashlib
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

try:
    from qf.data import jsonl_safe_reader as R
except ImportError:
    for _parent in Path(__file__).resolve().parents:
        if (_parent / 'runtime/hub/jsonl_safe_reader.py').is_file():
            sys.path.insert(0, str(_parent / 'runtime/hub'))
            break
    import jsonl_safe_reader as R


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class Folder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.ledger = self.dir / 'fills.jsonl'

    def write(self, *lines, path=None):
        (path or self.ledger).write_bytes(b''.join(line + b'\n' for line in lines))

    def index(self, *items, document=None):
        R.quarantine_index_path(self.ledger).write_text(
            json.dumps(document if document is not None else {'quarantined_lines': list(items)}))


class IndexPath(unittest.TestCase):
    def test_sidecar_name(self):
        cases = (('/a/b/fills.jsonl', '/a/b/fills_quarantine_index.json'),
                 ('/a/b/fills.json', '/a/b/fills_quarantine_index.json'),
                 ('/a/b/fills', '/a/b/fills_quarantine_index.json'),
                 ('/a/b/x.y.jsonl', '/a/b/x.y_quarantine_index.json'),
                 ('/a/b/x.y.log', '/a/b/x.y_quarantine_index.json'),
                 ('rel/.jsonl', 'rel/_quarantine_index.json'))
        for path, expected in cases:
            with self.subTest(path=path):
                self.assertEqual(R.quarantine_index_path(path), Path(expected))
        self.assertIsInstance(R.quarantine_index_path('/a/f.jsonl'), Path)


class LoadIndex(Folder):
    def test_missing_or_unreadable_index_is_empty(self):
        self.assertEqual(R.load_quarantine_index(self.ledger), {})
        R.quarantine_index_path(self.ledger).write_text('{')
        self.assertEqual(R.load_quarantine_index(self.ledger), {})
        R.quarantine_index_path(self.ledger).write_bytes(b'\xff\xfe')
        self.assertEqual(R.load_quarantine_index(self.ledger), {})

    def test_entries_by_digest(self):
        a = {'line_sha256': ' aa ', 'n': 1}
        b = {'line_sha256_from_self_audit': 'bb'}
        c = {'line_sha256': '', 'line_sha256_from_self_audit': 'cc'}
        self.index(a, b, c, {'line_sha256': '  '}, {}, 'junk', None, {'line_sha256': None})
        self.assertEqual(R.load_quarantine_index(str(self.ledger)), {'aa': a, 'bb': b, 'cc': c})

    def test_first_field_wins_and_later_entries_replace(self):
        self.index({'line_sha256': 'aa', 'line_sha256_from_self_audit': 'bb', 'n': 1},
                   {'line_sha256': 'aa', 'n': 2})
        self.assertEqual(R.load_quarantine_index(self.ledger), {'aa': {'line_sha256': 'aa', 'n': 2}})

    def test_a_document_without_entries(self):
        self.index(document={})
        self.assertEqual(R.load_quarantine_index(self.ledger), {})

    def test_a_readable_sidecar_of_the_wrong_shape_is_not_caught(self):
        # Current behaviour: only reading and parsing are guarded, so a null entry list or a
        # top-level list escapes as an exception to every reader of the ledger.
        self.write(b'{"n": 1}')
        for document, error in (({'quarantined_lines': None}, TypeError), ([], AttributeError)):
            with self.subTest(document=document):
                self.index(document=document)
                with self.assertRaises(error):
                    R.load_quarantine_index(self.ledger)
                with self.assertRaises(error):
                    R.read_jsonl_tail(self.ledger)


class Decode(unittest.TestCase):
    def test_one_or_more_adjacent_values(self):
        cases = ((b'{"a": 1}', [{'a': 1}]), (b'{"a":1}{"b":2}', [{'a': 1}, {'b': 2}]),
                 (b'{"a":1}  \t {"b":2}  ', [{'a': 1}, {'b': 2}]), (b'{"a":1}\\n{"b":2}', [{'a': 1}, {'b': 2}]),
                 (b'{"a":1}\\n\\n{"b":2}\\n', [{'a': 1}, {'b': 2}]), (b'[1] 2 "x"', [[1], 2, 'x']),
                 (b'', []), (b'   ', []), (b'\\n', []), ('{"t":"\xe9"}'.encode(), [{'t': '\xe9'}]))
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(R._decode_json_objects(raw), expected)

    def test_bad_bytes_are_replaced_and_bad_json_raises(self):
        self.assertEqual(R._decode_json_objects(b'"\xff"'), ['�'])
        for raw in (b'{"a":1', b'{"a":1}x', b'nope', b'{"a":1}\\'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                R._decode_json_objects(raw)


class Tail(Folder):
    def read(self, **options):
        return R.read_jsonl_tail(self.ledger, **options)

    def test_records_in_order(self):
        self.write(b'{"n": 1}', b'', b'  ', b'{"n": 2}', b'[3]', b'4')
        self.assertEqual(self.read(), {'records': [{'n': 1}, {'n': 2}], 'errors': [], 'quarantined': [],
                                       'structural_warnings': []})

    def test_a_missing_file_is_one_error(self):
        result = R.read_jsonl_tail(self.dir / 'none.jsonl')
        self.assertEqual((result['records'], result['quarantined'], result['structural_warnings']), ([], [], []))
        [error] = result['errors']
        self.assertEqual(set(error), {'path', 'file_error'})
        self.assertEqual(error['path'], str(self.dir / 'none.jsonl'))
        self.assertIn('none.jsonl', error['file_error'])

    def test_a_long_file_error_is_cut(self):
        with mock.patch.object(Path, 'stat', side_effect=OSError('e' * 900)):
            result = self.read()
        self.assertEqual(result['errors'], [{'path': str(self.ledger), 'file_error': 'e' * 500}])

    def test_an_unknown_bad_line_is_an_error(self):
        self.write(b'{"n": 1}', b'  {broken  ', b'{"n": 3}')
        result = self.read()
        self.assertEqual(result['records'], [{'n': 1}, {'n': 3}])
        [error] = result['errors']
        self.assertEqual({k: v for k, v in error.items() if k != 'error'},
                         {'path': str(self.ledger), 'tail_line': 2, 'line_sha256': sha(b'{broken')})
        self.assertTrue(error['error'].startswith('Expecting property name'))

    def test_a_long_parse_error_is_cut(self):
        self.write(b'{"n": 1}')
        with mock.patch.object(R, '_decode_json_objects', side_effect=RuntimeError('x' * 400)):
            result = self.read()
        self.assertEqual(result['errors'][0]['error'], 'x' * 300)

    def test_adjacent_objects_are_read_and_flagged(self):
        self.write(b'{"n": 0}', b' {"n":1}{"n":2}[3] ')
        result = self.read()
        self.assertEqual(result['records'], [{'n': 0}, {'n': 1}, {'n': 2}])
        self.assertEqual(result['structural_warnings'], [{
            'path': str(self.ledger), 'tail_line': 2, 'line_sha256': sha(b'{"n":1}{"n":2}[3]'),
            'warning': 'adjacent_json_objects_without_newline', 'object_count': 3}])

    def test_a_known_bad_line_is_skipped_or_recovered(self):
        bad = b'{"n": 2'
        self.write(b'{"n": 1}', b'  ' + bad, b'{"n": 3}')
        self.index({'line_sha256': sha(bad), 'line_number': 77, 'recovered_object_classification': 'cut',
                    'recovered_valid_object': {'n': 2}})
        quarantined = [{'path': str(self.ledger), 'tail_line': 2, 'line_number': 77, 'line_sha256': sha(bad),
                        'classification': 'cut'}]
        result = self.read()
        self.assertEqual((result['records'], result['errors'], result['quarantined']),
                         ([{'n': 1}, {'n': 3}], [], quarantined))
        result = self.read(include_recovered=True)
        self.assertEqual((result['records'], result['quarantined']), ([{'n': 1}, {'n': 2}, {'n': 3}], quarantined))

    def test_a_good_line_in_the_index_is_still_skipped(self):
        self.write(b'{"n": 1}', b'{"n": 2}')
        self.index({'line_sha256': sha(b'{"n": 2}'), 'recovered_valid_object': [2]})
        result = self.read(include_recovered=True)
        self.assertEqual((result['records'], result['quarantined'][0]['line_number'],
                          result['quarantined'][0]['classification']), ([{'n': 1}], None, None))

    def test_limit_keeps_the_newest_lines(self):
        self.write(*[json.dumps({'n': n}).encode() for n in range(6)])
        self.assertEqual([r['n'] for r in self.read(limit=2)['records']], [4, 5])
        self.assertEqual([r['n'] for r in self.read(limit='3')['records']], [3, 4, 5])
        for limit in (None, 0):
            with self.subTest(limit=limit):
                self.assertEqual(len(self.read(limit=limit)['records']), 6)
        self.assertEqual([r['n'] for r in self.read(limit=-2)['records']], list(range(6)))
        self.write(b'{"n": 0}', b'{bad', b'{"n": 2}')
        self.assertEqual(self.read(limit=2)['errors'][0]['tail_line'], 1)

    def test_the_default_limit_is_5000_lines(self):
        self.write(*[b'{}'] * 5001)
        self.assertEqual(len(self.read()['records']), 5000)

    def test_max_bytes_starts_after_a_whole_line(self):
        lines = [json.dumps({'n': n}).encode() for n in range(5)]
        self.write(*lines)
        size = len(lines[0]) + 1
        self.assertEqual([r['n'] for r in self.read(max_bytes=size * 2)['records']], [4])
        self.assertEqual([r['n'] for r in self.read(max_bytes=size * 2 + 1)['records']], [3, 4])
        self.assertEqual([r['n'] for r in self.read(max_bytes=size * 5)['records']], [0, 1, 2, 3, 4])
        self.assertEqual([r['n'] for r in self.read(max_bytes=size * 5 - 1)['records']], [1, 2, 3, 4])
        self.assertEqual([r['n'] for r in self.read(max_bytes=10**9)['records']], [0, 1, 2, 3, 4])

    def test_a_tiny_byte_budget_still_reads_one_byte(self):
        self.ledger.write_bytes(b'x')
        for budget in (0, -5):
            with self.subTest(budget=budget):
                self.assertEqual(len(self.read(max_bytes=budget)['errors']), 1)
        self.ledger.write_bytes(b'{"n": 1}\n7')
        for budget in (0, -5, 1, '1'):
            with self.subTest(budget=budget):
                self.assertEqual(self.read(max_bytes=budget)['records'], [])
        self.ledger.write_bytes(b'{"n": 1}\n{}')
        self.assertEqual(self.read(max_bytes=0)['records'], [])
        self.assertEqual(self.read(max_bytes=2)['records'], [])
        self.assertEqual(self.read(max_bytes=3)['records'], [{}])
        self.assertEqual(self.read(max_bytes=10)['records'], [{}])
        self.assertEqual(self.read(max_bytes=11)['records'], [{'n': 1}, {}])

    def test_the_default_budget_is_16_mib(self):
        filler = b'{"pad": "' + b'x' * 1000 + b'"}'
        fits = (16 * 1024 * 1024) // (len(filler) + 1)
        self.write(b'{"first": 1}', *[filler] * (fits + 3))
        result = self.read(limit=None)
        self.assertEqual(len(result['records']), fits)
        self.assertFalse(any('first' in record for record in result['records']))
        self.write(b'{"first": 1}', *[filler] * (fits - 3))
        result = self.read(limit=None)
        self.assertEqual((len(result['records']), result['records'][0]), (fits - 2, {'first': 1}))


class IterTail(Folder):
    def test_yields_the_records_with_its_own_defaults(self):
        self.write(b'{"n": 1}', b'bad', b'{"n": 2}')
        self.assertEqual(list(R.iter_jsonl_tail(self.ledger)), [{'n': 1}, {'n': 2}])
        with mock.patch.object(R, 'read_jsonl_tail', return_value={'records': [1]}) as read:
            self.assertEqual(list(R.iter_jsonl_tail('p')), [1])
            list(R.iter_jsonl_tail('q', limit=3, max_bytes=9, include_recovered=True))
        self.assertEqual(read.call_args_list, [
            mock.call('p', limit=None, max_bytes=32 * 1024 * 1024, include_recovered=False),
            mock.call('q', limit=3, max_bytes=9, include_recovered=True)])


class Stream(Folder):
    def test_whole_file_with_sinks(self):
        bad, known = b'{bad', b'{"n": 9'
        two = b'{"n":3}\\n{"n":4}'
        self.write(b'{"n": 1}', b'', b' ' + bad, known, two, b'[5]')
        self.index({'line_sha256': sha(known), 'recovered_object_classification': 'cut',
                    'recovered_valid_object': {'n': 9}})
        errors, quarantined, warnings = [], [], []
        records = list(R.iter_jsonl_stream(self.ledger, errors=errors, quarantined=quarantined,
                                           structural_warnings=warnings))
        self.assertEqual(records, [{'n': 1}, {'n': 3}, {'n': 4}])
        self.assertEqual(len(errors), 1)
        self.assertEqual({k: v for k, v in errors[0].items() if k != 'error'},
                         {'path': str(self.ledger), 'line_number': 3, 'line_sha256': sha(bad)})
        self.assertEqual(quarantined, [{'path': str(self.ledger), 'line_number': 4, 'line_sha256': sha(known),
                                        'classification': 'cut'}])
        self.assertEqual(warnings, [{'path': str(self.ledger), 'line_number': 5, 'line_sha256': sha(two),
                                     'warning': 'adjacent_json_objects_without_newline', 'object_count': 2}])
        records = list(R.iter_jsonl_stream(self.ledger, include_recovered=True))
        self.assertEqual(records, [{'n': 1}, {'n': 9}, {'n': 3}, {'n': 4}])

    def test_recovered_must_be_an_object(self):
        known = b'{"n": 9'
        self.write(known)
        self.index({'line_sha256': sha(known), 'recovered_valid_object': [9]})
        quarantined = []
        self.assertEqual(list(R.iter_jsonl_stream(self.ledger, include_recovered=True, quarantined=quarantined)),
                         [])
        self.assertEqual(quarantined[0]['classification'], None)

    def test_a_missing_file(self):
        errors = []
        self.assertEqual(list(R.iter_jsonl_stream(self.dir / 'none.jsonl', errors=errors)), [])
        self.assertEqual(len(errors), 1)
        self.assertEqual(set(errors[0]), {'path', 'file_error'})
        with mock.patch.object(Path, 'open', side_effect=OSError('o' * 900)):
            errors = []
            self.assertEqual(list(R.iter_jsonl_stream(self.ledger, errors=errors)), [])
        self.assertEqual(errors, [{'path': str(self.ledger), 'file_error': 'o' * 500}])
        self.assertEqual(list(R.iter_jsonl_stream(self.dir / 'none.jsonl')), [])

    def test_a_long_parse_error_is_cut(self):
        self.write(b'x')
        errors = []
        with mock.patch.object(R, '_decode_json_objects', side_effect=RuntimeError('x' * 400)):
            list(R.iter_jsonl_stream(self.ledger, errors=errors))
        self.assertEqual(errors[0]['error'], 'x' * 300)

    def test_without_sinks_bad_rows_are_dropped_quietly(self):
        self.write(b'{bad', b'{"a":1}{"b":2}', b'{"c": 3}')
        self.assertEqual(list(R.iter_jsonl_stream(self.ledger)), [{'a': 1}, {'b': 2}, {'c': 3}])


class Upsert(Folder):
    def sidecar(self):
        return json.loads(R.quarantine_index_path(self.ledger).read_text())

    def test_new_rows_are_added_once(self):
        errors = [{'line_sha256': ' aa ', 'line_number': 3, 'error': 'e' * 600},
                  {'line_sha256': 'bb', 'tail_line': 2, 'file_error': 'f'},
                  {'line_sha256': 'aa', 'error': 'again'}, {'line_sha256': ''}, {}, 'junk', None]
        before = datetime.now().astimezone()
        result = R.upsert_quarantine_entries(self.ledger, errors, source='audit')
        index = R.quarantine_index_path(self.ledger)
        self.assertEqual((result['index_path'], result['added_count'], result['total_count']), (str(index), 2, 2))
        aa, bb = result['added']
        stamp = aa['quarantined_at']
        self.assertGreaterEqual(datetime.fromisoformat(stamp), before)
        self.assertTrue(stamp.endswith('+00:00'))
        self.assertEqual(aa, {'line_sha256': 'aa', 'line_number': 3, 'tail_line': None, 'error': 'e' * 500,
                              'recovered_object_classification': 'malformed_jsonl', 'quarantined_by': 'audit',
                              'quarantined_at': stamp, 'ledger_path': str(self.ledger)})
        self.assertEqual((bb['line_number'], bb['tail_line'], bb['error']), (None, 2, 'f'))
        self.assertEqual(self.sidecar(), {'event': 'jsonl_quarantine_index', 'ledger_path': str(self.ledger),
                                          'updated_at': stamp, 'updated_by': 'audit', 'quarantined_lines': [aa, bb]})
        text = index.read_text(encoding='utf-8')
        self.assertTrue(text.endswith('}\n'))
        self.assertTrue(text.startswith('{\n  "event"'))
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), [index.name])

    def test_existing_rows_are_kept_and_not_duplicated(self):
        self.index(document={'note': 'kept', 'event': 'old',
                             'quarantined_lines': [{'line_sha256': 'aa', 'old': 0}, {'line_sha256': ''}, 'junk',
                                                   {'line_sha256': ' bb ', 'old': 2}, {'line_sha256': 'aa', 'old': 1}]})
        result = R.upsert_quarantine_entries(self.ledger, [{'line_sha256': 'aa'}, {'line_sha256': 'bb'},
                                                           {'line_sha256': 'cc', 'error': None}],
                                             source='s', classification='torn')
        self.assertEqual((result['added_count'], result['total_count']), (1, 3))
        document = self.sidecar()
        self.assertEqual((document['note'], document['event']), ('kept', 'jsonl_quarantine_index'))
        self.assertTrue(R.quarantine_index_path(self.ledger).read_text().startswith('{\n  "event"'))
        self.assertEqual(document['quarantined_lines'][:2], [{'line_sha256': 'aa', 'old': 1},
                                                             {'line_sha256': ' bb ', 'old': 2}])
        self.assertEqual((document['quarantined_lines'][2]['error'],
                          document['quarantined_lines'][2]['recovered_object_classification']), ('', 'torn'))

    def test_a_broken_or_odd_sidecar_starts_over(self):
        for text in ('{', '[1]', '"x"', json.dumps({'quarantined_lines': 'x', 'keep': 1}),
                     json.dumps({'quarantined_lines': 5}), json.dumps({'quarantined_lines': {'aa': {}}}),
                     json.dumps({'quarantined_lines': None})):
            with self.subTest(text=text):
                R.quarantine_index_path(self.ledger).write_text(text)
                result = R.upsert_quarantine_entries(self.ledger, [{'line_sha256': 'aa'}], source='s')
                self.assertEqual((result['added_count'], result['total_count']), (1, 1))
                self.assertEqual([i['line_sha256'] for i in self.sidecar()['quarantined_lines']], ['aa'])

    def test_nothing_new_still_rewrites_the_header(self):
        result = R.upsert_quarantine_entries(self.dir / 'sub' / 'x.jsonl', [], source='s')
        self.assertEqual((result['added_count'], result['total_count'], result['added']), (0, 0, []))
        document = json.loads((self.dir / 'sub' / 'x_quarantine_index.json').read_text())
        self.assertEqual((document['quarantined_lines'], document['updated_by']), ([], 's'))

    def test_readers_then_skip_the_new_rows(self):
        self.write(b'{"n": 1}', b'{bad', b'{"n": 3}')
        first = R.read_jsonl_tail(self.ledger)
        R.upsert_quarantine_entries(self.ledger, first['errors'], source='audit')
        second = R.read_jsonl_tail(self.ledger)
        self.assertEqual((second['errors'], len(second['quarantined']), second['quarantined'][0]['classification']),
                         ([], 1, 'malformed_jsonl'))
        self.assertEqual(self.ledger.read_bytes(), b'{"n": 1}\n{bad\n{"n": 3}\n')


if __name__ == '__main__':
    unittest.main()
