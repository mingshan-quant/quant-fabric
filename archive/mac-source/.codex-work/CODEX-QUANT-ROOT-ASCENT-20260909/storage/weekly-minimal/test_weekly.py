#!/usr/bin/env python3
import argparse
import ast
from contextlib import nullcontext
import io
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
tree = ast.parse((HERE / 'maintenance_retention_v2.py').read_text())
selected = ast.Module(body=[n for n in tree.body if isinstance(n, ast.FunctionDef)
                           and n.name in ('disk_state', 'main')], type_ignores=[])


class WeeklyTests(unittest.TestCase):
    def env(self, used=50, available=50, inodes=1000000, free_inodes=900000):
        gib = 1024**3
        fs = types.SimpleNamespace(f_blocks=used+available+5, f_bfree=available+5,
                                   f_bavail=available, f_frsize=gib, f_files=inodes, f_favail=free_inodes)
        env = {'Any': object, 'os': types.SimpleNamespace(statvfs=lambda _: fs),
               'time': types.SimpleNamespace(time=lambda: 1000), 'ROOT': HERE}
        exec(compile(selected, '<reviewed-weekly-functions>', 'exec'), env)
        return env

    def test_thresholds_inclusive(self):
        for used, expected in ((84, 'NORMAL'), (85, 'WARNING'), (89, 'WARNING'), (90, 'CRITICAL')):
            self.assertEqual(self.env(used, 100-used)['disk_state']()['pressure'], expected)

    def test_reserved_blocks_not_available(self):
        s = self.env(85, 15)['disk_state']()
        self.assertEqual(s['usage_percent'], 85)
        self.assertEqual(s['reserved_bytes'], 5*1024**3)

    def test_bytes_inode_reserves_and_unknowns(self):
        self.assertEqual(self.env(used=20, available=4)['disk_state']()['pressure'], 'CRITICAL')
        self.assertEqual(self.env(free_inodes=150000)['disk_state']()['pressure'], 'WARNING')
        self.assertEqual(self.env(free_inodes=100000)['disk_state']()['pressure'], 'CRITICAL')
        self.assertEqual(self.env(inodes=0, free_inodes=0)['disk_state']()['pressure'], 'CRITICAL')
        self.assertEqual(self.env()['disk_state']()['growth_peak_and_pending_reservation_status'],
                         'UNKNOWN_NOT_ALLOCATION_ADMISSION')

    def invoke(self, arguments):
        import json
        env = self.env()
        reports, actions = [], []
        with tempfile.TemporaryDirectory(dir=HERE) as temp:
            env.update({'argparse': argparse, 'TASK_ID': 'fixture', 'BACKUP': Path(temp)/'backup',
                        'ACTIVE_HERMES_LINK': Path(temp)/'absent', 'utc_now': lambda: 'fixture',
                        'mutation_lock': lambda _: nullcontext('fixture-lock'),
                        'write_report': lambda p: reports.append(p) or Path(temp)/'receipt',
                        'sha256_file': lambda _: 'fixture', 'json': json,
                        'target_paths': lambda: ['fixture'],
                        'prepare_target': lambda x: actions.append('prepare') or x,
                        'execute_prepared': lambda x: actions.append('execute') or x,
                        'recurring_actions': lambda: actions.append('recurring_plan') or [],
                        'execute_recurring': lambda x: actions.append('recurring_execute') or x})
            with patch.object(sys, 'argv', ['weekly']+arguments), patch('sys.stdout', new=io.StringIO()):
                self.assertEqual(env['main'](), 0)
        return reports[0], actions

    def test_noargs_and_explicit_audit_never_mutate(self):
        for args in ([], ['--mode', 'audit']):
            report, actions = self.invoke(args)
            self.assertEqual(report['mode'], 'audit')
            self.assertEqual(actions, [])

    def test_original_modes_preserved(self):
        for mode, expected in (('dry-run', ['prepare']), ('execute', ['prepare', 'execute']),
                               ('recurring', ['recurring_plan', 'recurring_execute'])):
            self.assertEqual(self.invoke(['--mode', mode])[1], expected)

    def test_no_unrelated_function_changes(self):
        old = ast.parse((HERE.parent/'maintenance_retention_v2.live.py').read_text())
        def rest(t):
            return [ast.dump(n) for n in t.body if not (isinstance(n, ast.FunctionDef)
                                                       and n.name in ('disk_state', 'main'))]
        self.assertEqual(rest(old), rest(tree))


if __name__ == '__main__':
    unittest.main(verbosity=2)
