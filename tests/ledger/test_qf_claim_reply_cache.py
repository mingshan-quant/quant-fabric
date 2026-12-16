"""Private custody of already-issued claim leases: key, payload digest and file rules.

`qf_claim_reply_cache` keeps the lease token of a claim that was already granted,
so a repeated claim request can be answered with the same lease instead of a new
one.  These tests pin how a cache entry is named and written, which checks a
replay must pass before the stored token is handed back, and what pruning removes.
Every token is a made-up 64-character value, and every file lives in a private
temporary root, so the real cache is never read or written.
"""
import hashlib
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

for _parent in Path(__file__).resolve().parents:
    for _relative in ('qf/ledger/hub', 'runtime/hub'):
        if (_parent / _relative / 'qf_claim_reply_cache.py').is_file():
            sys.path.insert(0, str(_parent / _relative))
            break
    else:
        continue
    break
import qf_claim_reply_cache as C


def fake_token(seed='a'):
    return hashlib.sha256(('stand-in-' + seed).encode()).hexdigest()


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def task(token=None, **extra):
    token = fake_token() if token is None else token
    value = {'task_id': 'task-1', 'claim_id': 'claim-1', 'claimed_by': 'node-a',
             'worker_generation': 3, 'lease_token_sha256': digest(token),
             'task_type': 'scan', 'params': {'b': 2, 'a': 1}, 'target_node': 'node-a',
             'created_at': '2026-12-16T00:00:00Z', 'status': 'claimed'}
    value.update(extra)
    return value


def expected_key(t):
    raw = json.dumps([t['task_id'], t['claim_id'], t['claimed_by'], t['worker_generation']],
                     separators=(',', ':')).encode()
    return hashlib.sha256(raw).hexdigest() + '.json'


def expected_payload(t):
    value = {k: t.get(k) for k in ('task_id', 'task_type', 'params', 'target_node', 'created_at')}
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.parent = Path(self._tmp.name)
        self.root = self.parent / 'cache'

    def private_root(self):
        self.root.mkdir(mode=0o700)
        os.chmod(self.root, 0o700)
        return self.root

    def reason(self, ctx):
        return ctx.exception.args[0]

    def entry(self, t):
        return self.root / expected_key(t)

    def rewrite(self, t, **changes):
        path = self.entry(t)
        obj = json.loads(path.read_text())
        obj.update(changes)
        path.write_text(json.dumps(obj, sort_keys=True))
        os.chmod(path, 0o600)
        return obj


class ConstantsTests(Base):
    def test_limit_and_error_type(self):
        self.assertEqual(C.MAX_ENTRIES, 256)
        self.assertTrue(issubclass(C.ReplyUnavailable, RuntimeError))


class DirectoryTests(Base):
    def test_creates_missing_root_private_and_returns_path(self):
        got = C._directory(str(self.root))
        self.assertIsInstance(got, Path)
        self.assertEqual(got, self.root)
        self.assertTrue(self.root.is_dir())
        self.assertEqual(stat.S_IMODE(self.root.stat().st_mode), 0o700)

    def test_existing_private_root_is_accepted(self):
        self.private_root()
        self.assertEqual(C._directory(self.root), self.root)

    def test_open_modes_are_refused(self):
        self.private_root()
        for mode in (0o750, 0o705, 0o755, 0o770, 0o600, 0o1700):
            with self.subTest(mode=oct(mode)):
                os.chmod(self.root, mode)
                with self.assertRaises(C.ReplyUnavailable) as ctx:
                    C._directory(self.root)
                self.assertEqual(self.reason(ctx), 'claim_reply_directory_not_private')
        os.chmod(self.root, 0o700)

    def test_symlinked_root_is_refused(self):
        real = self.parent / 'real'
        real.mkdir(mode=0o700)
        os.chmod(real, 0o700)
        self.root.symlink_to(real)
        with self.assertRaises(C.ReplyUnavailable) as ctx:
            C._directory(self.root)
        self.assertEqual(self.reason(ctx), 'claim_reply_directory_not_private')

    def test_non_directory_with_private_mode_is_refused(self):
        self.private_root()
        real = Path.lstat
        root = self.root

        def as_file(path):
            s = real(path)
            if Path(path) != root:
                return s
            return SimpleNamespace(st_mode=stat.S_IFREG | 0o700, st_uid=s.st_uid)

        with mock.patch.object(C.Path, 'lstat', autospec=True, side_effect=as_file):
            with self.assertRaises(C.ReplyUnavailable) as ctx:
                C._directory(self.root)
        self.assertEqual(self.reason(ctx), 'claim_reply_directory_not_private')

    def test_other_owner_is_refused(self):
        self.private_root()
        euid = os.geteuid()
        with mock.patch.object(C.os, 'geteuid', return_value=euid + 1):
            with self.assertRaises(C.ReplyUnavailable) as ctx:
                C._directory(self.root)
        self.assertEqual(self.reason(ctx), 'claim_reply_directory_not_private')

    def test_missing_parent_is_not_created(self):
        nested = self.parent / 'absent' / 'cache'
        with self.assertRaises(FileNotFoundError):
            C._directory(nested)
        self.assertFalse((self.parent / 'absent').exists())

    def test_regular_file_in_place_of_root_raises_os_error(self):
        self.root.write_text('x')
        with self.assertRaises(FileExistsError):
            C._directory(self.root)


