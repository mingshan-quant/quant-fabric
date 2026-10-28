import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1] / 'tools/r51_custody_reader.py'
SPEC = importlib.util.spec_from_file_location('r51_custody_reader', SOURCE)
reader = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reader)


class CustodyReadTests(unittest.TestCase):
    def setUp(self):
        # resolve() handles macOS's public /var -> /private/var alias before
        # testing that the reader itself never follows a supplied symlink.
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve() / 'custody'
        self.root.mkdir(mode=0o700)
        self.index = self.root / reader.OBJECTS['index']
        self.index.parent.mkdir(parents=True, mode=0o700)
        self.index.write_bytes(b'{"immutable":true}\n')
        self.index.chmod(0o600)
        self.digest = hashlib.sha256(self.index.read_bytes()).hexdigest()
        self.target = self.root / reader.OBJECTS['ledger229']
        self.raw = '{"revision":229,"note":"原字节"}\n'.encode()
        self.target.write_bytes(self.raw)
        self.target.chmod(0o600)

    def tearDown(self):
        self.temp.cleanup()

    def response(self, command):
        return reader.respond(command, self.root, index_sha256=self.digest, owner_uid=os.geteuid())

    def test_exact_original_bytes_and_digest(self):
        raw, meta = self.response('read ledger229')
        self.assertEqual(raw, self.raw)
        self.assertEqual(meta['sha256'], hashlib.sha256(self.raw).hexdigest())

    def test_stat_has_no_original_contents(self):
        raw, _ = self.response('stat ledger229')
        self.assertEqual(json.loads(raw)['bytes'], len(self.raw))
        self.assertNotIn('原字节'.encode(), raw)

    def test_path_or_shell_injection_never_becomes_a_path(self):
        for command in ('read ../../etc/shadow', 'read index;id', 'read index\n',
                        'read  index', 'read INDEX', 'read ledger229 extra',
                        'write ledger229', 'read\tindex', 'read index$(id)'):
            with self.subTest(command=command), self.assertRaises(reader.Denied):
                self.response(command)

    def test_changed_index_blocks_every_other_read(self):
        self.index.write_bytes(b'{"immutable":false}\n')
        with self.assertRaisesRegex(reader.Denied, 'custody_index_mismatch'):
            self.response('read ledger229')

    def test_symlink_leaf_is_denied(self):
        self.target.unlink()
        self.target.symlink_to(self.index)
        with self.assertRaises(reader.Denied):
            self.response('read ledger229')

    def test_symlink_custody_ancestor_is_denied(self):
        alias = self.root.parent / 'alias'
        alias.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(reader.Denied):
            reader.respond('read index', alias, index_sha256=self.digest, owner_uid=os.geteuid())

    def test_oversized_file_is_denied(self):
        self.target.write_bytes(b'x' * (reader.MAX_BYTES + 1))
        with self.assertRaisesRegex(reader.Denied, 'object_size'):
            self.response('read ledger229')

    def test_group_writable_custody_is_denied(self):
        self.root.chmod(0o770)
        with self.assertRaises(reader.Denied):
            self.response('read ledger229')

    def test_group_writable_nonsticky_ancestor_is_denied(self):
        self.root.parent.chmod(0o770)
        with self.assertRaisesRegex(reader.Denied, 'unsafe_root_ancestor'):
            self.response('read ledger229')

    def test_group_writable_original_is_denied(self):
        self.target.chmod(0o660)
        with self.assertRaisesRegex(reader.Denied, 'writable_by_others'):
            self.response('read ledger229')

    def test_empty_source_is_not_a_success(self):
        self.target.write_bytes(b'')
        with self.assertRaisesRegex(reader.Denied, 'object_size'):
            self.response('read ledger229')

    def test_missing_checkpoint_stays_missing(self):
        with self.assertRaisesRegex(reader.Denied, 'object_open_failed'):
            self.response('read checkpoint231')


if __name__ == '__main__':
    unittest.main()
