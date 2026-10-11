"""Synthetic temporary files only. Never invokes fixed production main()."""
import fcntl
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

HERE = Path(__file__).absolute().parent
spec = importlib.util.spec_from_file_location('probe', HERE / 'diagnose_canonical_json.py')
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


class ProbeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='fixture-', dir=HERE)
        self.root = Path(self.temp.name)
        self.ledger = self.root / 'ledger'
        self.lock = self.root / 'lock'
        self.source = self.root / 'source.py'
        self.lock.write_bytes(b'')
        self.source.write_bytes(b'# inert fixture source\n')

    def tearDown(self):
        self.temp.cleanup()

    def inspect(self, raw):
        self.ledger.write_bytes(raw)
        return p.inspect_paths(self.ledger, self.lock, self.source, noatime=False)

    def scan(self, raw, **kw):
        return p.scan(io.BytesIO(raw), len(raw), time.monotonic() + 2, **kw)

    def test_valid_complete_and_empty_with_no_raw_export(self):
        raw = b'{"SECRET_KEY_927":"SECRET_VALUE_927"}\n \t\n{}\r\n'
        value = self.inspect(raw)
        self.assertEqual(value['status'], 'COMPLETE_JSON_SYNTAX_EOF')
        self.assertTrue(value['complete_stable_history'])
        self.assertTrue(value['file_stable'] and value['source_stable'])
        self.assertEqual(value['scan']['whole_file_sha256'], hashlib.sha256(raw).hexdigest())
        self.assertEqual(value['scan']['rows_examined'], 3)
        self.assertEqual(value['scan']['blank_rows'], 1)
        self.assertNotIn('SECRET', p.encoded(value).decode())
        self.assertNotIn(str(self.root), p.encoded(value).decode())
        self.assertTrue(self.inspect(b'')['complete_stable_history'])

    def test_first_malformed_offsets_and_no_error_text(self):
        first = b'{}\n'; bad = b'{"PRIVATE_927": }\n'
        result = self.inspect(first + bad + b'not read\n')
        self.assertEqual(result['status'], 'INVALID_JSON')
        value = result['scan']; issue = value['first_issue']
        self.assertFalse(value['complete_eof'])
        self.assertEqual(value['rows_examined'], 2)
        self.assertEqual(value['bytes_examined'], len(first + bad))
        self.assertEqual(issue['physical_line_1based'], 2)
        self.assertEqual(issue['byte_offset_0based'], 3)
        self.assertEqual(issue['length_bytes'], len(bad))
        self.assertEqual(issue['line_sha256'], hashlib.sha256(bad).hexdigest())
        try: json.loads(bad)
        except json.JSONDecodeError as e:
            self.assertEqual(issue['exception']['pos'], e.pos)
            self.assertEqual(issue['exception']['lineno'], e.lineno)
            self.assertEqual(issue['exception']['colno'], e.colno)
        wire = p.encoded(result).decode()
        self.assertNotIn('PRIVATE', wire)
        self.assertNotIn('Expecting', wire)
        self.assertNotIn('not read', wire)

    def test_partial_valid_or_invalid_is_not_complete_json(self):
        for raw in (b'{}', b'{"x":'):
            result = self.inspect(raw)
            self.assertEqual(result['status'], 'PARTIAL_LINE_NO_FINAL_LF')
            self.assertFalse(result['complete_stable_history'])
            self.assertEqual(result['scan']['first_issue']['newline'], 'NONE')
            self.assertIsNone(result['scan']['first_issue']['exception'])

    def test_large_line_hash_is_prefix_only(self):
        valid = b'{"s":"' + b'x' * (p.MAX_LINE - 9) + b'"}\n'
        self.assertEqual(len(valid), p.MAX_LINE)
        self.assertTrue(self.inspect(valid)['complete_stable_history'])
        raw = b'x' * (p.MAX_LINE + 20) + b'\n'
        outer = self.inspect(raw)
        self.assertTrue(outer['file_stable'])
        result = outer['scan']
        self.assertEqual(result['status'], 'LINE_SIZE_BOUND')
        issue = result['first_issue']
        self.assertIsNone(issue['length_bytes'])
        self.assertEqual(issue['captured_bytes'], p.MAX_LINE + 1)
        self.assertEqual(issue['hash_scope'], 'BOUNDED_PREFIX_NOT_WHOLE_LINE')
        self.assertIsNone(issue['line_sha256'])
        self.assertEqual(issue['captured_bytes_sha256'], hashlib.sha256(raw[:p.MAX_LINE+1]).hexdigest())
        self.assertIsNone(result['whole_file_sha256'])

    def test_actual_limit_constants_and_line_count(self):
        self.assertEqual((p.MAX_BYTES, p.MAX_LINES, p.MAX_LINE, p.MAX_SECONDS),
                         (134217728, 65536, 262144, 2.0))
        result = self.scan(b'{}\n{}\n', max_lines=1)
        self.assertEqual(result['status'], 'LINE_COUNT_BOUND')
        self.assertEqual(result['rows_examined'], 1)
        self.assertFalse(result['complete_eof'])
        self.assertTrue(self.scan(b'{}\n', max_lines=1)['complete_eof'])

    def test_file_size_limit_never_reads(self):
        class NeverRead:
            def readline(self, *args): raise AssertionError('read')
        result = p.scan(NeverRead(), p.MAX_BYTES + 1, time.monotonic() + 2)
        self.assertEqual(result['status'], 'FILE_SIZE_BOUND')
        self.assertEqual(result['bytes_examined'], 0)
        self.assertFalse(result['complete_eof'])
        with self.ledger.open('wb') as fixture:
            fixture.seek(p.MAX_BYTES)
            fixture.write(b'\n')
        actual = p.inspect_paths(self.ledger, self.lock, self.source, noatime=False)
        self.assertEqual(actual['status'], 'FILE_SIZE_BOUND')
        self.assertEqual(actual['scan']['bytes_examined'], 0)
        self.assertTrue(actual['file_stable'])

    def test_utf8_invalid_and_nonprintable_classes(self):
        result = self.inspect(b'{"s":"\xff"}\n')
        issue = result['scan']['first_issue']
        self.assertEqual(result['status'], 'INVALID_ENCODING')
        self.assertFalse(issue['utf8_valid'])
        self.assertEqual(issue['exception']['kind'], 'UnicodeDecodeError')
        raw = b'{"s":"\x00\x01"}\n'
        result = self.inspect(raw)
        issue = result['scan']['first_issue']
        self.assertEqual(result['status'], 'INVALID_JSON')
        self.assertTrue(issue['utf8_valid'])
        self.assertEqual(issue['nul_byte_count'], 1)
        self.assertEqual(issue['raw_C0_non_JSON_whitespace_count'], 2)
        self.assertEqual(issue['nonprintable_unicode_categories']['Cc'], 3)

    def test_bom_matches_original_json_bytes_semantics(self):
        valid = b'\xef\xbb\xbf{}\n'
        self.assertEqual(self.inspect(valid)['status'], 'COMPLETE_JSON_SYNTAX_EOF')
        issue = self.inspect(b'\xef\xbb\xbf{\n')['scan']['first_issue']
        self.assertEqual(issue['bom_prefix'], 'UTF8')
        self.assertTrue(issue['utf8_valid'])
        self.assertEqual(issue['nonprintable_unicode_categories']['Cf'], 1)

    def test_held_projection_lock(self):
        self.ledger.write_bytes(b'{}\n')
        with self.lock.open('rb') as held:
            fcntl.flock(held.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = p.inspect_paths(self.ledger, self.lock, self.source, noatime=False)
        self.assertEqual(result['predicate'], 'LOCK_BUSY')
        self.assertIsNone(result['scan'])

    def test_alias_and_read_change_refuse(self):
        self.ledger.symlink_to(self.source)
        result = p.inspect_paths(self.ledger, self.lock, self.source, noatime=False)
        self.assertEqual(result['predicate'], 'LEAF_NOT_SINGLE_REGULAR_FILE')
        self.ledger.unlink(); self.ledger.write_bytes(b'{}\n')
        original = p.scan
        def changed(*a, **kw):
            value = original(*a, **kw)
            self.ledger.write_bytes(b'[]\n')
            return value
        with patch.object(p, 'scan', changed):
            result = p.inspect_paths(self.ledger, self.lock, self.source, noatime=False)
        self.assertEqual(result['predicate'], 'SOURCE_LEDGER_OR_LOCK_CHANGED')
        self.assertFalse(result['complete_stable_history'])

    def test_completion_timeout_is_never_full_pass(self):
        self.ledger.write_bytes(b'{}\n')
        with patch.object(p, 'scan', side_effect=p.Deadline()):
            result = p.inspect_paths(self.ledger, self.lock, self.source, noatime=False)
        self.assertEqual(result['status'], 'TIME_BOUND_HELD')
        self.assertFalse(result['complete_stable_history'])
        self.assertIsNone(result['source_stable'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