class KeyTests(Base):
    def test_key_is_digest_of_compact_identity_list(self):
        t = task()
        self.assertEqual(C._key(t), expected_key(t))
        self.assertEqual(len(C._key(t)), 69)
        self.assertTrue(C._key(t).endswith('.json'))

    def test_each_identity_field_changes_key(self):
        base = C._key(task())
        for field, value in (('task_id', 'task-2'), ('claim_id', 'claim-2'),
                             ('claimed_by', 'node-b'), ('worker_generation', 4)):
            with self.subTest(field=field):
                self.assertNotEqual(C._key(task(**{field: value})), base)

    def test_other_fields_do_not_change_key(self):
        base = C._key(task())
        for field, value in (('lease_token_sha256', digest('other')), ('params', {}),
                             ('task_type', 'other'), ('status', 'done')):
            with self.subTest(field=field):
                self.assertEqual(C._key(task(**{field: value})), base)

    def test_generation_type_is_part_of_key(self):
        self.assertNotEqual(C._key(task(worker_generation=3)), C._key(task(worker_generation='3')))

    def test_missing_identity_field_raises_key_error(self):
        for field in ('task_id', 'claim_id', 'claimed_by', 'worker_generation'):
            with self.subTest(field=field):
                t = task()
                del t[field]
                with self.assertRaises(KeyError):
                    C._key(t)


class PayloadDigestTests(Base):
    def test_digest_matches_independent_value(self):
        t = task()
        self.assertEqual(C._payload_digest(t), expected_payload(t))

    def test_each_payload_field_changes_digest(self):
        base = C._payload_digest(task())
        for field, value in (('task_id', 'task-2'), ('task_type', 'other'),
                             ('params', {'a': 1}), ('target_node', 'node-b'),
                             ('created_at', '2026-12-17T00:00:00Z')):
            with self.subTest(field=field):
                self.assertNotEqual(C._payload_digest(task(**{field: value})), base)

    def test_identity_and_extra_fields_do_not_change_digest(self):
        base = C._payload_digest(task())
        for field, value in (('claim_id', 'claim-9'), ('claimed_by', 'node-z'),
                             ('worker_generation', 9), ('status', 'running'),
                             ('lease_token_sha256', digest('x'))):
            with self.subTest(field=field):
                self.assertEqual(C._payload_digest(task(**{field: value})), base)

    def test_params_key_order_does_not_matter(self):
        self.assertEqual(C._payload_digest(task(params={'a': 1, 'b': 2})),
                         C._payload_digest(task(params={'b': 2, 'a': 1})))

    def test_missing_payload_field_counts_as_null(self):
        t = task()
        del t['target_node']
        self.assertEqual(C._payload_digest(t), C._payload_digest(task(target_node=None)))
        self.assertNotEqual(C._payload_digest(t), C._payload_digest(task()))


