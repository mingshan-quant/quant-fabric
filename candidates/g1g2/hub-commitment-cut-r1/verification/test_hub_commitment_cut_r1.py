"""No Hub/Windows/app imports; actual pure projection negatives only."""
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).absolute().parents[1]
PATH = ROOT/'candidate/runtime/qf_d_hub_commitment_cut_v1.py'
spec = importlib.util.spec_from_file_location('cut', PATH)
cut = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cut)


class Cases(unittest.TestCase):
    def setUp(self):
        self.node = dict(canonical_authoritative=True, credential_scope='node_bound',
            runtime_instance_id='new', runtime_source_hash='a'*64,
            timestamp='2026-10-12T00:00:00+00:00')
        self.states = {'t': dict(task_id='t', task_type='backtest', status='running',
            target_node='local-01', claimed_by='local-01', worker_generation='old',
            claim_id='claim', params={'secret_unrelated':'NEVER_EXPORT',
                'D_storage_request':dict(persistent_growth_bound_bytes=17,peak_bound_bytes=29)})}

    def call(self, **kw):
        return cut.project(self.states, self.node, node_id='local-01', generation='new',
            worker_source_sha256='a'*64, reader_source_sha256='b'*64,
            checked_at='2026-10-12T00:00:01+00:00', **kw)

    def test_prior_generation_retained_no_release(self):
        value=self.call(); self.assertEqual(value['rows'][0]['worker_generation'],'old')
        self.assertEqual(value['rows'][0]['peak_bound_bytes'],29)
        self.assertFalse(value['rows'][0]['local_started_or_UNKNOWN_released'])

    def test_missing_bound_unknown(self):
        self.states['t']['params'].pop('D_storage_request')
        value=self.call(); self.assertEqual(value['unknown_bound_task_ids'],['t'])
        self.assertIsNone(value['rows'][0]['peak_bound_bytes'])

    def test_bool_bound_rejected_as_quantity(self):
        self.states['t']['params']['D_storage_request']['persistent_growth_bound_bytes']=True
        self.assertFalse(self.call()['all_canonical_bounds_known'])

    def test_below_growth_peak_unknown(self):
        self.states['t']['params']['D_storage_request']['peak_bound_bytes']=0
        self.assertIsNone(self.call()['rows'][0]['persistent_growth_bound_bytes'])

    def test_secret_not_exported(self):
        self.assertNotIn('NEVER_EXPORT',cut.encoded(self.call()).decode())

    def test_no_global_pending_inference(self):
        value=self.call(); self.assertTrue(value['all_canonical_bounds_known'])
        self.assertIsNone(value['external_pending_growth_bytes'])
        self.assertFalse(value['full_external_pending_coverage'])

    def test_unassigned_included(self):
        self.states['t'].update(target_node=None,claimed_by=None)
        self.assertEqual(len(self.call()['rows']),1)

    def test_missing_retained_not_empty_complete(self):
        value=self.call(retained_task_ids=['missing'])
        self.assertFalse(value['canonical_domain_complete'])
        self.assertEqual(value['missing_or_foreign_retained_task_ids'],['missing'])

    def test_foreign_retained_not_local(self):
        self.states['t'].update(target_node='local-02',claimed_by='local-02')
        value=self.call(retained_task_ids=['t'])
        self.assertFalse(value['canonical_domain_complete']); self.assertEqual(value['rows'],[])

    def test_terminal_retained_does_not_refund(self):
        self.states['t']['status']='failed'
        value=self.call(retained_task_ids=['t'])
        self.assertTrue(value['rows'][0]['canonical_terminal'])
        self.assertFalse(value['local_charge_released'])

    def test_terminal_retained_missing_bound_stays_unknown(self):
        self.states['t']['status']='failed'
        self.states['t']['params'].pop('D_storage_request')
        value=self.call(retained_task_ids=['t'])
        self.assertEqual(value['unknown_bound_task_ids'],['t'])
        self.assertFalse(value['all_canonical_bounds_known'])

    def test_generation_drift_refuses(self):
        self.node['runtime_instance_id']='other'
        with self.assertRaisesRegex(ValueError,'ACTUAL_GENERATION'): self.call()

    def test_stale_heartbeat_refuses(self):
        self.node['timestamp']='2026-10-11T00:00:00+00:00'
        with self.assertRaisesRegex(ValueError,'HEARTBEAT_AGE'): self.call()

    def test_row_bound_not_truncation(self):
        template=self.states['t']
        self.states={str(i):dict(deepcopy(template),task_id=str(i)) for i in range(257)}
        with self.assertRaisesRegex(ValueError,'ROW_BOUND_NO_TRUNCATION'): self.call()

    def test_snapshot_digest_covers_original_secret_without_export(self):
        value=self.call()
        self.assertEqual(value['canonical_snapshot_sha256'],
            hashlib.sha256(cut.encoded(self.states)).hexdigest())


if __name__=='__main__': unittest.main()
