import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

H = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('custody', H/'worker-v111/qf_worker_host_observability.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class CustodyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.paths = [self.root/n for n in ('work', 'logs', 'outbox', 'evidence', 'exports')]
        for p in self.paths: p.mkdir()
        for n in ('results', 'evidence'): (self.paths[2]/n).mkdir()
        self.run = self.paths[4]/'quant_fabric_structured'/m.CLAIM_CUSTODY_TARGET
        self.run.mkdir(parents=True)
        self.contract = {'schema': m.CLAIM_CUSTODY_SCHEMA, 'task_id': m.CLAIM_CUSTODY_TARGET,
                         'claim_id': m.CLAIM_CUSTODY_CLAIM}
        (self.paths[0]/'active_task_state.json').write_text(json.dumps({
            'task_id': m.CLAIM_CUSTODY_TARGET, 'phase': 'COMMITTING', 'lease_token': 'private-fixture'}))
        (self.paths[0]/'runtime_identity.json').write_text('{}')

    def collect(self):
        with patch.object(m.subprocess, 'run', side_effect=AssertionError('process_forbidden')):
            return m.collect_claim_custody(self.contract, 'local-01', *self.paths)

    def test_scope_before_io(self):
        self.contract['task_id'] = '../escape'
        with patch.object(Path, 'open', side_effect=AssertionError('read_before_scope')):
            with self.assertRaisesRegex(ValueError, 'scope_mismatch'): self.collect()

    def test_readonly_and_secret_filter(self):
        log = self.paths[1]/'worker_local-01.log'
        log.write_text('2026-09-11 00:15:44 Task claimed '+m.CLAIM_CUSTODY_TARGET+
                       '\n2026-09-11 00:15:45 lease_token=private-fixture\n')
        before = {str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        r = self.collect()
        self.assertNotIn('private-fixture', json.dumps(r))
        self.assertIn('Task claimed', json.dumps(r))
        self.assertEqual(before, {str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_original_export_inventory_not_config_body(self):
        (self.run/'backtest.zip').write_bytes(b'opaque-original-never-executed')
        (self.run/'config.json').write_text('{"secret":"never_return"}')
        r = self.collect()
        self.assertNotIn('never_return', json.dumps(r))
        self.assertTrue(any(x['name']=='backtest.zip' for x in r['rows']))

    def test_non_target_not_read(self):
        (self.paths[3]/'protected-other.json').write_text('SECRET_OTHER')
        self.assertNotIn('protected-other', json.dumps(self.collect()))

    def test_symlink_is_gap_not_read(self):
        (self.run/'escape.json').symlink_to(self.paths[0]/'active_task_state.json')
        self.assertIn('NON_REGULAR_OR_REPARSE', json.dumps(self.collect()))

    def test_denial_is_gap(self):
        with patch.object(Path, 'open', side_effect=PermissionError('private-detail')):
            r = self.collect()
        self.assertFalse(r['scope_complete'])
        self.assertNotIn('private-detail', json.dumps(r))

    def test_replay_stable_no_result_duplication(self):
        a,b = self.collect(),self.collect()
        a.pop('observed_at'); b.pop('observed_at')
        self.assertEqual(a,b)

    def test_corrupt_gzip_and_large_file_fail_bounded(self):
        (self.paths[1]/'worker_local-01.log.1.gz').write_bytes(b'not-gzip')
        with (self.run/'large.zip').open('wb') as f: f.truncate(33*1024*1024)
        r = self.collect()
        self.assertIn('BYTE_BOUND',json.dumps(r))
        self.assertIn('INVALID_GZIP',json.dumps(r))

    def test_wrong_node(self):
        with self.assertRaises(ValueError):
            m.collect_claim_custody(self.contract, 'local-02', *self.paths)

    def test_real_worker_iso_formatter_time_is_consumed(self):
        (self.paths[1]/'worker_local-01.log').write_text(
            '2026-09-11T00:15:43 [WARNING] transient claim response timeout\n')
        report = self.collect()
        self.assertIn('transient claim response timeout', json.dumps(report))
        self.assertIn('2026-09-11T00:15:43', json.dumps(report))


if __name__ == '__main__': unittest.main(verbosity=2)