class RetainTests(Base):
    def test_writes_private_entry_with_exact_content(self):
        t = task(extra_field='not stored')
        C.retain(self.root, t, fake_token())
        path = self.entry(t)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), [path.name])
        s = path.lstat()
        self.assertTrue(stat.S_ISREG(s.st_mode))
        self.assertEqual(stat.S_IMODE(s.st_mode), 0o600)
        want = {k: t[k] for k in ('task_id', 'claim_id', 'claimed_by', 'worker_generation',
                                  'lease_token_sha256')}
        want['lease_token'] = fake_token()
        want['task_payload_sha256'] = expected_payload(t)
        self.assertEqual(path.read_bytes(), json.dumps(want, sort_keys=True).encode())

    def test_root_is_created_private(self):
        C.retain(self.root, task(), fake_token())
        self.assertEqual(stat.S_IMODE(self.root.stat().st_mode), 0o700)

    def test_file_and_directory_are_synced(self):
        real = os.fsync
        seen = []

        def record(fd):
            seen.append(os.fstat(fd))
            return real(fd)

        t = task()
        with mock.patch.object(C.os, 'fsync', side_effect=record):
            C.retain(self.root, t, fake_token())
        self.assertEqual(len(seen), 2)
        self.assertTrue(stat.S_ISREG(seen[0].st_mode))
        self.assertEqual(seen[0].st_ino, self.entry(t).stat().st_ino)
        self.assertTrue(stat.S_ISDIR(seen[1].st_mode))
        self.assertEqual(seen[1].st_ino, self.root.stat().st_ino)

    def test_token_must_match_binding(self):
        self.private_root()
        good = fake_token()
        cases = {'bytes': good.encode(), 'none': None, 'int': 7, 'short': good[:63],
                 'long': good + '0', 'upper': good.upper(), 'other': fake_token('b'),
                 'padded': ' ' + good[1:]}
        t = task(good)
        for name, token in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(C.ReplyUnavailable) as ctx:
                    C.retain(self.root, t, token)
                self.assertEqual(self.reason(ctx), 'claim_reply_token_binding')
        self.assertEqual(list(self.root.iterdir()), [])

    def test_token_length_is_checked_even_when_hash_matches(self):
        self.private_root()
        base = fake_token()
        for token in (base[:63], base + 'f', '', base * 2):
            with self.subTest(length=len(token)):
                with self.assertRaises(C.ReplyUnavailable) as ctx:
                    C.retain(self.root, task(token), token)
                self.assertEqual(self.reason(ctx), 'claim_reply_token_binding')
        self.assertEqual(list(self.root.iterdir()), [])

    def test_token_is_hashed_exactly_as_given(self):
        self.private_root()
        short = fake_token()[:63]
        for token in (short + ' ', ' ' + short, short + '\n'):
            with self.subTest(token=repr(token[-2:])):
                with self.assertRaises(C.ReplyUnavailable) as ctx:
                    C.retain(self.root, task(token, lease_token_sha256=digest(short)), token)
                self.assertEqual(self.reason(ctx), 'claim_reply_token_binding')

    def test_any_64_character_text_with_matching_hash_is_kept_as_is(self):
        for token in ('A' * 64, 'Z' + fake_token()[1:], '1' * 64):
            with self.subTest(token=token[:4]):
                t = task(token, claim_id='claim-' + token[:4])
                C.retain(self.root, t, token)
                self.assertEqual(C.recover(self.root, t), token)

    def test_temporary_file_uses_pending_prefix(self):
        real = os.replace
        seen = []

        def record(src, dst):
            seen.append((Path(src), Path(dst)))
            return real(src, dst)

        t = task()
        with mock.patch.object(C.os, 'replace', side_effect=record):
            C.retain(self.root, t, fake_token())
        self.assertEqual(len(seen), 1)
        src, dst = seen[0]
        self.assertEqual(src.parent, self.root)
        self.assertTrue(src.name.startswith('.pending-'))
        self.assertEqual(dst, self.entry(t))

    def test_token_check_comes_before_capacity(self):
        self.private_root()
        for n in range(C.MAX_ENTRIES):
            (self.root / f'filler-{n}').write_text('')
        with self.assertRaises(C.ReplyUnavailable) as ctx:
            C.retain(self.root, task(), fake_token('b'))
        self.assertEqual(self.reason(ctx), 'claim_reply_token_binding')

    def test_directory_check_comes_before_token(self):
        self.private_root()
        os.chmod(self.root, 0o755)
        with self.assertRaises(C.ReplyUnavailable) as ctx:
            C.retain(self.root, task(), None)
        self.assertEqual(self.reason(ctx), 'claim_reply_directory_not_private')
        os.chmod(self.root, 0o700)

    def test_capacity_counts_every_entry(self):
        self.private_root()
        for n in range(C.MAX_ENTRIES - 2):
            (self.root / f'filler-{n}').write_text('')
        (self.root / '.pending-x').write_text('')
        (self.root / 'subdir').mkdir()
        with self.assertRaises(C.ReplyUnavailable) as ctx:
            C.retain(self.root, task(), fake_token())
        self.assertEqual(self.reason(ctx), 'claim_reply_capacity')
        self.assertFalse(self.entry(task()).exists())

    def test_one_below_capacity_is_accepted(self):
        self.private_root()
        for n in range(C.MAX_ENTRIES - 1):
            (self.root / f'filler-{n}').write_text('')
        C.retain(self.root, task(), fake_token())
        self.assertTrue(self.entry(task()).exists())
        self.assertEqual(sum(1 for _ in self.root.iterdir()), C.MAX_ENTRIES)

    def test_second_retain_for_same_claim_is_a_collision(self):
        t = task()
        C.retain(self.root, t, fake_token())
        before = self.entry(t).read_bytes()
        changed = task(params={'z': 1})
        with self.assertRaises(C.ReplyUnavailable) as ctx:
            C.retain(self.root, changed, fake_token())
        self.assertEqual(self.reason(ctx), 'claim_reply_collision')
        self.assertEqual(self.entry(t).read_bytes(), before)
        self.assertEqual([p.name for p in self.root.iterdir()], [self.entry(t).name])

    def test_failed_replace_leaves_no_pending_file(self):
        self.private_root()
        with mock.patch.object(C.os, 'replace', side_effect=OSError('stand-in failure')):
            with self.assertRaises(OSError):
                C.retain(self.root, task(), fake_token())
        self.assertEqual(list(self.root.iterdir()), [])

    def test_missing_binding_field_raises_key_error(self):
        t = task()
        del t['lease_token_sha256']
        with self.assertRaises(KeyError):
            C.retain(self.root, t, fake_token())

    def test_different_claims_get_separate_entries(self):
        a, b = task(), task(claim_id='claim-2', lease_token_sha256=digest(fake_token('b')))
        C.retain(self.root, a, fake_token())
        C.retain(self.root, b, fake_token('b'))
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         sorted([expected_key(a), expected_key(b)]))


