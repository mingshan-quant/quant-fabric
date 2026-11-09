"""Current-day originals to real signing/intake; synthetic engine, no trading."""
import copy
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import zipfile

from tests import test_r55_native_h9_packaging as F


class CurrentTestPackaging(unittest.TestCase):
    def setUp(self):
        self.f = F.ConfiguredPackaging('runTest')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.root = self.f.root
        self.f.market_context = lambda root,version: dict(self.f.base_context(root,version),
            public_market_metadata_sha256='b'*64)
        state = F.S.state_locked(self.root)
        state['native_test']['configured_candidate'] = {'state':'PACKAGED','package_id':'old',
            'package_sha256':'0'*64,'item':'0','attempt_id':'0'*64,'candidate_hash':'0'*64}
        F.S.save_state(self.root,state)
        F.S.atomic(self.root/'outbox/old.queued',{'status':'VERIFIED'})
        delivery = F.S.load(self.root/'freeze/result_delivery.json')
        self.f.trade_count = 20
        # Upgrade a real committed configured parent, instead of changing the
        # inherited fixture's unrelated D24 pointer to mimic a new installation.
        with self.f.scope():
            self.assertEqual(F.Node._inside_worker(self.root,self.f.job['item']),0)
            F.L.finish_research(self.root,self.f.job,0)
            value=copy.deepcopy(self.f.config)
            value.update(schema_version=2,training_clock='EXPANDING_CLOSED_UTC_DAY',
                training_interval='20250101-20260101',reserved_intervals=['20260102-20260116'])
            self.f.original.at=F.configured_fixture.I.datetime.now(F.configured_fixture.I.timezone.utc)
            version=self.publish(value);self.f.config=value;self.f.version=version
            self.reserve(version)
        with self.f.scope():
            self.assertEqual(F.Node._inside_worker(self.root,self.f.job['item']),0)
            F.L.finish_research(self.root,self.f.job,0)
        F.S.atomic(self.root/'freeze/result_delivery.json',dict(delivery,ranked_test_pool_enabled=True))
        self.path = self.f.item/'result.json'
        self.raw = self.path.read_bytes()
        self.assertNotIn('configured_test_profile',json.loads(self.raw))

    def reserve(self,version):
        for _ in range(3):
            F.R.preregister_fresh(self.root,version)
            job=F.L._local_reserve(self.root,F.R)
            if job['research_pair']=='ETH/USDT:USDT':break
            F.S.update_job(self.root,job['candidate_hash'],status='FAILED')
        self.assertEqual(job['research_pair'],'ETH/USDT:USDT')
        F.S.update_job(self.root,job['candidate_hash'],status='RESEARCHING')
        self.f.job=next(j for j in F.S.jobs(self.root)if j['item']==job['item'])
        self.f.plan=F.R.frozen_job_plan(self.root,F.S.state_locked(self.root),self.f.job)
        self.f.context=F.R.C.research_pair(self.f.market_context(self.root,version),'ETH/USDT:USDT')
        self.f.execution=dict(self.f.execution,context=self.f.context,plan=self.f.plan)
        self.f.item=self.root/'items'/self.f.job['item'];self.f.item.mkdir(exist_ok=True)

    def publish(self,config):
        I = F.configured_fixture.I
        F.S.atomic(self.root/'config/node_research.json',config)
        plan = I.make_native_plan(self.root,self.f.original.at)
        folder = I.stage_path(self.root,plan)/'futures';folder.mkdir(parents=True)
        left,right=[int(I.day(v).timestamp()*1000)for v in plan['download_timerange'].split('-')]
        for name in I.input_names(plan):
            step=8*3600000 if 'funding_rate'in name else 3600000
            rows=[[t,.0001]if 'funding_rate'in name else[t,100.,101.,99.,100.,1.]
                for t in range(left,right,step)]
            (folder/name).write_bytes(F.S.canonical(rows)+b'\n')
        receipt = dict(status='EXITED',exit_code=0,resource_stop=None,engine_version='2026.10',
            plan_id=plan['plan_id'],execution_id=plan['execution_id'],attempt=1,
            closed_snapshot=I.freeze_closed_snapshot(self.root,plan))
        return I.publish(self.root,plan,receipt)

    def test_current_day_small_sample_reaches_unique_TEST_package_without_rewriting(self):
        with self.f.scope():
            selected = F.Gate.select_pending_configured_test(self.root)
            self.assertEqual(selected['item'],self.f.job['item'])
            row = F.P.package(self.root,self.f.job['item'],self.f.job['param_id'],signer=self.f.signer)
            self.assertEqual(F.P.package(self.root,self.f.job['item'],self.f.job['param_id'],
                signer=self.f.signer),row)
            self.assertIsNone(F.Gate.select_pending_configured_test(self.root))
        self.assertEqual(self.f.signer.calls,1)
        self.assertEqual(self.path.read_bytes(),self.raw)
        with zipfile.ZipFile(row['zip'])as z:
            evidence=json.loads(z.read('evidence.json'));manifest=json.loads(z.read('manifest.json'))
        self.assertTrue(manifest['test']);self.assertEqual(evidence['decision'],'TEST')
        self.assertEqual(evidence['economic_evidence'],'INSUFFICIENT')
        self.assertEqual(evidence['formal_qualification'],'NOT_EVALUATED')
        self.assertEqual((evidence['lookahead'],evidence['recursive']),('UNKNOWN','UNKNOWN'))
        hub = F.Intake((self.root/'inert-current-day-intake').resolve())
        with hub.connect()as c:
            c.execute('INSERT INTO producers VALUES(?,?,?)',('research-01',self.f.pub,'inert'))
        raw=Path(row['zip']).read_bytes();first=hub.package(raw);again=hub.package(raw)
        self.assertEqual(first['receipt_id'],again['receipt_id']);self.assertTrue(again['duplicate'])
        with hub.connect()as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM packages').fetchone()[0],1)
        # Exercise the real upload reader too: direct Intake alone would miss
        # its legacy profile requirement on an unmarked schema2 original.
        import refresh_hub_status as IO
        from test_r55_feedback_native_mini import Response
        outer=self
        class Endpoint:
            def open(self,request,timeout=20):
                outer.assertEqual(request.data,raw)
                return Response(F.P.C.canonical_bytes(hub.package(request.data)))
        with self.f.scope():
            self.assertEqual(len(IO._native_package_rows(self.root)),1)
            delivery=F.S.load(self.root/'freeze/result_delivery.json')
            F.S.atomic(self.root/'freeze/result_delivery.json',dict(delivery,ranked_test_pool_enabled=False))
            self.assertEqual(len(IO._native_package_rows(self.root)),1)
            self.assertEqual(IO.native_upload_h9_package(self.root,opener_factory=Endpoint)['state'],'VERIFIED')
        self.assertEqual(self.path.read_bytes(),self.raw)

    def test_catalogue_expansion_reuses_an_original_economic_question(self):
        config=copy.deepcopy(self.f.config)
        config['coordinates'].append(['trend','P99',17,73,'0.019','-0.031'])
        with self.f.scope():
            self.publish(config)
            self.assertNotEqual(F.S.file_hash(self.root/'config/node_research.json'),
                self.f.job['research_config_sha256'])
            self.assertEqual(F.Gate.select_pending_configured_test(self.root)['item'],self.f.job['item'])
            F.P.package(self.root,self.f.job['item'],self.f.job['param_id'],signer=self.f.signer)
        self.assertEqual(self.path.read_bytes(),self.raw)

    def test_new_costs_cannot_adopt_the_old_study(self):
        config=copy.deepcopy(self.f.config);config['fee_per_side']*=2
        with self.f.scope():
            self.publish(config)
            self.assertIsNone(F.Gate.select_pending_configured_test(self.root))
        self.assertEqual(self.f.signer.calls,0);self.assertEqual(self.path.read_bytes(),self.raw)

    def test_unselected_original_rejects_before_signing(self):
        with self.f.scope(),self.assertRaisesRegex(ValueError,'original_job'):
            F.P.package(self.root,self.f.job['item'],self.f.job['param_id'],signer=self.f.signer)
        self.assertEqual(self.f.signer.calls,0);self.assertFalse((self.root/'packages').exists())

    def test_packaged_winner_does_not_emit_a_runner_up(self):
        with self.f.scope():
            F.Gate.select_pending_configured_test(self.root)
            F.P.package(self.root,self.f.job['item'],self.f.job['param_id'],signer=self.f.signer)
            self.reserve(self.f.version)
        self.f.trade_count=19
        with self.f.scope():
            self.assertEqual(F.Node._inside_worker(self.root,self.f.job['item']),0)
            F.L.finish_research(self.root,self.f.job,0)
            self.assertIsNone(F.Gate.select_pending_configured_test(self.root))
        self.assertEqual(self.f.signer.calls,1);self.assertEqual(self.path.read_bytes(),self.raw)


if __name__=='__main__':unittest.main()
