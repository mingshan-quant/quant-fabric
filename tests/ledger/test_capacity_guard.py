"""Hub disk and inode admission: sampling, history, growth trend and blockers.

`capacity_guard` decides whether new work may write to the Hub filesystem.  These
tests pin the current rules: which samples count as valid, how the bounded
history file is read and written, how the hourly growth median is formed, and
which blockers each pressure level raises.  The filesystem counters come from a
stand-in for `os.statvfs`, the clock is fixed, and every file lives in a private
temporary root, so the real install is never read or written.
"""
import fcntl
import json
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

for _parent in Path(__file__).resolve().parents:
    for _relative in ('qf/ledger/hub', 'runtime/hub'):
        if (_parent / _relative / 'capacity_guard.py').is_file():
            sys.path.insert(0, str(_parent / _relative))
            break
    else:
        continue
    break
import capacity_guard as C

GIB = 1024 ** 3
T0 = 1_800_000_000 + 1800  # half past an hour


def row(at=T0, used=50 * GIB, available=50 * GIB, total=110 * GIB, inodes=10_000_000,
        free_inodes=9_000_000, device=7, **extra):
    value = {'at': at, 'device': device, 'total_bytes': total, 'used_bytes': used,
             'available_bytes': available, 'inodes': inodes, 'free_inodes': free_inodes}
    value.update(extra)
    return value


def series(count, step, current_used=50 * GIB, **changes):
    """`count` hourly rows before T0, used bytes rising by `step` each hour."""
    return [row(at=T0 - 3600 * k, used=current_used - step * k,
                available=50 * GIB + step * k, **changes) for k in range(count, 0, -1)]


class Constants(unittest.TestCase):
    def test_published_limits(self):
        self.assertEqual(str(C.ROOT), '/opt/quant-fabric')
        self.assertEqual((C.GIB, C.HISTORY_NAME), (GIB, 'capacity_history_v1.json'))
        self.assertEqual((C.MAX_HISTORY_BYTES, C.MAX_HOURS), (65536, 168))
        self.assertEqual((C.SMALL_BYTES, C.SMALL_INODES), (1024 ** 2, 16))


class Valid(unittest.TestCase):
    def test_a_full_row_is_valid(self):
        self.assertTrue(C._valid(row()))
        self.assertTrue(C._valid(row(at=1)))
        self.assertTrue(C._valid(row(at=1.5, peak_used_bytes=0, recovery_floor_bytes=0)))
        self.assertTrue(C._valid(row(used=0, available=1, total=1, free_inodes=10_000_000, device=0)))

    def test_rejected_rows(self):
        cases = {
            'not a mapping': ['x'],
            'missing counter': {k: v for k, v in row().items() if k != 'inodes'},
            'bool counter': row(device=True),
            'float counter': row(used=1.0),
            'negative counter': row(free_inodes=-1),
            'text time': row(at='1'),
            'bool time': row(at=True),
            'infinite time': row(at=math.inf),
            'nan time': row(at=math.nan),
            'zero time': row(at=0),
            'negative time': row(at=-5),
            'used and available exceed total': row(total=100 * GIB - 1),
            'nothing usable': row(used=0, available=0, total=0),
            'no inodes': row(inodes=0, free_inodes=0),
            'more free inodes than inodes': row(free_inodes=10_000_001),
            'float peak': row(peak_used_bytes=1.0),
            'negative floor': row(recovery_floor_bytes=-1),
            'bool floor': row(recovery_floor_bytes=False),
        }
        for name, value in cases.items():
            with self.subTest(name):
                self.assertFalse(C._valid(value))
        self.assertFalse(C._valid(None))