class RecoverTests(Base):
    def stored(self, **extra):
        t = task(**extra)
        C.retain(self.root, t, fake_token())
        return t

    def assertReason(self, t, reason):
        with self.assertRaises(C.ReplyUnavailable) as ctx:
            C.recover(self.root, t)
        self.assertEqual(self.reason(ctx), reason)

    def test_round_trip_returns_token(self):
        t = self.stored()
        self.assertEqual(C.recover(self.root, t), fake_token())
        self.assertEqual(C.recover(str(self.root), dict(t, status='running')), fake_token())

    def test_missing_entry(self):
        self.private_root()
        self.assertReason(task(), 'claim_reply_missing_or_invalid')

    def test_other_claim_identity_finds_nothing(self):
        self.stored()
        for field, value in (('task_id', 'task-2'), ('claim_id', 'claim-2'),
                             ('claimed_by', 'node-b'), ('worker_generation', 4)):
            with self.subTest(field=field):
                self.assertReason(task(**{field: value}), 'claim_reply_missing_or_invalid')

    def test_changed_binding_in_request_is_identity_mismatch(self):
        self.stored()
        self.assertReason(task(lease_token_sha256=digest(fake_token('b'))),
                          'claim_reply_identity_mismatch')

    def test_each_stored_identity_field_is_compared(self):
        t = self.stored()
        original = json.loads(self.entry(t).read_text())
        for field, value in (('task_id', 'task-x'), ('claim_id', 'claim-x'),
                             ('claimed_by', 'node-x'), ('worker_generation', 99),
                             ('lease_token_sha256', digest('x'))):
            with self.subTest(field=field):
                self.rewrite(t, **original)
                self.rewrite(t, **{field: value})
                self.assertReason(t, 'claim_reply_identity_mismatch')

    def test_stored_identity_type_must_match(self):
        t = self.stored()
        self.rewrite(t, worker_generation='3')
        self.assertReason(t, 'claim_reply_identity_mismatch')

    def test_missing_payload_digest_is_contract_change(self):
        t = self.stored()
        obj = json.loads(self.entry(t).read_text())
        del obj['task_payload_sha256']
        self.entry(t).write_text(json.dumps(obj))
        os.chmod(self.entry(t), 0o600)
        self.assertReason(t, 'claim_reply_contract_changed')

    def test_stored_token_of_other_type_is_refused_even_if_text_matches(self):
        token = '1' * 64
        t = task(token)
        C.retain(self.root, t, token)
        self.rewrite(t, lease_token=int(token))
        self.assertReason(t, 'claim_reply_token_mismatch')

    def test_unserialisable_request_payload_is_invalid(self):
        t = self.stored()
        self.assertReason(dict(t, params={1, 2}), 'claim_reply_missing_or_invalid')

    def test_stored_identity_field_missing_is_mismatch(self):
        t = self.stored()
        obj = json.loads(self.entry(t).read_text())
        del obj['claimed_by']
        self.entry(t).write_text(json.dumps(obj))
        os.chmod(self.entry(t), 0o600)
        self.assertReason(t, 'claim_reply_identity_mismatch')

    def test_changed_payload_is_contract_change(self):
        self.stored()
        for field, value in (('params', {'a': 1}), ('task_type', 'other'),
                             ('target_node', 'node-b'), ('created_at', 'later')):
            with self.subTest(field=field):
                self.assertReason(task(**{field: value}), 'claim_reply_contract_changed')

    def test_identity_is_checked_before_payload(self):
        t = self.stored()
        self.rewrite(t, claim_id='claim-x', task_payload_sha256='0' * 64)
        self.assertReason(t, 'claim_reply_identity_mismatch')

    def test_payload_is_checked_before_token(self):
        t = self.stored()
        self.rewrite(t, task_payload_sha256='0' * 64, lease_token='bad')
        self.assertReason(t, 'claim_reply_contract_changed')

    def test_stored_token_must_match_binding(self):
        t = self.stored()
        for name, value in (('other', fake_token('b')), ('upper', fake_token().upper()),
                            ('number', 5), ('null', None), ('list', [fake_token()])):
            with self.subTest(case=name):
                self.rewrite(t, lease_token=value)
                self.assertReason(t, 'claim_reply_token_mismatch')

    def test_file_mode_must_be_exactly_private(self):
        t = self.stored()
        for mode in (0o644, 0o640, 0o400, 0o700, 0o604):
            with self.subTest(mode=oct(mode)):
                os.chmod(self.entry(t), mode)
                self.assertReason(t, 'claim_reply_file_not_private')
        os.chmod(self.entry(t), 0o600)
        self.assertEqual(C.recover(self.root, t), fake_token())

    def test_size_limit_is_4096_bytes(self):
        t = self.stored()
        raw = self.entry(t).read_bytes()
        self.entry(t).write_bytes(raw + b' ' * (4096 - len(raw)))
        self.assertEqual(self.entry(t).stat().st_size, 4096)
        self.assertEqual(C.recover(self.root, t), fake_token())
        self.entry(t).write_bytes(raw + b' ' * (4097 - len(raw)))
        self.assertReason(t, 'claim_reply_file_not_private')

    def test_whole_file_up_to_limit_is_parsed(self):
        t = self.stored()
        obj = json.loads(self.entry(t).read_text())
        obj['pad'] = ''
        size = len(json.dumps(obj).encode())
        obj['pad'] = 'p' * (4096 - size)
        raw = json.dumps(obj).encode()
        self.assertEqual(len(raw), 4096)
        self.assertEqual(raw[-1:], b'}')
        self.entry(t).write_bytes(raw)
        self.assertEqual(C.recover(self.root, t), fake_token())

    def test_symlink_entry_is_not_followed(self):
        t = self.stored()
        target = self.parent / 'elsewhere.json'
        os.replace(self.entry(t), target)
        self.entry(t).symlink_to(target)
        self.assertReason(t, 'claim_reply_missing_or_invalid')

    def test_directory_entry_is_not_a_file(self):
        self.private_root()
        t = task()
        self.entry(t).mkdir()
        self.assertReason(t, 'claim_reply_missing_or_invalid')

    def test_non_regular_file_type_is_refused(self):
        t = self.stored()
        real = os.fstat

        def as_fifo(fd):
            s = real(fd)
            return SimpleNamespace(st_mode=stat.S_IFIFO | 0o600, st_uid=s.st_uid, st_size=s.st_size)

        with mock.patch.object(C.os, 'fstat', side_effect=as_fifo):
            self.assertReason(t, 'claim_reply_file_not_private')

    def test_other_owner_file_is_refused(self):
        t = self.stored()
        real = os.fstat

        def other_owner(fd):
            s = real(fd)
            return SimpleNamespace(st_mode=s.st_mode, st_uid=s.st_uid + 1, st_size=s.st_size)

        with mock.patch.object(C.os, 'fstat', side_effect=other_owner):
            self.assertReason(t, 'claim_reply_file_not_private')

    def test_unreadable_json_is_invalid(self):
        t = self.stored()
        for raw in (b'', b'{', b'not json', b'\xff\xfe'):
            with self.subTest(raw=raw):
                self.entry(t).write_bytes(raw)
                os.chmod(self.entry(t), 0o600)
                self.assertReason(t, 'claim_reply_missing_or_invalid')

    def test_non_object_json_is_not_caught(self):
        t = self.stored()
        self.entry(t).write_bytes(b'[1, 2]')
        os.chmod(self.entry(t), 0o600)
        with self.assertRaises(AttributeError):
            C.recover(self.root, t)

    def test_request_missing_binding_field_is_invalid(self):
        t = self.stored()
        del t['lease_token_sha256']
        self.assertReason(t, 'claim_reply_missing_or_invalid')

    def test_request_missing_identity_field_raises_key_error(self):
        self.stored()
        t = task()
        del t['claim_id']
        with self.assertRaises(KeyError):
            C.recover(self.root, t)

    def test_open_root_is_refused_before_reading(self):
        t = self.stored()
        os.chmod(self.root, 0o750)
        self.assertReason(t, 'claim_reply_directory_not_private')
        os.chmod(self.root, 0o700)

    def test_cause_is_not_chained(self):
        self.private_root()
        with self.assertRaises(C.ReplyUnavailable) as ctx:
            C.recover(self.root, task())
        self.assertIsNone(ctx.exception.__cause__)
        self.assertTrue(ctx.exception.__suppress_context__)


