"""A research node starts only from a small, exact node file and fixed windows.

The node file is one regular file of at most 8 KiB with no repeated field:
schema 1 names a Linux or macOS research node by plain id and absolute
paths; schema 2 is the frozen local macOS node with its input version and
optional container budget (at least 6 MiB of memory and some CPU). The
execution plan only describes what to start. An expression-B window keeps
its economic interval and adds one prior signal hour; its trades must
open and close inside the economic window. A generic analysis interval
must equal the verified request and packet clocks. Synthetic files only;
nothing is started, signed or traded.
"""
from datetime import datetime, timezone
from pathlib import Path
import copy
import json
import os
import sys
import tempfile
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
from producer import node_runtime_v1 as N

GIB = 1024 ** 3


def seconds(day):
    return int(datetime.strptime(day, '%Y%m%d').replace(tzinfo=timezone.utc).timestamp())


class NodeFile(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.dir = Path(directory.name)
        self.path = self.dir / 'node.json'
        self.v1 = dict(schema_version=1, node_id='mini-01', platform='linux', root='/opt/qf',
                       python='/usr/bin/python3', data_dir='/opt/qf/data')
        self.v2 = dict(self.v1, schema_version=2, platform='darwin', runtime_root='/runtime', input_version='e' * 64)

    def write(self, value, raw=None):
        self.path.write_bytes(json.dumps(value).encode() if raw is None else raw)
        return self.path

    def load(self, value, **kwargs):
        return N.load_node(self.write(value), **kwargs)

    def refused(self, why, value=None, raw=None, path=None, **kwargs):
        with self.assertRaises(ValueError) as caught:
            N.load_node(path or self.write(value, raw), **kwargs)
        self.assertEqual(str(caught.exception), why)

    def test_both_schemas_load(self):
        self.assertEqual(self.load(self.v1), self.v1)
        self.assertEqual(self.load(self.v2), self.v2)
        budget = dict(self.v2, container_resources=dict(memory_bytes=6 * 1024 ** 2, nano_cpus=1))
        self.assertEqual(self.load(budget), budget)
        self.assertEqual(self.load(dict(self.v1, platform='darwin')), dict(self.v1, platform='darwin'))

    def test_the_file_is_one_small_regular_file(self):
        padded = json.dumps(self.v1).encode()
        padded = padded[:-1] + b' ' * (8192 - len(padded)) + b'}'
        self.assertEqual(len(padded), 8192)
        self.assertEqual(N.load_node(self.write(None, padded)), self.v1)
        self.refused('node_config_regular_bound', raw=padded[:-1] + b' }')
        link = self.dir / 'link.json'
        os.symlink(self.write(self.v1), link)
        self.refused('node_config_regular_bound', path=link)
        self.refused('node_config_regular_bound', path=self.dir)
        self.refused('node_config_regular_bound', path=self.dir / 'missing.json')

    def test_a_repeated_field_is_refused(self):
        self.refused('duplicate_node_field', raw=b'{"schema_version":1,"schema_version":1}')

    def test_each_schema_has_exactly_its_fields(self):
        cases = [[1], dict(self.v1, schema_version=True), dict(self.v1, schema_version=1.0),
                 dict(self.v1, schema_version=3), dict(self.v1, schema_version='1'),
                 dict(self.v1, extra=1), {k: v for k, v in self.v1.items() if k != 'data_dir'},
                 dict(self.v1, runtime_root='/r', input_version='e' * 64),
                 dict(self.v1, container_resources=dict(memory_bytes=GIB, nano_cpus=1)),
                 {k: v for k, v in self.v2.items() if k != 'runtime_root'}, dict(self.v2, extra=1),
                 {k: v for k, v in self.v1.items() if k != 'schema_version'}]
        for value in cases:
            with self.subTest(value=value):
                self.refused('node_schema', value)

    def test_the_local_node_is_a_frozen_mac(self):
        for change in (dict(platform='linux'), dict(input_version='E' * 64), dict(input_version='e' * 63),
                       dict(input_version=None), dict(input_version='e' * 64 + '\n')):
            with self.subTest(change=change):
                self.refused('local_node_frozen_input', dict(self.v2, **change))

    def test_the_node_id_and_platform_are_plain(self):
        for change in (dict(node_id='a'), dict(node_id='a' * 65), dict(node_id='-ab'), dict(node_id='Mini'),
                       dict(node_id='mini_01'), dict(node_id=7), dict(platform='windows'), dict(platform='Linux')):
            with self.subTest(change=change):
                self.refused('node_identity_shape', dict(self.v1, **change))
        self.load(dict(self.v1, node_id='ab'))
        self.load(dict(self.v1, node_id='0' + 'a' * 63))

    def test_every_path_is_a_clean_absolute_path(self):
        fields = ('root', 'python', 'data_dir')
        for field in fields + ('runtime_root',):
            value = self.v2 if field == 'runtime_root' else self.v1
            for bad in ('', 7, None, '/' + 'a' * 1024, '/a\0b'):
                with self.subTest(field=field, bad=bad):
                    self.refused('node_path_type', dict(value, **{field: bad}))
            for bad in ('relative/path', '/opt/../etc', '/opt\\qf', '..'):
                with self.subTest(field=field, bad=bad):
                    self.refused('node_absolute_path', dict(value, **{field: bad}))
            self.load(dict(value, **{field: '/' + 'a' * 1023}))

    def test_a_required_host_must_match_the_platform(self):
        other = 'linux' if sys.platform == 'darwin' else 'darwin'
        self.refused('node_platform_not_this_host', dict(self.v1, platform=other), require_paths=True)


class HostPaths(NodeFile):
    def setUp(self):
        super().setUp()
        real = self.dir / 'real'
        root, data = real / 'qf', real / 'data'
        (root / 'config').mkdir(parents=True)
        data.mkdir()
        python = real / 'python3'
        python.write_bytes(b'')
        self.config = root / 'config/qfthin_bt.json'
        self.config.write_bytes(json.dumps({'datadir': str(data)}).encode())
        self.v1.update(platform='darwin' if sys.platform == 'darwin' else 'linux', root=str(root),
                       python=str(python), data_dir=str(data))

    def test_the_host_paths_are_physical(self):
        self.assertEqual(self.load(self.v1, require_paths=True), self.v1)
        os.symlink(self.dir / 'real', self.dir / 'linked')
        for field in ('root', 'python', 'data_dir'):
            with self.subTest(field=field):
                via_link = self.v1[field].replace('/real/', '/linked/')
                self.refused('node_physical_path', dict(self.v1, **{field: via_link}), require_paths=True)
        os.symlink(self.v1['python'], self.dir / 'python-link')
        self.refused('node_physical_path', dict(self.v1, python=str(self.dir / 'python-link')), require_paths=True)

    def test_python_is_a_file_and_the_folders_are_folders(self):
        self.refused('node_path_missing', dict(self.v1, python=self.v1['data_dir']), require_paths=True)
        self.refused('node_path_missing', dict(self.v1, data_dir=self.v1['python']), require_paths=True)
        self.refused('node_path_missing', dict(self.v1, root=self.v1['python']), require_paths=True)

    def test_the_research_config_is_bound_to_the_data_folder(self):
        self.config.write_bytes(json.dumps({'datadir': '/elsewhere'}).encode())
        self.refused('node_data_binding_not_overridden', self.v1, require_paths=True)
        raw = json.dumps({'datadir': self.v1['data_dir']}).encode()
        exact = raw[:-1] + b' ' * (50000 - len(raw)) + b'}'
        self.config.write_bytes(exact)
        self.load(self.v1, require_paths=True)
        self.config.write_bytes(exact[:-1] + b' }')
        self.refused('node_research_config', self.v1, require_paths=True)
        self.config.unlink()
        moved = self.dir / 'real/config.json'
        moved.write_bytes(raw)
        os.symlink(moved, self.config)
        self.refused('node_research_config', self.v1, require_paths=True)
        self.config.unlink()
        self.config.mkdir()
        self.refused('node_research_config', self.v1, require_paths=True)


class Resources(unittest.TestCase):
    def test_an_old_node_keeps_the_default_budget(self):
        self.assertEqual(N.container_resources({}), dict(memory_bytes=4 * GIB, nano_cpus=N.RESEARCH_CONTAINER_NANO_CPUS))
        self.assertEqual(N.RESEARCH_CONTAINER_NANO_CPUS, 14_000_000_000)

    def test_memory_and_cpu_are_bounded_integers(self):
        for value in (dict(memory_bytes=6 * 1024 ** 2, nano_cpus=1),
                      dict(memory_bytes=2 ** 63 - 1, nano_cpus=2 ** 63 - 1)):
            with self.subTest(value=value):
                self.assertEqual(N.container_resources(dict(container_resources=value)), value)
        for value in (dict(memory_bytes=6 * 1024 ** 2 - 1, nano_cpus=1), dict(memory_bytes=2 ** 63, nano_cpus=1),
                      dict(memory_bytes=GIB, nano_cpus=0), dict(memory_bytes=GIB, nano_cpus=2 ** 63),
                      dict(memory_bytes=True, nano_cpus=1), dict(memory_bytes=GIB, nano_cpus=True),
                      dict(memory_bytes=float(GIB), nano_cpus=1), dict(memory_bytes=GIB),
                      dict(memory_bytes=GIB, nano_cpus=1, swap=0), [GIB, 1], None):
            with self.subTest(value=value):
                with self.assertRaises(ValueError) as caught:
                    N.container_resources(dict(container_resources=value))
                self.assertEqual(str(caught.exception), 'container_resources')


class Plan(unittest.TestCase):
    def test_a_research_node_plan_names_its_loop_and_waits(self):
        node = dict(schema_version=1, node_id='mini-01', root='/opt/qf/', python='/usr/bin/python3',
                    data_dir='/data')
        plan = N.execution_plan(node)
        self.assertEqual(plan['argv'], ['/usr/bin/python3', '-B', '/opt/qf/producer/loop.py', '--root', '/opt/qf/',
                                        '--resident'])
        self.assertEqual(plan['environment'], {'QF_THIN_ROOT': '/opt/qf/', 'QF_THIN_PYTHON': '/usr/bin/python3'})
        self.assertEqual((plan['node_id'], plan['data_dir_required_in_frozen_config'], plan['execution'],
                          plan['required_producer_id'], plan['old_worker214_migrated'],
                          plan['accounts_or_private_keys_copied']),
                         ('mini-01', '/data', 'NOT_STARTED', 'research-01', False, False))

    def test_a_local_node_plan_stays_local_and_unsigned(self):
        node = dict(schema_version=2, root='/stage', runtime_root='/runtime', input_version='e' * 64)
        plan = N.execution_plan(node)
        self.assertEqual(set(plan), {'execution', 'required_entry', 'host_staging_root', 'container_runtime_root',
                                     'input_version', 'engine_profile', 'scope'})
        self.assertEqual((plan['execution'], plan['host_staging_root'], plan['container_runtime_root'],
                          plan['input_version'], plan['scope']),
                         ('NOT_STARTED', '/stage', '/runtime', 'e' * 64, 'SINGLE_LOCAL_UNSIGNED; NO_HUB_SIGN_UPLOAD_LIVE'))
        self.assertIs(plan['engine_profile'], N.LOCAL_ENGINE)


class ExpressionB(unittest.TestCase):
    def test_one_prior_signal_hour_is_added(self):
        start, end = seconds('20260101'), seconds('20260201')
        self.assertEqual(N._expression_b_window('20260101-20260201'), {
            'economic_interval': '20260101-20260201', 'execution_interval': '%d-%d' % (start - 3600, end),
            'start_ms': start * 1000, 'end_ms': end * 1000})
        self.assertEqual(N._expression_b_window('19700102-19700103')['execution_interval'], '82800-172800')

    def test_a_malformed_or_empty_window_is_refused(self):
        for interval in ('20260101-20260101', '20260201-20260101', '2026-01-01', '20260101-2026020',
                         '20261301-20261401', '20260230-20260301', '19700101-19700102', 20260101,
                         '20260101-20260201\n', ' 20260101-20260201'):
            with self.subTest(interval=interval):
                with self.assertRaises(ValueError) as caught:
                    N._expression_b_window(interval)
                self.assertEqual(str(caught.exception), 'expression_b_window_invalid')

    def test_trades_open_and_close_inside_the_economic_window(self):
        window = N._expression_b_window('20260101-20260201')
        first, last = window['start_ms'], window['end_ms'] - 1
        N._expression_b_check_trades([dict(open_timestamp=first, close_timestamp=first),
                                      dict(open_timestamp=first, close_timestamp=last)], window)
        N._expression_b_check_trades([], window)
        for trade in (dict(open_timestamp=first - 1, close_timestamp=first),
                      dict(open_timestamp=first, close_timestamp=last + 1),
                      dict(open_timestamp=first + 2, close_timestamp=first + 1),
                      dict(open_timestamp=True, close_timestamp=first + 1),
                      dict(open_timestamp=first, close_timestamp=float(last)),
                      dict(open_timestamp=first), dict(close_timestamp=last)):
            with self.subTest(trade=trade):
                with self.assertRaises(ValueError) as caught:
                    N._expression_b_check_trades([dict(open_timestamp=first, close_timestamp=first), trade], window)
                self.assertEqual(str(caught.exception), 'expression_b_trade_outside_economic_window')
        for trades, value in (((), window), ([], list(window.items())), (['trade'], window)):
            with self.subTest(trades=trades):
                with self.assertRaises(ValueError) as caught:
                    N._expression_b_check_trades(trades, value)
                self.assertEqual(str(caught.exception), 'expression_b_trade_window_invalid')


class GenericWindow(unittest.TestCase):
    def setUp(self):
        self.left, self.right = seconds('20260101'), seconds('20260201')

    def case(self, schema='qf.expression-research-source.v3', end=None):
        start = self.left - 3600 if schema.endswith('.v3') else self.left
        end = self.right * 1000 if end is None else end
        job = dict(timerange='20260101-20260201', analysis_execution_timerange='%d-%d' % (start, end // 1000))
        packet = dict(data_end_ms=end, rebalance_points=[dict(decision_candle_open_ms=start * 1000,
                                                               executable_open_ms=start * 1000 + 3600000)])
        return job, packet, schema

    def refused(self, why, job, packet, schema):
        with self.assertRaises(ValueError) as caught:
            N._generic_exact_window(job, packet, schema)
        self.assertEqual(str(caught.exception), why)

    def test_the_interval_is_the_verified_request_and_packet(self):
        for schema in ('qf.expression-research-source.v2', 'qf.expression-research-source.v3'):
            with self.subTest(schema=schema):
                job, packet, schema = self.case(schema)
                self.assertEqual(N._generic_exact_window(job, packet, schema), job['analysis_execution_timerange'])
        earliest = (self.right - 86400) * 1000 + 3600000
        job, packet, schema = self.case(end=earliest)
        self.assertEqual(N._generic_exact_window(job, packet, schema), '%d-%d' % (self.left - 3600, earliest // 1000))

    def test_only_the_v2_and_v3_sources(self):
        job, packet, _ = self.case()
        for schema in ('qf.expression-research-source.v1', 'qf.expression-research-source.v4', None):
            with self.subTest(schema=schema):
                self.refused('generic_exact_window_schema', job, packet, schema)

    def test_the_request_names_both_intervals(self):
        for change in (dict(timerange='2026-01-01'), dict(timerange=None), dict(timerange='20261301-20261401'),
                       dict(analysis_execution_timerange='1-x'), dict(analysis_execution_timerange=None),
                       dict(analysis_execution_timerange=' 1-2')):
            with self.subTest(change=change):
                job, packet, schema = self.case()
                job.update(change)
                self.refused('generic_exact_window_identity', job, packet, schema)

    def test_the_packet_has_its_first_rebalance(self):
        for points in ([], None, ['point'], {}):
            with self.subTest(points=points):
                job, packet, schema = self.case()
                packet['rebalance_points'] = points
                self.refused('generic_exact_window_packet', job, packet, schema)
        job, packet, schema = self.case()
        del packet['rebalance_points']
        self.refused('generic_exact_window_packet', job, packet, schema)

    def test_every_clock_must_agree(self):
        right = self.right * 1000
        edits = dict(
            end_text=lambda j, p: p.update(data_end_ms=str(right)),
            end_float=lambda j, p: p.update(data_end_ms=float(right)),
            end_off_hour=lambda j, p: p.update(data_end_ms=right - 1000),
            end_after=lambda j, p: p.update(data_end_ms=right + 3600000),
            end_a_day_early=lambda j, p: p.update(data_end_ms=(self.right - 86400) * 1000),
            decision=lambda j, p: p['rebalance_points'][0].update(decision_candle_open_ms=self.left * 1000),
            executable=lambda j, p: p['rebalance_points'][0].update(
                executable_open_ms=(self.left - 3600) * 1000 + 7200000),
            original=lambda j, p: j.update(analysis_execution_timerange='%d-%d' % (self.left - 3600,
                                                                                     self.right - 3600)))
        for name, edit in edits.items():
            with self.subTest(name):
                job, packet, schema = self.case()
                edit(job, packet)
                if name == 'end_off_hour' or name == 'end_a_day_early':
                    job['analysis_execution_timerange'] = '%d-%d' % (self.left - 3600, packet['data_end_ms'] // 1000)
                self.refused('generic_exact_window_changed', job, packet, schema)
        job, packet, schema = self.case('qf.expression-research-source.v2')
        packet['rebalance_points'][0]['decision_candle_open_ms'] = (self.left - 3600) * 1000
        self.refused('generic_exact_window_changed', job, packet, schema)

    def test_the_window_must_end_after_it_starts(self):
        start = self.left - 3600
        job = dict(timerange='20260101-20260101', analysis_execution_timerange='%d-%d' % (start, start))
        packet = dict(data_end_ms=start * 1000, rebalance_points=[dict(decision_candle_open_ms=start * 1000,
                                                                       executable_open_ms=start * 1000 + 3600000)])
        self.refused('generic_exact_window_changed', job, packet, 'qf.expression-research-source.v3')


if __name__ == '__main__':
    unittest.main()
