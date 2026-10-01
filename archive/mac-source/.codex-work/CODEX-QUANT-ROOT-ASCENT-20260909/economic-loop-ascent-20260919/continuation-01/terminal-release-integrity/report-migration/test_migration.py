"""Real producer/renderer with local fixture IO; no Hub, model or channel calls."""
import copy
from contextlib import ExitStack
import functools
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

D=Path(__file__).resolve().parent

def load(path,name):
    s=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

migration=load(D/'package/migrate_report.py','_migration_under_test')

class Sender:
    destination_identity='f'*64
    def __init__(self,mod):self.mod=mod;self.preflights=[];self.sends=0
    def preflight(self,raw):
        self.preflights.append(raw)
        return self.mod._single_body_guard(raw,raw.decode(),4000)
    def __call__(self,*args):
        self.sends+=1
        raise AssertionError('NO_CHANNEL_CALL_ALLOWED')

class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=D,prefix='fixture-')
        self.root=Path(self.temp.name)/'root'
        shutil.copytree(D/'fixture',self.root)
        self.plan=json.loads((D/'package/plan.json').read_bytes())
        self.stack=ExitStack()
        snapshot=load(self.root/'10_scripts/reporting_snapshot.py','_fixture_snapshot')
        self.stack.enter_context(patch.dict(sys.modules,{'reporting_snapshot':snapshot}))
        dimensions=load(self.root/'10_scripts/reporting_dimensions.py','_fixture_dimensions')
        self.stack.enter_context(patch.dict(sys.modules,{'reporting_dimensions':dimensions}))
        self.mod=load(self.root/'10_scripts/operating_report.py','_fixture_current_renderer')
        self.old=load(D/'package/frozen-old-operating-report.py','_fixture_old_renderer')
        self.folder=self.mod.directory(self.root,self.mod.stamp(migration.END))
        self.before={name:(self.folder/name).read_bytes() for name in ['current.json','seal.json','revisions/0001.json','revisions/0001.md']}
        original=json.loads(self.before['revisions/0001.json'])
        self.snapshot=copy.deepcopy(original)
        self.snapshot['events']=self.snapshot.pop('changes')+self.snapshot.pop('corrections')
        self.snapshot['separations']={'status':'READ','buckets':{'research_run_non_economic':1},
            'items':[],'needs_acceptance_count':1,'nonterminal_receipt_count':3,
            'nonterminal_receipts':[],'test_fixture':True}
        self.snapshot['source_watermarks']['canonical']['status']='READ'
        def collector(root,*,window_end,observed_at):
            value=copy.deepcopy(self.snapshot)
            value['source_observed_at']=self.mod.iso(observed_at)
            return value
        self.mod.collect_snapshot=collector
        self.mod.generate=functools.partial(self.mod.generate,collector=collector)
        self.sender=Sender(self.mod)
        self.original_hooks=(self.mod.read_ready,self.mod.locked,self.mod.render_markdown)

    def tearDown(self):
        self.stack.close();self.temp.cleanup()

    def run_migration(self,apply=True):
        return migration.migrate(self.root,D/'package',self.plan,self.mod,self.old,self.sender,apply=apply)

    def preserved(self):
        for name in ['seal.json','revisions/0001.json','revisions/0001.md']:
            self.assertEqual((self.folder/name).read_bytes(),self.before[name])
        self.assertEqual((self.mod.read_ready,self.mod.locked,self.mod.render_markdown),self.original_hooks)
        self.assertEqual(self.sender.sends,0)

    def test_actual_old_pair_4338_cannot_pass_current_renderer(self):
        self.assertEqual(len(self.before['revisions/0001.md'].decode()),4338)
        self.assertIsNone(self.mod.read_ready(self.folder,self.mod.stamp(migration.END)))
        self.assertIsNotNone(self.old.read_ready(self.folder,self.mod.stamp(migration.END)))

    def test_append_002_explicit_supersede_no_history_or_global_reader_mutation(self):
        proof=self.run_migration()
        self.assertEqual(proof['status'],'APPENDED_REVISION_TWO_NOT_SENT')
        self.assertEqual(proof['supersedes_revision'],1)
        self.assertGreater(proof['fallback_uses'],0)
        self.assertLessEqual(proof['characters'],3900)
        ready=self.mod.read_ready(self.folder,self.mod.stamp(migration.END))
        self.assertEqual(ready[0]['revision'],2)
        self.assertEqual(ready[0]['separations']['status'],'READ')
        self.assertTrue(self.sender.preflights)
        self.preserved()

    def test_preview_fresh_body_no_report_write_or_send(self):
        proof=self.run_migration(False)
        self.assertEqual(proof['status'],'PREVIEW_ONLY_NO_REPORT_WRITE')
        self.assertEqual(set(p.name for p in (self.folder/'revisions').iterdir()),{'0001.json','0001.md'})
        self.assertEqual((self.folder/'current.json').read_bytes(),self.before['current.json'])
        self.preserved()

    def test_replay_does_not_generate_003(self):
        first=self.run_migration();second=self.run_migration()
        self.assertEqual(second['status'],'REVISION_TWO_ALREADY_VALID_NO_REGEN')
        self.assertEqual(first['pointer_sha256'],second['pointer_sha256'])
        self.assertFalse((self.folder/'revisions/0003.json').exists())
        self.preserved()

    def test_mutated_original_json_rejected_before_publication(self):
        (self.folder/'revisions/0001.json').write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError,'SUBJECT_HASH'):self.run_migration()
        self.assertFalse((self.folder/'revisions/0002.json').exists())

    def test_mutated_markdown_not_rescued_by_historical_fallback(self):
        (self.folder/'revisions/0001.md').write_bytes(b'wrong')
        with self.assertRaisesRegex(ValueError,'SUBJECT_HASH'):self.run_migration()

    def test_mutated_seal_rejected(self):
        (self.folder/'seal.json').write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError,'SUBJECT_HASH'):self.run_migration()

    def test_foreign_pointer_rejected(self):
        (self.folder/'current.json').write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError,'SUBJECT_HASH'):self.run_migration()

    def test_wrong_old_renderer_even_rebound_bytes_cannot_validate_md(self):
        self.old.render_markdown=lambda report:'not the old renderer'
        with self.assertRaisesRegex(ValueError,'EXACT_PAIR'):self.run_migration()

    def test_partial_002_never_overwritten_or_promoted_to_003(self):
        p=self.folder/'revisions/0002.json';p.write_bytes(b'partial-fixture')
        with self.assertRaisesRegex(ValueError,'PARTIAL_OR_FOREIGN'):self.run_migration()
        self.assertEqual(p.read_bytes(),b'partial-fixture')
        self.assertFalse((self.folder/'revisions/0003.json').exists())

    def test_initial_send_intent_blocks_before_generate(self):
        (self.folder/'delivery.json').write_text('{"status":"ATTEMPTING"}')
        with self.assertRaisesRegex(ValueError,'SEND_MARKER'):self.run_migration()
        self.assertFalse((self.folder/'revisions/0002.json').exists())

    def test_orphan_message_is_uncertain_not_absence(self):
        (self.folder/'delivery_message.md').write_text('fixture')
        with self.assertRaisesRegex(ValueError,'SEND_MARKER'):self.run_migration()

    def test_correction_send_intent_blocks(self):
        p=self.folder/'revision_delivery/0002/intent.json';p.parent.mkdir(parents=True);p.write_text('{}')
        with self.assertRaisesRegex(ValueError,'CORRECTION_SEND'):self.run_migration()

    def test_sender_preflight_failure_leaves_old_pair_current(self):
        self.sender.preflight=lambda raw:(_ for _ in ()).throw(ValueError('fixture full-body guard'))
        with self.assertRaisesRegex(ValueError,'full-body'):self.run_migration()
        self.assertEqual((self.folder/'current.json').read_bytes(),self.before['current.json'])
        self.assertFalse((self.folder/'revisions/0002.json').exists())
        self.preserved()

    def test_reader_still_unknown_blocks_before_write(self):
        self.snapshot['separations']['status']='UNKNOWN'
        with self.assertRaisesRegex(ValueError,'CORRECTED_SEPARATIONS'):self.run_migration()
        self.assertFalse((self.folder/'revisions/0002.json').exists())
        self.preserved()

    def test_canonical_unknown_blocks_before_publication(self):
        self.snapshot['source_watermarks']['canonical']['status']='UNKNOWN'
        with self.assertRaisesRegex(ValueError,'CANONICAL_READ'):self.run_migration()
        self.assertFalse((self.folder/'revisions/0002.json').exists())
        self.assertEqual((self.folder/'current.json').read_bytes(),self.before['current.json'])
        self.preserved()

    def test_delivery_same_body_uses_existing_consumer_without_channel_send(self):
        self.run_migration()
        ready=self.mod.read_ready(self.folder,self.mod.stamp(migration.END))
        request=self.mod.request_correction(self.root,end=migration.END,revision=2,expected_md_sha256=ready[2]['md']['sha256'])
        body=ready[1]
        transport={'success':True,'message_id':'synthetic-no-channel-test'}
        initial={'report_id':migration.RID,'revision':2,'job_id':self.mod.JOB_ID,'status':'SENT',
            'destination_identity':self.sender.destination_identity,'message_sha256':self.mod._sha(body),
            'transport_receipt':transport,'transport_receipt_sha256':self.mod.digest(transport)}
        (self.folder/'delivery_message.md').write_bytes(body)
        (self.folder/'delivery.json').write_bytes(self.mod.json_bytes(initial))
        with self.mod.locked(self.folder/'delivery.lock'):
            outcome=self.mod._deliver_correction(self.folder,self.mod.stamp(migration.END),request,self.sender,
                lambda:self.mod.stamp('2026-09-19T22:50:00+00:00'))
        self.assertEqual(outcome['status'],'ALREADY_DELIVERED_BY_MAIN')
        self.assertFalse(outcome['new_channel_send']);self.assertEqual(self.sender.sends,0)

if __name__=='__main__':
    log=io.StringIO()
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(MigrationTests)
    result=unittest.TextTestRunner(stream=log,verbosity=2).run(suite)
    value={'tests':result.testsRun,'errors':len(result.errors),'failures':len(result.failures),
           'output':log.getvalue(),'hub_writes':False,'channel_calls':0,
           'scope':'exact frozen/live renderer source and natural old pair; local fixture collector and sender guard',
           'native_sender_preflight_on_hub':'MAIN_PENDING'}
    (D/'test-results.json').write_text(json.dumps(value,indent=2)+'\n')
    print(json.dumps({k:v for k,v in value.items() if k!='output'},indent=2))
    if not result.wasSuccessful():print(log.getvalue())
    raise SystemExit(not result.wasSuccessful())