class PruneTests(Base):
    def put(self, t, token_seed):
        token = fake_token(token_seed)
        t = dict(t, lease_token_sha256=digest(token))
        C.retain(self.root, t, token)
        return t

    def names(self):
        return sorted(p.name for p in self.root.iterdir())

    def test_keeps_claimed_and_running_and_drops_others(self):
        keep_a = self.put(task(claim_id='c-a', status='claimed'), 'a')
        keep_b = self.put(task(claim_id='c-b', status='running'), 'b')
        drop_c = self.put(task(claim_id='c-c', status='done'), 'c')
        drop_d = self.put(task(claim_id='c-d', status='claimed'), 'd')
        states = {'a': keep_a, 'b': keep_b, 'c': drop_c}
        self.assertIsNone(C.prune(self.root, states))
        self.assertEqual(self.names(), sorted([expected_key(keep_a), expected_key(keep_b)]))
        self.assertFalse(self.entry(drop_d).exists())

    def test_other_statuses_are_not_active(self):
        for status in ('queued', 'failed', 'cancelled', 'Claimed', None):
            with self.subTest(status=status):
                t = self.put(task(status='claimed'), 's')
                C.prune(self.root, {'x': dict(t, status=status)})
                self.assertEqual(self.names(), [])

    def test_missing_status_is_not_active(self):
        t = self.put(task(), 's')
        state = dict(t)
        del state['status']
        C.prune(self.root, {'x': state})
        self.assertEqual(self.names(), [])

    def test_active_needs_truthy_claim_fields(self):
        for field, value in (('claim_id', ''), ('claimed_by', None), ('worker_generation', 0)):
            with self.subTest(field=field):
                t = self.put(task(**{field: value}), 'f')
                self.assertTrue(self.entry(t).exists())
                C.prune(self.root, {'x': t})
                self.assertEqual(self.names(), [])

    def test_active_needs_each_claim_field_present(self):
        for field in ('claim_id', 'claimed_by', 'worker_generation'):
            with self.subTest(field=field):
                t = self.put(task(), 'g')
                state = dict(t)
                del state[field]
                C.prune(self.root, {'x': state})
                self.assertEqual(self.names(), [])

    def test_only_cache_shaped_regular_files_are_removed(self):
        self.private_root()
        keep = {'notes.txt': 'file', 'a' * 64 + '.jsn': 'file', 'b' * 63 + '.json': 'file',
                'c' * 65 + '.json': 'file', 'd' * 64 + '.json': 'dir', '.pendingx': 'file',
                'pending-x': 'file', 'g' * 64 + 'xjson': 'file'}
        drop = ['.pending-abc', '.pending-', 'e' * 64 + '.json']
        for name, kind in keep.items():
            if kind == 'dir':
                (self.root / name).mkdir()
            else:
                (self.root / name).write_text('')
        for name in drop:
            (self.root / name).write_text('')
        target = self.parent / 'target'
        target.write_text('')
        link = 'f' * 64 + '.json'
        (self.root / link).symlink_to(target)
        C.prune(self.root, {})
        self.assertEqual(self.names(), sorted(list(keep) + [link]))
        self.assertTrue(target.exists())

    def test_other_owner_files_are_kept(self):
        self.private_root()
        for name in ('.pending-a', 'a' * 64 + '.json'):
            (self.root / name).write_text('')
        real = Path.lstat
        root = self.root

        def other_owner(path):
            s = real(path)
            if Path(path) == root:
                return s
            return SimpleNamespace(st_mode=s.st_mode, st_uid=s.st_uid + 1)

        with mock.patch.object(C.Path, 'lstat', autospec=True, side_effect=other_owner):
            C.prune(self.root, {})
        self.assertEqual(self.names(), sorted(['.pending-a', 'a' * 64 + '.json']))

    def test_walk_is_bounded_to_limit(self):
        self.private_root()
        names = [f'.pending-{n:04d}' for n in range(C.MAX_ENTRIES + 20)]
        for name in names:
            (self.root / name).write_text('')
        ordered = [self.root / n for n in names]
        with mock.patch.object(C.Path, 'iterdir', return_value=iter(ordered)):
            C.prune(self.root, {})
        self.assertEqual(self.names(), names[C.MAX_ENTRIES:])

    def test_open_root_is_refused(self):
        self.private_root()
        (self.root / '.pending-a').write_text('')
        os.chmod(self.root, 0o755)
        with self.assertRaises(C.ReplyUnavailable) as ctx:
            C.prune(self.root, {})
        self.assertEqual(self.reason(ctx), 'claim_reply_directory_not_private')
        os.chmod(self.root, 0o700)
        self.assertEqual(self.names(), ['.pending-a'])

    def test_kept_entry_still_recovers(self):
        t = self.put(task(), 'k')
        (self.root / '.pending-left').write_text('')
        C.prune(self.root, {'k': t})
        self.assertEqual(self.names(), [expected_key(t)])
        self.assertEqual(C.recover(self.root, t), fake_token('k'))


if __name__ == '__main__':
    unittest.main()
