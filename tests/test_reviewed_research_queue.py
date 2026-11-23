"""Drive the original resident, input publisher, reservation and restart cursor."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'tests'), str(ROOT/'tools'), str(ROOT),
                str(ROOT/'core/producer'), str(ROOT/'producer')]
import build_research_queue as builder
import continuing_plan as C
import input_versions as I
import loop as L
import result_delivery as D
import supply_core as S
import test_r55_native_fresh_catalogue as fixtures


class ReviewedQueue(unittest.TestCase):
    def test_resident_takes_each_declared_arm_and_keeps_restart_identity(self):
        base = fixtures.FreshCatalogue('test_complete16_frozen_once_with_one_preheat_wait')
        base.setUp()
        self.addCleanup(base.doCleanups)
        root = base.root
        # The reused legacy fixture predates schema-2's full parent identity.
        prior = S.jobs(root)[-1]
        result_path = root/'items'/prior['item']/'result.json'
        prior_result = dict(S.load(result_path), candidate_hash=prior['candidate_hash'])
        S.atomic(result_path, prior_result)
        S.update_job(root, prior['candidate_hash'], result_sha256=S.file_hash(result_path))
        originals = S.jobs(root)
        slot = root / C.NODE_RESEARCH_PATH
        slot.parent.mkdir(exist_ok=True)
        raw = builder.build(ROOT/'producer/research_profiles')
        slot.write_bytes(raw)
        entries = C.research_queue(root)
        with self.assertRaisesRegex(ValueError,"requires_unsigned"):
            L.native_resident(root,signer=object(),opener=object())

        acquired = []
        jobs = []
        real_advance = I.advance

        def acquire(root, plan, python):
            # Only the external data download is replaced with closed synthetic bars.
            stage = I.stage_path(root, plan)/'futures'
            stage.mkdir(parents=True)
            left, right = [int(I.day(day).timestamp()*1000) for day in plan['download_timerange'].split('-')]
            for name in I.input_names(plan):
                funding = 'funding_rate' in name
                step = (8 if funding else 1) * 3600000
                rows = [[t, 0.0001] if funding else [t, 100., 101., 99., 100., 1.] for t in range(left,right,step)]
                (stage/name).write_bytes(S.canonical(rows)+b'\n')
            receipt = dict(status='EXITED',exit_code=0,resource_stop=None,engine_version='2026.10',
                           plan_id=plan['plan_id'],execution_id=plan['execution_id'],attempt=plan['attempt'],
                           closed_snapshot=I.freeze_closed_snapshot(root,plan))
            S.atomic(root/'state/input_download'/(plan['execution_id']+'.receipt.json'),receipt)
            acquired.append(plan['identity']['research_configuration']['sha256'])

        def advance(root, python):
            return real_advance(root, python, at=base.at, run=acquire)

        def run(root, job, python):
            jobs.append(job)
            if len(jobs) == 2:
                result = dict(item=job['item'], attempt_id=job['attempt_id'],
                              candidate_hash=job['candidate_hash'], research_status='LOCAL_UNSIGNED_COMPLETE',
                              runs=[{'metrics':{'trades':0, 'Absolute profit':0.}}])
                path = root/'items'/job['item']/'result.json'
                S.atomic(path,result)
                S.update_job(root,job['candidate_hash'],status='LOCAL_RESULT_READY',result_sha256=S.file_hash(path))
            else:
                # Hold the reservation across another poll to exercise restart.
                S.update_job(root,job['candidate_hash'],status='RECONCILE_REQUIRED')

        with patch.object(I, 'advance', side_effect=advance), \
             patch.object(I, '_download_admission', return_value={'ok':True}), \
             patch.object(D, '_capacity', return_value={}), patch.object(D, '_budget'), \
             patch.object(L, '_local_runtime'):
            for entry in entries:
                self.assertEqual(L._native_after_registered(root,None,sys.executable,run),'PROGRESS')
                self.assertEqual(jobs[-1]['research_config_sha256'],entry['sha256'])
                self.assertEqual(I.current(root)['research_configuration'],entry['value'])
                self.assertEqual(slot.read_bytes(),raw)
                if len(jobs) > 1:
                    self.assertEqual(jobs[-1]["research_decision"]["parent_item"],jobs[-2]["item"])
                if len(jobs) == 1:
                    reordered = json.loads(raw)
                    reordered['profiles'][0:2] = reversed(reordered['profiles'][0:2])
                    slot.write_bytes(S.canonical(reordered))
                    with self.assertRaisesRegex(ValueError,'reviewed_profile_order_changed'):
                        I.make_native_plan(root)
                    slot.write_bytes(raw)
                if S.jobs(root)[-1]['status'] == 'RECONCILE_REQUIRED':
                    self.assertEqual(L._native_after_registered(root,None,sys.executable,run),
                                     'WAIT_NATIVE_NEW_FROZEN_INPUT')
                    self.assertEqual(acquired[-1], entry['sha256'])
                    # Known failure settles this research without claiming a return.
                    S.update_job(root,jobs[-1]['candidate_hash'], status='FAILED')
                self.assertTrue(all((root/'freeze/research_configs'/(item['sha256']+'.json')).is_file()
                                    for item in entries))
            for _ in range(2):  # no in-memory cursor; simulate the next/restarted poll
                self.assertEqual(L._native_after_registered(root,None,sys.executable,run),
                                 'WAIT_PREREGISTERED_RESEARCH_WINDOWS_EXHAUSTED')
        self.assertEqual(acquired,[entry['sha256'] for entry in entries])
        self.assertEqual(len({job['research_question_sha256'] for job in jobs}),4)
        self.assertEqual(S.jobs(root)[:len(originals)], originals)
        broken = json.loads(raw)
        broken['profiles'][0]['value']['fee_per_side'] = .001
        slot.write_text(json.dumps(broken))
        with self.assertRaisesRegex(ValueError,'changed_or_repeated'):
            C.next_node_research(root,None)