class Root(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.history = self.root / '14_ledgers' / 'capacity_history_v1.json'
        self.clock = mock.patch.object(C.time, 'time', return_value=float(T0))
        self.clock.start()
        self.addCleanup(self.clock.stop)

    def counters(self, blocks=110 * 2 ** 18, free=60 * 2 ** 18, available=50 * 2 ** 18,
                 files=10_000_000, favail=9_000_000):
        return SimpleNamespace(f_blocks=blocks, f_frsize=4096, f_bfree=free, f_bavail=available,
                               f_files=files, f_favail=favail)

    def statvfs(self, **changes):
        return mock.patch.object(C.os, 'statvfs', return_value=self.counters(**changes))

    def write_history(self, value, raw=None):
        self.history.parent.mkdir(parents=True, exist_ok=True)
        self.history.write_bytes(raw if raw is not None else json.dumps(value).encode())


class Sample(Root):
    def test_counters_and_floor(self):
        with self.statvfs() as statvfs:
            sampled = C.sample(self.root)
        statvfs.assert_called_once_with(self.root)
        self.assertEqual(sampled, {
            'at': float(T0), 'device': os.stat(self.root).st_dev,
            'total_bytes': 110 * GIB, 'used_bytes': 50 * GIB, 'available_bytes': 50 * GIB,
            'inodes': 10_000_000, 'free_inodes': 9_000_000, 'recovery_floor_bytes': 4 * GIB})
        self.assertTrue(C._valid(sampled))

    def test_the_clock_is_kept_as_given(self):
        with mock.patch.object(C.time, 'time', return_value=T0 + 0.25), self.statvfs():
            self.assertEqual(C.sample(self.root)['at'], T0 + 0.25)

    def test_floor_is_twice_the_largest_database(self):
        (self.root / '09_configs/hermes').mkdir(parents=True)
        (self.root / '14_ledgers').mkdir()
        with open(self.root / '09_configs/hermes/state.db', 'wb') as handle:
            handle.truncate(3 * GIB)
        with open(self.root / '14_ledgers/v8_canonical_core.sqlite3', 'wb') as handle:
            handle.truncate(2 * GIB)
        with self.statvfs():
            self.assertEqual(C.sample(str(self.root))['recovery_floor_bytes'], 6 * GIB)
        with open(self.root / '14_ledgers/v8_canonical_core.sqlite3', 'wb') as handle:
            handle.truncate(5 * GIB)
        with self.statvfs():
            self.assertEqual(C.sample(self.root)['recovery_floor_bytes'], 10 * GIB)

    def test_small_or_missing_databases_keep_four_gib(self):
        (self.root / '14_ledgers/v8_canonical_core.sqlite3').mkdir(parents=True)
        (self.root / '09_configs/hermes').mkdir(parents=True)
        with open(self.root / '09_configs/hermes/state.db', 'wb') as handle:
            handle.truncate(2 * GIB - 1)
        with self.statvfs():
            self.assertEqual(C.sample(self.root)['recovery_floor_bytes'], 4 * GIB)


class ReadHistory(Root):
    def test_missing_is_its_own_status(self):
        self.assertEqual(C.read_history(self.root), ([], 'UNKNOWN_MISSING'))
        self.assertEqual(C.read_history(str(self.root)), ([], 'UNKNOWN_MISSING'))

    def test_a_valid_history(self):
        rows = [row(at=T0 - 3600), row()]
        self.write_history({'schema': 'capacity_history_v1.json', 'samples': rows})
        self.assertEqual(C.read_history(self.root), (rows, 'AVAILABLE'))
        self.write_history({'schema': 'capacity_history_v1.json', 'samples': []})
        self.assertEqual(C.read_history(self.root), ([], 'AVAILABLE'))

    def test_the_row_count_bound(self):
        rows = [row(at=T0 - k) for k in range(168)]
        self.write_history({'schema': 'capacity_history_v1.json', 'samples': rows})
        self.assertEqual(C.read_history(self.root)[1], 'AVAILABLE')
        self.write_history({'schema': 'capacity_history_v1.json', 'samples': rows + [row()]})
        self.assertEqual(C.read_history(self.root), ([], 'UNKNOWN_UNREADABLE_OR_INVALID'))

    def test_the_byte_bound(self):
        base = json.dumps({'schema': 'capacity_history_v1.json', 'samples': []})
        exact = (base[:-1] + ' ' * (65536 - len(base)) + '}').encode()
        self.assertEqual(len(exact), 65536)
        self.write_history(None, raw=exact)
        self.assertEqual(C.read_history(self.root), ([], 'AVAILABLE'))
        self.write_history(None, raw=exact[:-1] + b' }')
        self.assertEqual(C.read_history(self.root), ([], 'UNKNOWN_UNREADABLE_OR_INVALID'))

    def test_a_file_that_grows_after_its_size_check(self):
        self.write_history({'schema': 'capacity_history_v1.json', 'samples': []})
        real_stat = Path.stat
        target = self.history

        def small_stat(path, *args, **kwargs):
            result = real_stat(path, *args, **kwargs)
            if path == target:
                return SimpleNamespace(st_size=10, st_mode=result.st_mode)
            return result

        valid = json.dumps({'schema': 'capacity_history_v1.json', 'samples': []}).encode()
        self.write_history(None, raw=valid + b' ' * (65537 - len(valid)))
        with mock.patch.object(Path, 'stat', small_stat):
            self.assertEqual(C.read_history(self.root), ([], 'UNKNOWN_UNREADABLE_OR_INVALID'))
        self.write_history(None, raw=valid + b' ' * (65536 - len(valid)))
        with mock.patch.object(Path, 'stat', small_stat):
            self.assertEqual(C.read_history(self.root), ([], 'AVAILABLE'))

    def test_unreadable_or_invalid(self):
        good = {'schema': 'capacity_history_v1.json', 'samples': [row()]}
        cases = {
            'bad json': b'{',
            'not utf-8': b'\xff\xfe',
            'list document': b'[]',
            'no samples': json.dumps({'schema': 'capacity_history_v1.json'}).encode(),
            'wrong schema': json.dumps(dict(good, schema='capacity_history_v2.json')).encode(),
            'no schema': json.dumps({'samples': []}).encode(),
            'samples not a list': json.dumps(dict(good, samples={'a': row()})).encode(),
            'samples an empty mapping': json.dumps(dict(good, samples={})).encode(),
            'samples empty text': json.dumps(dict(good, samples='')).encode(),
            'bad row': json.dumps(dict(good, samples=[row(), row(inodes=0, free_inodes=0)])).encode(),
            'null row': json.dumps(dict(good, samples=[None])).encode(),
        }
        for name, raw in cases.items():
            with self.subTest(name):
                self.write_history(None, raw=raw)
                self.assertEqual(C.read_history(self.root), ([], 'UNKNOWN_UNREADABLE_OR_INVALID'))

    def test_a_symlink_or_folder_is_refused(self):
        real = self.root / 'elsewhere.json'
        real.write_text(json.dumps({'schema': 'capacity_history_v1.json', 'samples': []}))
        self.history.parent.mkdir(parents=True)
        self.history.symlink_to(real)
        self.assertEqual(C.read_history(self.root), ([], 'UNKNOWN_UNREADABLE_OR_INVALID'))
        self.history.unlink()
        self.history.mkdir()
        self.assertEqual(C.read_history(self.root), ([], 'UNKNOWN_UNREADABLE_OR_INVALID'))
        self.history.rmdir()
        self.history.symlink_to(self.root / 'missing.json')
        self.assertEqual(C.read_history(self.root), ([], 'UNKNOWN_UNREADABLE_OR_INVALID'))


UNKNOWN = {'status': 'UNKNOWN', 'sustained_bytes_per_second': None, 'forecast_72h_bytes': None}


class Growth(unittest.TestCase):
    def test_six_hourly_intervals_calibrate(self):
        rows = series(6, 3_600_000)
        self.assertEqual(C.growth(row(), rows), {
            'status': 'CALIBRATED_HOURLY_MEDIAN', 'sustained_bytes_per_second': 1000.0,
            'forecast_72h_bytes': 259_200_000, 'hour_intervals': 6,
            'sampled_peak_used_bytes': 50 * GIB})
        self.assertEqual(C.growth(row(), series(5, 3_600_000)), UNKNOWN)

    def test_forecast_rounds_up(self):
        rows = [row(at=T0 - 3601 * k, used=50 * GIB - 1000 * k, available=50 * GIB + 1000 * k)
                for k in range(6, 0, -1)]
        result = C.growth(row(), rows)
        self.assertEqual(result['sustained_bytes_per_second'], 1000 / 3601)
        self.assertEqual(result['forecast_72h_bytes'], 71_981)

    def test_unknown_inputs(self):
        rows = series(8, 3_600_000)
        for name, history in (('empty', []), ('bad row', rows + [row(at=T0 - 60, inodes=0, free_inodes=0)]),
                              ('future row', rows + [row(at=T0 + 1)])):
            with self.subTest(name):
                self.assertEqual(C.growth(row(), history), UNKNOWN)
        self.assertEqual(C.growth(row(), rows + [row(at=T0)])['status'], 'CALIBRATED_HOURLY_MEDIAN')

    def test_a_row_from_the_same_second_counts_as_recent(self):
        rows = [row(at=T0 - 3600 * k, used=50 * GIB - 3_600_000 * k, available=50 * GIB + 3_600_000 * k)
                for k in range(9, 2, -1)]
        self.assertEqual(C.growth(row(), rows), UNKNOWN)
        result = C.growth(row(), rows + [row(at=T0, used=0, available=100 * GIB)])
        self.assertEqual((result['status'], result['hour_intervals']), ('CALIBRATED_HOURLY_MEDIAN', 6))

    def test_only_rows_from_the_same_filesystem_count(self):
        self.assertEqual(C.growth(row(), series(8, 3_600_000, device=8)), UNKNOWN)
        self.assertEqual(C.growth(row(), series(8, 3_600_000, total=111 * GIB)), UNKNOWN)
        mixed = series(8, 3_600_000)
        for foreign in mixed[-3:]:
            foreign['device'] = 8
        self.assertEqual(C.growth(row(), mixed), UNKNOWN)
        mixed = series(9, 3_600_000)
        mixed[-1]['device'] = 8
        self.assertEqual(C.growth(row(), mixed)['hour_intervals'], 7)

    def test_the_newest_compatible_row_must_be_two_hours_old_at_most(self):
        rows = [row(at=T0 - 7200 - 3600 * k, used=50 * GIB - 3_600_000 * (k + 2),
                    available=50 * GIB + 3_600_000 * (k + 2)) for k in range(8, -1, -1)]
        self.assertEqual(C.growth(row(), rows)['status'], 'CALIBRATED_HOURLY_MEDIAN')
        self.assertEqual(C.growth(row(at=T0 + 1), rows), UNKNOWN)

    def test_rows_older_than_a_week_are_dropped(self):
        old = [row(at=T0 - 168 * 3600 - 3600 * k) for k in range(10)]
        self.assertEqual(C.growth(row(), old + series(5, 3_600_000)), UNKNOWN)
        week = [row(at=T0 - 3600 * k) for k in range(168, 161, -1)] + [row(at=T0 - 3600)]
        self.assertEqual(C.growth(row(), week)['hour_intervals'], 7)
        self.assertEqual(C.growth(row(), week[1:])['hour_intervals'], 6)
        week[0]['at'] -= 1
        self.assertEqual(C.growth(row(), week)['hour_intervals'], 6)

    def test_last_sample_of_each_hour_and_last_25_points(self):
        rows = series(30, 3_600_000)
        rows.append(row(at=T0 - 3600 - 1000, used=0, available=100 * GIB))
        result = C.growth(row(), rows)
        self.assertEqual((result['hour_intervals'], result['sustained_bytes_per_second']), (24, 1000.0))

    def test_the_newest_25_points_are_used(self):
        rows = [row(at=T0 - 3600 * k, used=50 * GIB - 3_600_000 * min(k, 14),
                    available=50 * GIB + 3_600_000 * min(k, 14)) for k in range(30, 0, -1)]
        result = C.growth(row(), rows)
        self.assertEqual((result['hour_intervals'], result['sustained_bytes_per_second']), (24, 1000.0))

    def test_intervals_outside_three_quarters_to_one_and_a_half_hours_are_skipped(self):
        rows = series(8, 3_600_000)
        del rows[3]
        result = C.growth(row(), rows)
        self.assertEqual(result['hour_intervals'], 6)
        rows = [row(at=T0 - 6 * 5400 + 5400 * k, used=GIB * k, available=60 * GIB - GIB * k) for k in range(6)]
        result = C.growth(row(used=6 * GIB, available=54 * GIB), rows)
        self.assertEqual((result['hour_intervals'], result['sustained_bytes_per_second']), (6, GIB / 5400))
        rows = [row(at=T0 - 6 * 5401 + 5401 * k) for k in range(6)]
        self.assertEqual(C.growth(row(), rows), UNKNOWN)

    def test_a_three_quarter_hour_gap_counts(self):
        for gap, intervals in ((2700, 7), (2699, 6)):
            with self.subTest(gap=gap):
                rows = [row(at=T0 - gap - 3600 * k, used=1000 * (6 - k), available=100 * GIB - 1000 * (6 - k))
                        for k in range(6, -1, -1)]
                result = C.growth(row(used=7000, available=100 * GIB - 7000), rows)
                self.assertEqual(result['hour_intervals'], intervals)
                self.assertEqual(result['sustained_bytes_per_second'], 1000 / 3600)

    def test_span_of_six_hours_is_required(self):
        current = row(at=T0 - 1800)
        rows = [row(at=T0 - 1800 - 3001 * k) for k in range(6, 0, -1)]
        self.assertEqual(len({int(r['at'] // 3600) for r in rows + [current]}), 7)
        self.assertEqual(C.growth(current, rows), UNKNOWN)

    def test_signed_median_and_peak(self):
        rows = series(6, 3_600_000)
        rows[2]['used_bytes'] += 100 * 3_600_000
        rows[2]['available_bytes'] -= 100 * 3_600_000
        rows[3]['peak_used_bytes'] = 60 * GIB
        result = C.growth(row(), rows)
        self.assertEqual(result['sustained_bytes_per_second'], 1000.0)
        self.assertEqual(result['sampled_peak_used_bytes'], 60 * GIB)
        shrinking = series(6, -3_600_000)
        result = C.growth(row(), shrinking)
        self.assertEqual((result['sustained_bytes_per_second'], result['forecast_72h_bytes']), (0.0, 0))
        self.assertEqual(result['sampled_peak_used_bytes'], 50 * GIB + 6 * 3_600_000)


class EvaluateInputs(unittest.TestCase):
    def test_bounds_must_be_nonnegative_integers(self):
        for kwargs in ({'requested_bytes': -1}, {'requested_inodes': 1.0}, {'pending_bytes': True},
                       {'pending_inodes': -1}, {'requested_bytes': '1'}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError) as caught:
                    C.evaluate(row(), **kwargs)
                self.assertEqual(str(caught.exception), 'capacity_budget_requires_nonnegative_integer_bounds')

    def test_pending_must_be_given(self):
        for kwargs in ({'pending_bytes': None}, {'pending_inodes': None}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError) as caught:
                    C.evaluate({}, **kwargs)
                self.assertEqual(str(caught.exception), 'pending_capacity_must_be_explicit')

    def test_an_unknown_filesystem_refuses_everything(self):
        for current in ({}, row(inodes=0, free_inodes=0), None):
            with self.subTest(current=current):
                self.assertEqual(C.evaluate(current, requested_bytes=0, requested_inodes=0), {
                    'pressure': 'UNKNOWN', 'admission_allowed': False, 'blockers': ['filesystem_unknown'],
                    'existing_state_and_returns_preserved': True, 'maintenance_required': True})


class EvaluatePressure(unittest.TestCase):
    def pressure(self, **changes):
        return C.evaluate(row(**changes), requested_bytes=0, requested_inodes=0)['pressure']

    def test_byte_thresholds(self):
        self.assertEqual(self.pressure(used=84 * GIB, available=16 * GIB), 'OK')
        self.assertEqual(self.pressure(used=85 * GIB, available=15 * GIB), 'WARN')
        self.assertEqual(self.pressure(used=89 * GIB, available=11 * GIB), 'WARN')
        self.assertEqual(self.pressure(used=90 * GIB, available=10 * GIB), 'CRITICAL')

    def test_effective_size_ignores_reserved_blocks(self):
        result = C.evaluate(row(used=85 * GIB, available=15 * GIB, total=200 * GIB), requested_bytes=0,
                            requested_inodes=0)
        self.assertEqual((result['pressure'], result['usage_percent']), ('WARN', 85.0))

    def test_inode_thresholds(self):
        self.assertEqual(self.pressure(free_inodes=1_500_001), 'OK')
        self.assertEqual(self.pressure(free_inodes=1_500_000), 'WARN')
        self.assertEqual(self.pressure(free_inodes=1_000_001), 'WARN')
        self.assertEqual(self.pressure(free_inodes=1_000_000), 'CRITICAL')

    def test_inode_floor_and_byte_reserve(self):
        self.assertEqual(self.pressure(inodes=200_000, free_inodes=99_999), 'CRITICAL')
        self.assertEqual(self.pressure(inodes=200_000, free_inodes=100_000), 'OK')
        self.assertEqual(self.pressure(inodes=1_000_000, free_inodes=100_000), 'CRITICAL')
        self.assertEqual(self.pressure(inodes=1_000_000, free_inodes=150_000), 'WARN')
        self.assertEqual(self.pressure(inodes=10_000_001, free_inodes=1_000_000), 'CRITICAL')
        self.assertEqual(self.pressure(inodes=10_000_001, free_inodes=1_000_001), 'WARN')
        self.assertEqual(self.pressure(used=5 * GIB, available=4 * GIB, total=9 * GIB), 'CRITICAL')
        self.assertEqual(self.pressure(used=1 * GIB, available=4 * GIB + 1, total=9 * GIB), 'OK')
        self.assertEqual(self.pressure(used=1 * GIB, available=6 * GIB, total=9 * GIB,
                                       recovery_floor_bytes=6 * GIB), 'CRITICAL')
        self.assertEqual(self.pressure(used=1 * GIB, available=6 * GIB + 1, total=9 * GIB,
                                       recovery_floor_bytes=6 * GIB), 'OK')
        self.assertEqual(self.pressure(used=1 * GIB, available=4 * GIB, total=9 * GIB,
                                       recovery_floor_bytes=GIB), 'CRITICAL')


class EvaluateAdmission(unittest.TestCase):
    def test_the_full_report_for_small_work(self):
        current = row()
        history = series(6, 3_600_000)
        result = C.evaluate(current, history, requested_bytes=1024 ** 2, requested_inodes=16,
                            pending_bytes=GIB, pending_inodes=10)
        self.assertEqual(result, {
            'pressure': 'OK', 'admission_allowed': True, 'blockers': [],
            'usage_percent': 50.0, 'inode_usage_percent': 10.0, 'sample': current,
            'available_bytes': 50 * GIB, 'free_inodes': 9_000_000,
            'recovery_floor_bytes': 4 * GIB, 'inode_floor': 1_000_000, 'growth': C.growth(current, history),
            'requested_bytes': 1024 ** 2, 'requested_inodes': 16, 'pending_bytes': GIB, 'pending_inodes': 10,
            'after_budget_bytes': 49 * GIB - 1024 ** 2, 'after_budget_inodes': 9_000_000 - 26,
            'headroom_to_85_bytes': int(.85 * 100 * GIB - 50 * GIB),
            'headroom_to_90_bytes': int(.90 * 100 * GIB - 50 * GIB),
            'work_class': 'BOUNDED_SMALL', 'maintenance_required': False,
            'existing_state_and_returns_preserved': True, 'automatic_deletion_authorized': False,
            'budget_authority': 'trusted_caller_batch_peak_not_payload_or_atomic_filesystem_quota'})
        self.assertEqual(result['growth']['status'], 'CALIBRATED_HOURLY_MEDIAN')

    def test_work_classes(self):
        def work_class(**kwargs):
            return C.evaluate(row(), **kwargs)['work_class']
        self.assertEqual(work_class(), 'UNBOUNDED')
        self.assertEqual(work_class(requested_bytes=0), 'UNBOUNDED')
        self.assertEqual(work_class(requested_inodes=0), 'UNBOUNDED')
        self.assertEqual(work_class(requested_bytes=1024 ** 2 + 1, requested_inodes=0), 'BOUNDED_LARGE')
        self.assertEqual(work_class(requested_bytes=0, requested_inodes=17), 'BOUNDED_LARGE')
        self.assertEqual(work_class(requested_bytes=0, requested_inodes=0), 'BOUNDED_SMALL')

    def test_headroom_never_goes_below_zero(self):
        result = C.evaluate(row(used=95 * GIB, available=5 * GIB))
        self.assertEqual((result['headroom_to_85_bytes'], result['headroom_to_90_bytes']), (0, 0))
        result = C.evaluate(row(used=87 * GIB, available=13 * GIB))
        self.assertEqual((result['headroom_to_85_bytes'], result['headroom_to_90_bytes']),
                         (0, int(.90 * 100 * GIB - 87 * GIB)))

    def blockers(self, current=None, history=(), **kwargs):
        return C.evaluate(current or row(), history, **kwargs)['blockers']

    def test_byte_and_inode_reserves_count_pending_work(self):
        self.assertEqual(self.blockers(requested_bytes=0, requested_inodes=0, pending_bytes=46 * GIB), [])
        self.assertEqual(self.blockers(requested_bytes=0, requested_inodes=0, pending_bytes=46 * GIB + 1),
                         ['recovery_byte_reserve'])
        self.assertEqual(self.blockers(requested_bytes=1, requested_inodes=0, pending_bytes=46 * GIB),
                         ['recovery_byte_reserve'])
        self.assertEqual(self.blockers(requested_bytes=0, requested_inodes=0, pending_inodes=8_000_000), [])
        self.assertEqual(self.blockers(requested_bytes=0, requested_inodes=1, pending_inodes=8_000_000),
                         ['inode_reserve'])
        self.assertEqual(self.blockers(requested_bytes=0, requested_inodes=0, pending_inodes=8_000_001),
                         ['inode_reserve'])

    def test_the_inode_floor_rounds_up(self):
        current = row(inodes=10_000_001, free_inodes=9_000_001)
        self.assertEqual(self.blockers(current, requested_bytes=0, requested_inodes=0, pending_inodes=8_000_000), [])
        self.assertEqual(self.blockers(current, requested_bytes=0, requested_inodes=0, pending_inodes=8_000_001),
                         ['inode_reserve'])

    def test_unbounded_work_needs_room_below_85_percent(self):
        self.assertEqual(self.blockers(), [])
        self.assertEqual(self.blockers(pending_bytes=35 * GIB - 1), [])
        self.assertEqual(self.blockers(pending_bytes=35 * GIB), ['unbounded_growth_at_pressure'])
        self.assertEqual(self.blockers(requested_bytes=35 * GIB), ['unbounded_growth_at_pressure'])
        self.assertEqual(self.blockers(requested_inodes=7_500_000), ['unbounded_growth_at_pressure'])
        self.assertEqual(self.blockers(pending_inodes=7_499_999), [])
        self.assertEqual(self.blockers(row(used=85 * GIB, available=15 * GIB)), ['unbounded_growth_at_pressure'])
        self.assertEqual(self.blockers(row(used=85 * GIB, available=15 * GIB), requested_bytes=0,
                                       requested_inodes=0), [])

    def test_large_work_stops_at_critical_or_90_percent(self):
        large = {'requested_bytes': 1024 ** 2 + 1, 'requested_inodes': 0}
        self.assertEqual(self.blockers(**large), [])
        warn = C.evaluate(row(used=85 * GIB, available=15 * GIB), **large)
        self.assertEqual((warn['pressure'], warn['blockers'], warn['admission_allowed']), ('WARN', [], True))
        refused = C.evaluate(row(), pending_bytes=40 * GIB, **large)
        self.assertEqual((refused['blockers'], refused['admission_allowed']), (['new_large_work_at_critical'], False))
        self.assertEqual(self.blockers(pending_bytes=40 * GIB - 1024 ** 2 - 2, **large), [])
        self.assertEqual(self.blockers(pending_bytes=40 * GIB - 1024 ** 2 - 1, **large),
                         ['new_large_work_at_critical'])
        self.assertEqual(self.blockers(pending_inodes=8_000_000, requested_bytes=0, requested_inodes=17),
                         ['inode_reserve', 'new_large_work_at_critical'])
        critical = row(used=1 * GIB, available=6 * GIB, total=9 * GIB, recovery_floor_bytes=6 * GIB)
        self.assertEqual(self.blockers(critical, requested_bytes=0, requested_inodes=17),
                         ['new_large_work_at_critical'])
        self.assertEqual(self.blockers(critical, requested_bytes=1, requested_inodes=17),
                         ['recovery_byte_reserve', 'new_large_work_at_critical'])
        self.assertEqual(self.blockers(critical, requested_bytes=0, requested_inodes=0), [])
        self.assertEqual(self.blockers(critical, requested_bytes=1, requested_inodes=0),
                         ['recovery_byte_reserve'])
        self.assertEqual(self.blockers(row(free_inodes=1_000_000), requested_bytes=0, requested_inodes=17),
                         ['inode_reserve', 'new_large_work_at_critical'])

    def test_sustained_growth_must_fit_above_the_reserve(self):
        history = series(6, 3_600_000)
        forecast = 259_200_000
        roomy = row(used=10 * GIB, available=4 * GIB + forecast)
        result = C.evaluate(roomy, history, requested_bytes=0, requested_inodes=17)
        self.assertEqual((result['blockers'], result['maintenance_required']), ([], False))
        tight = row(used=10 * GIB, available=4 * GIB + forecast - 1)
        result = C.evaluate(tight, history, requested_bytes=0, requested_inodes=17)
        self.assertEqual((result['blockers'], result['maintenance_required']),
                         (['sustained_growth_headroom'], True))
        result = C.evaluate(tight, history, requested_bytes=0, requested_inodes=0)
        self.assertEqual((result['blockers'], result['maintenance_required']), ([], True))
        result = C.evaluate(tight, history)
        self.assertEqual(result['blockers'], ['sustained_growth_headroom'])

    def test_zero_growth_against_an_exhausted_reserve(self):
        flat = series(6, 0)
        current = row(used=10 * GIB, available=4 * GIB + 10)
        result = C.evaluate(current, flat, requested_bytes=20, requested_inodes=17)
        self.assertEqual((result['pressure'], result['growth']['forecast_72h_bytes']), ('OK', 0))
        self.assertEqual(result['blockers'], ['recovery_byte_reserve'])
        self.assertFalse(result['maintenance_required'])

    def test_history_may_be_any_iterable(self):
        rows = series(6, 3_600_000)
        self.assertEqual(C.evaluate(row(), iter(rows))['growth'], C.growth(row(), rows))
        self.assertEqual(C.evaluate(row(), tuple(rows))['growth']['status'], 'CALIBRATED_HOURLY_MEDIAN')

    def test_warn_alone_requires_maintenance(self):
        result = C.evaluate(row(used=85 * GIB, available=15 * GIB), requested_bytes=0, requested_inodes=0)
        self.assertEqual((result['admission_allowed'], result['maintenance_required']), (True, True))
        self.assertEqual(C.evaluate(row(), requested_bytes=0, requested_inodes=0)['maintenance_required'], False)


class CurrentPolicy(Root):
    def test_live_sample_with_history_status(self):
        with self.statvfs():
            result = C.current_policy(self.root, requested_bytes=0, requested_inodes=0)
        self.assertEqual((result['pressure'], result['history_read_status']), ('OK', 'UNKNOWN_MISSING'))
        self.assertEqual(result['sample']['device'], os.stat(self.root).st_dev)
        self.assertEqual(result['work_class'], 'BOUNDED_SMALL')

    def test_history_feeds_the_trend(self):
        device = os.stat(self.root).st_dev
        rows = series(6, 3_600_000, device=device)
        self.write_history({'schema': 'capacity_history_v1.json', 'samples': rows})
        with self.statvfs():
            result = C.current_policy(self.root)
        self.assertEqual(result['history_read_status'], 'AVAILABLE')
        self.assertEqual(result['growth']['status'], 'CALIBRATED_HOURLY_MEDIAN')

    def test_a_failed_sample_is_unknown(self):
        self.write_history(None, raw=b'{')
        with mock.patch.object(C.os, 'statvfs', side_effect=OSError('no')):
            result = C.current_policy(self.root)
        self.assertEqual(result, {'pressure': 'UNKNOWN', 'admission_allowed': False,
                                  'blockers': ['filesystem_unknown'],
                                  'existing_state_and_returns_preserved': True, 'maintenance_required': True,
                                  'history_read_status': 'UNKNOWN_UNREADABLE_OR_INVALID'})

    def test_budget_is_checked(self):
        with self.statvfs(), self.assertRaises(ValueError):
            C.current_policy(self.root, pending_bytes=None)


class Record(Root):
    def stored(self):
        return json.loads(self.history.read_text())

    def test_first_sample_creates_the_history(self):
        with self.statvfs():
            result = C.record_observer_sample(str(self.root))
        document = self.stored()
        self.assertEqual(list(document), ['schema', 'samples'])
        self.assertEqual(document['schema'], 'capacity_history_v1.json')
        (sampled,) = document['samples']
        self.assertEqual(sampled['peak_used_bytes'], 50 * GIB)
        self.assertEqual(sampled['used_bytes'], 50 * GIB)
        self.assertTrue(self.history.read_bytes().endswith(b'}\n'))
        self.assertNotIn(b' ', self.history.read_bytes())
        self.assertEqual(result['sample'], sampled)
        self.assertEqual((result['pressure'], result['work_class']), ('OK', 'UNBOUNDED'))
        self.assertEqual(sorted(p.name for p in self.history.parent.iterdir()),
                         ['capacity_history_v1.json', 'capacity_history_v1.lock'])

    def test_same_hour_keeps_the_peak_and_the_latest_sample(self):
        with self.statvfs(free=50 * 2 ** 18, available=40 * 2 ** 18):
            C.record_observer_sample(self.root)
        self.clock.stop()
        with mock.patch.object(C.time, 'time', return_value=float(T0 + 600)), self.statvfs():
            result = C.record_observer_sample(self.root)
        self.clock.start()
        (sampled,) = self.stored()['samples']
        self.assertEqual((sampled['at'], sampled['used_bytes'], sampled['peak_used_bytes']),
                         (float(T0 + 600), 50 * GIB, 60 * GIB))
        self.assertEqual(result['sample'], sampled)
        with mock.patch.object(C.time, 'time', return_value=float(T0 + 900)), \
                self.statvfs(free=70 * 2 ** 18, available=60 * 2 ** 18):
            C.record_observer_sample(self.root)
        (sampled,) = self.stored()['samples']
        self.assertEqual((sampled['used_bytes'], sampled['peak_used_bytes']), (40 * GIB, 60 * GIB))
        with mock.patch.object(C.time, 'time', return_value=float(T0 + 3600)), self.statvfs():
            C.record_observer_sample(self.root)
        self.assertEqual([r['peak_used_bytes'] for r in self.stored()['samples']], [60 * GIB, 50 * GIB])

    def test_old_and_foreign_rows_are_dropped_and_the_week_is_kept(self):
        device = os.stat(self.root).st_dev
        keep = [row(at=T0 - 3600 * k, device=device) for k in range(167, 0, -1)]
        foreign = [row(at=T0 - 7200, device=device + 1), row(at=T0 - 3600, device=device, total=111 * GIB)]
        self.write_history({'schema': 'capacity_history_v1.json', 'samples': foreign})
        stale = [row(at=T0 - 168 * 3600, device=device)]
        self.write_history({'schema': 'capacity_history_v1.json', 'samples': stale + keep[1:]})
        with self.statvfs():
            C.record_observer_sample(self.root)
        samples = self.stored()['samples']
        self.assertEqual(len(samples), 167)
        self.assertEqual(samples[0]['at'], T0 - 166 * 3600)
        self.assertEqual(samples[-1]['at'], float(T0))
        self.write_history({'schema': 'capacity_history_v1.json', 'samples': foreign})
        with self.statvfs():
            C.record_observer_sample(self.root)
        self.assertEqual([r['at'] for r in self.stored()['samples']], [float(T0)])

    def test_the_week_bound_keeps_the_newest_168_hours(self):
        device = os.stat(self.root).st_dev
        future = [row(at=T0 + 3600 * k, device=device) for k in range(1, 168)]
        self.write_history({'schema': 'capacity_history_v1.json', 'samples': future})
        with self.statvfs():
            C.record_observer_sample(self.root)
        self.assertEqual([r['at'] for r in self.stored()['samples']], [float(T0)])
        past = [row(at=T0 - 3600 * k, device=device) for k in range(167, 0, -1)]
        self.write_history({'schema': 'capacity_history_v1.json', 'samples': past})
        self.clock.stop()
        with mock.patch.object(C.time, 'time', return_value=float(T0 - 1)), self.statvfs():
            C.record_observer_sample(self.root)
        self.clock.start()
        samples = self.stored()['samples']
        self.assertEqual(len(samples), 168)
        self.assertEqual((samples[0]['at'], samples[-1]['at']), (T0 - 167 * 3600, float(T0 - 1)))

    def test_a_full_week_trims_the_oldest_hour(self):
        device = os.stat(self.root).st_dev
        hours = {}
        for k in range(167, 0, -1):
            hours[k] = row(at=T0 - 3600 * k + 1700, device=device)
        self.write_history({'schema': 'capacity_history_v1.json', 'samples': list(hours.values())})
        with self.statvfs():
            C.record_observer_sample(self.root)
        self.assertEqual(len(self.stored()['samples']), 168)
        self.clock.stop()
        with mock.patch.object(C.time, 'time', return_value=float(T0 + 3600)), self.statvfs():
            C.record_observer_sample(self.root)
        self.clock.start()
        samples = self.stored()['samples']
        self.assertEqual(len(samples), 168)
        self.assertEqual(samples[0]['at'], T0 - 3600 * 166 + 1700)

    def test_a_stored_row_from_the_same_second_keeps_its_peak(self):
        device = os.stat(self.root).st_dev
        self.write_history({'schema': 'capacity_history_v1.json',
                            'samples': [row(at=float(T0), device=device, peak_used_bytes=70 * GIB)]})
        with self.statvfs():
            C.record_observer_sample(self.root)
        (sampled,) = self.stored()['samples']
        self.assertEqual(sampled['peak_used_bytes'], 70 * GIB)

    def test_a_history_of_exactly_the_byte_limit_is_written(self):
        with self.statvfs():
            C.record_observer_sample(self.root)
        size = self.history.stat().st_size
        self.history.unlink()
        with self.statvfs(), mock.patch.object(C, 'MAX_HISTORY_BYTES', size):
            C.record_observer_sample(self.root)
        self.assertEqual(self.history.stat().st_size, size)
        self.history.unlink()
        with self.statvfs(), mock.patch.object(C, 'MAX_HISTORY_BYTES', size - 1), self.assertRaises(ValueError):
            C.record_observer_sample(self.root)
        self.assertFalse(self.history.exists())

    def test_the_returned_policy_uses_the_new_history(self):
        device = os.stat(self.root).st_dev
        self.write_history({'schema': 'capacity_history_v1.json',
                            'samples': series(6, 3_600_000, device=device)})
        with self.statvfs():
            result = C.record_observer_sample(self.root)
        self.assertEqual(result['growth']['status'], 'CALIBRATED_HOURLY_MEDIAN')
        self.assertEqual(result['growth']['hour_intervals'], 6)

    def test_invalid_counters_write_nothing(self):
        with self.statvfs(files=0, favail=0), self.assertRaises(ValueError) as caught:
            C.record_observer_sample(self.root)
        self.assertEqual(str(caught.exception), 'invalid_sampler_counters')
        self.assertFalse((self.root / '14_ledgers').exists())

    def test_an_oversized_history_is_not_written(self):
        with self.statvfs(), mock.patch.object(C, 'MAX_HISTORY_BYTES', 100), \
                self.assertRaises(ValueError) as caught:
            C.record_observer_sample(self.root)
        self.assertEqual(str(caught.exception), 'sampler_size_bound')
        self.assertEqual([p.name for p in self.history.parent.iterdir()], ['capacity_history_v1.lock'])

    def test_a_second_observer_is_refused(self):
        self.history.parent.mkdir(parents=True)
        with open(self.history.with_suffix('.lock'), 'a') as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            with self.statvfs(), self.assertRaises(BlockingIOError):
                C.record_observer_sample(self.root)
        self.assertFalse(self.history.exists())

    def test_a_failed_replace_leaves_the_old_file_and_no_temporary(self):
        with self.statvfs():
            C.record_observer_sample(self.root)
        before = self.history.read_bytes()
        self.clock.stop()
        with mock.patch.object(C.time, 'time', return_value=float(T0 + 3600)), self.statvfs(), \
                mock.patch.object(C.os, 'replace', side_effect=OSError('disk')), self.assertRaises(OSError):
            C.record_observer_sample(self.root)
        self.clock.start()
        self.assertEqual(self.history.read_bytes(), before)
        self.assertEqual(sorted(p.name for p in self.history.parent.iterdir()),
                         ['capacity_history_v1.json', 'capacity_history_v1.lock'])

    def test_the_written_file_is_synced_before_it_replaces_the_history(self):
        calls = []
        real_fsync, real_replace = os.fsync, os.replace
        with self.statvfs(), \
                mock.patch.object(C.os, 'fsync', side_effect=lambda fd: (calls.append('fsync'), real_fsync(fd))), \
                mock.patch.object(C.os, 'replace', side_effect=lambda a, b: (calls.append(('replace', Path(a).name.startswith('.capacity-'), Path(b))), real_replace(a, b))):
            C.record_observer_sample(self.root)
        self.assertEqual(calls, ['fsync', ('replace', True, self.history)])


if __name__ == '__main__':
    unittest.main()
