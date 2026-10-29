import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import select
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock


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

    def fifo_probe(self, operation):
        code = '''
import inspect, os, sys
from pathlib import Path
namespace = {'__name__': 'custody_fifo_probe', '__file__': sys.argv[1]}
exec(compile(Path(sys.argv[1]).read_bytes(), sys.argv[1], 'exec'), namespace)
try:
    if sys.argv[4] == 'read':
        namespace['respond']('read ledger229', Path(sys.argv[2]),
                             index_sha256=sys.argv[3], owner_uid=os.geteuid())
    else:
        namespace['AUDIT_PATH'] = Path(sys.argv[2]) / 'audit-fifo'
        options = {'owner_uid': os.geteuid()} if 'owner_uid' in inspect.signature(namespace['audit']).parameters else {}
        namespace['audit']({'status': 'FIFO_PROBE'}, **options)
except (namespace['Denied'], OSError) as error:
    print(type(error).__name__)
else:
    raise SystemExit('FIFO_WAS_NOT_DENIED')
'''
        return subprocess.run([sys.executable, '-I', '-B', '-c', code,
                               str(SOURCE), str(self.root), self.digest, operation],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, timeout=3, check=True)

    def test_fifo_original_is_denied_without_waiting_for_a_writer(self):
        self.target.unlink()
        os.mkfifo(self.target, 0o600)
        self.assertEqual(self.fifo_probe('read').stdout.strip(), 'Denied')

    def test_fifo_audit_is_denied_without_waiting_for_a_reader(self):
        # A production audit parent must have no writable ancestor, including
        # /tmp. Use the user's controlled HOME for this audit fixture.
        with tempfile.TemporaryDirectory(dir=str(Path.home())) as directory:
            original = self.root
            self.root = Path(directory).resolve()
            try:
                os.mkfifo(self.root / 'audit-fifo', 0o600)
                self.assertEqual(self.fifo_probe('audit').stdout.strip(), 'OSError')
            finally:
                self.root = original

    def invoke_main(self, audit, *, euid=0, argv=None):
        output = SimpleNamespace(buffer=io.BytesIO())
        errors = io.StringIO()
        fixture_uid = os.geteuid()
        actual_respond = reader.respond

        def fixture_respond(command):
            return actual_respond(command, self.root, index_sha256=self.digest,
                                  owner_uid=fixture_uid)

        def installed_stat(path):
            mode = stat.S_IFREG | 0o600 if path == SOURCE.absolute() else stat.S_IFDIR | 0o700
            return SimpleNamespace(st_uid=0, st_mode=mode)

        with mock.patch.object(reader.os, 'geteuid', return_value=euid), \
             mock.patch.dict(reader.os.environ, {'SUDO_USER': 'qfmain',
                             'SSH_ORIGINAL_COMMAND': 'read ledger229'}, clear=True), \
             mock.patch.object(reader.Path, 'lstat', installed_stat), \
             mock.patch.object(reader, 'respond', side_effect=fixture_respond), \
             mock.patch.object(reader, 'audit', side_effect=lambda event: audit(event, output)), \
             mock.patch.object(reader.sys, 'stdout', output), \
             mock.patch.object(reader.sys, 'stderr', errors):
            result = reader.main(['--serve'] if argv is None else argv)
        return result, output.buffer.getvalue(), errors.getvalue()

    def test_main_releases_original_bytes_only_after_successful_audit(self):
        events = []

        def record(event, output):
            self.assertEqual(output.buffer.getvalue(), b'')
            events.append(event)

        result, raw, errors = self.invoke_main(record)
        self.assertEqual((result, raw, errors), (0, self.raw, ''))
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['status'], 'READ_COMPLETE')
        self.assertNotIn('原字节', json.dumps(events, ensure_ascii=False))

    def test_main_refuses_all_original_bytes_when_audit_fails(self):
        def full_audit(event, output):
            raise reader.Denied('audit_capacity')

        result, raw, errors = self.invoke_main(full_audit)
        self.assertEqual((result, raw), (2, b''))
        self.assertEqual(json.loads(errors), {'error': 'audit_capacity'})

    def test_main_rejects_nonroot_caller_before_audit(self):
        audit = mock.Mock()
        result, raw, errors = self.invoke_main(audit, euid=501)
        self.assertEqual((result, raw), (2, b''))
        self.assertEqual(json.loads(errors), {'error': 'caller_not_qfmain'})
        audit.assert_not_called()


class AuditBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=str(Path.home()))
        self.root = Path(self.temp.name).resolve()
        self.parent = self.root / 'audit'
        self.parent.mkdir(mode=0o700)
        self.log = self.parent / 'access.jsonl'

    def tearDown(self):
        self.temp.cleanup()

    def audit(self):
        with mock.patch.object(reader, 'AUDIT_PATH', self.log):
            reader.audit({'status': 'FIXTURE_ONLY'}, owner_uid=os.geteuid())

    def test_unsafe_parent_is_denied_without_creating_a_log(self):
        self.parent.chmod(0o777)
        with self.assertRaisesRegex(reader.Denied, 'unsafe_audit_parent'):
            self.audit()
        self.assertFalse(self.log.exists())

    def test_linked_parent_is_denied_without_creating_a_log(self):
        alias = self.root / 'alias'
        alias.symlink_to(self.parent, target_is_directory=True)
        self.log = alias / 'access.jsonl'
        with self.assertRaises(OSError):
            self.audit()
        self.assertFalse((self.parent / 'access.jsonl').exists())

    def audit_while_held(self, mode):
        self.log.write_bytes(b'')
        self.log.chmod(mode)
        holder_code = ('import fcntl,sys; f=open(sys.argv[1], "r+"); '
                       'fcntl.flock(f,fcntl.LOCK_EX); print("LOCKED",flush=True); '
                       'sys.stdin.readline()')
        holder = subprocess.Popen([sys.executable, '-I', '-B', '-c', holder_code, str(self.log)],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, universal_newlines=True)
        try:
            ready, _, _ = select.select([holder.stdout], [], [], 3)
            self.assertTrue(ready, 'fixture_holder_not_ready')
            self.assertEqual(holder.stdout.readline().strip(), 'LOCKED')
            probe = '''
import inspect,os,sys
from pathlib import Path
namespace={'__name__':'audit_lock_probe','__file__':sys.argv[1]}
exec(compile(Path(sys.argv[1]).read_bytes(),sys.argv[1],'exec'),namespace)
namespace['AUDIT_PATH']=Path(sys.argv[2])
options={'owner_uid':os.geteuid()} if 'owner_uid' in inspect.signature(namespace['audit']).parameters else {}
try:
    namespace['audit']({'status':'LOCK_PROBE'},**options)
except namespace['Denied'] as error:
    print(str(error))
else:
    raise SystemExit('LOCKED_AUDIT_WAS_NOT_DENIED')
'''
            result = subprocess.run([sys.executable, '-I', '-B', '-c', probe,
                                     str(SOURCE), str(self.log)], stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, universal_newlines=True,
                                    timeout=3, check=True)
            self.assertEqual(self.log.read_bytes(), b'')
            return result.stdout.strip()
        finally:
            try:
                holder.communicate(input='RELEASE\n', timeout=3)
            except subprocess.TimeoutExpired:
                holder.kill()
                holder.communicate()

    def test_invalid_permissions_are_denied_before_waiting_for_a_lock(self):
        self.assertEqual(self.audit_while_held(0o666), 'writable_by_others')

    def test_valid_audit_with_existing_lock_fails_without_waiting(self):
        self.assertEqual(self.audit_while_held(0o600), 'audit_busy')

    def test_safe_parent_appends_private_audit_record(self):
        self.audit()
        self.assertEqual(json.loads(self.log.read_text()), {'status': 'FIXTURE_ONLY'})
        self.assertEqual(self.log.stat().st_mode & 0o777, 0o600)


if __name__ == '__main__':
    unittest.main()
