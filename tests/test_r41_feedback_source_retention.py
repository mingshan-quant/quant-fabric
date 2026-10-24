"""Claude B1/B2 counterexamples: bounded originals and independent phase2.

Synthetic files only; no production acknowledgement/application is asserted.
"""
import copy
import json
from pathlib import Path
import tempfile
import sys
import shutil
import unittest
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from test_windows_supply_core import fixture,put,result_event,S,F
from test_r41_feedback_reception import document


class SourceRetention(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=fixture(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def state(self):
        return S.load(self.root/'state/feedback_consumed.json')

    @staticmethod
    def wait(*a,**kw):
        return []

    @staticmethod
    def ready(*a,**kw):
        return [{'batch_id':'test-batch','candidate_hash':S.digest(kw['parent_feedback'])}]

    def seed64(self):
        originals=[S.canonical({'original':n}) for n in range(64)]
        refs=[F._save_source(self.root,r,'SYNTHETIC_ORIGINAL') for r in originals]
        S.atomic(self.root/'state/feedback_consumed.json',{'consumed':[], 'fixture_references':refs})
        return originals,copy.deepcopy(refs)

    def test_64_to65_consolidates_without_losing_live_or_frozen_original_references(self):
        originals,frozen=self.seed64()
        report=F.consume(self.root,document([result_event()]),self.wait)
        self.assertEqual(report['received_from_current_get'],1)
        self.assertFalse(report['source_fault'])
        files=list((self.root/'state/feedback_sources').iterdir())
        self.assertEqual(len(files),1)
        self.assertTrue(files[0].name.startswith('pack-'))
        for original,old,current in zip(originals,frozen,self.state()['fixture_references']):
            self.assertEqual(F.read_source(self.root,old),original)
            self.assertEqual(F.read_source(self.root,current),original)
            self.assertEqual(current['sha256'],old['sha256'])
            self.assertTrue(current['path'].endswith('.zip'))
        received=next(iter(self.state()['receptions'].values()))
        self.assertEqual(json.loads(F.read_source(self.root,received['source_ref']))['simulation']['result_events'],[result_event()])

    def test_crash_before_reference_commit_keeps_raw_originals_and_resumes_pack_cleanup(self):
        originals,frozen=self.seed64()
        original=S.atomic
        def fail_commit(path,state):
            view=state.get('metadata',state)
            if any(r['path'].endswith('.zip') for r in view.get('fixture_references',[])):
                raise RuntimeError('synthetic_before_pointer_commit')
            return original(path,state)
        with patch.object(S,'atomic',fail_commit),self.assertRaisesRegex(RuntimeError,'before_pointer_commit'):
            F.consume(self.root,document([result_event()]),self.wait)
        self.assertEqual(self.state()['fixture_references'],frozen)
        self.assertEqual(len(list((self.root/'state/feedback_sources').iterdir())),65)
        for raw,ref in zip(originals,frozen):
            self.assertEqual((self.root/ref['path']).read_bytes(),raw)
        report=F.consume(self.root,document([result_event()]),self.wait)
        self.assertEqual(report['durably_received'],1)
        self.assertEqual(len(list((self.root/'state/feedback_sources').iterdir())),1)
        for raw,ref in zip(originals,frozen):
            self.assertEqual(F.read_source(self.root,ref),raw)

    def test_true_byte_capacity_blocks_new_receipt_but_not_durable_phase2(self):
        F.consume(self.root,document([result_event(1)]),self.wait)
        ref=next(iter(self.state()['receptions'].values()))['source_ref']
        raw=F.read_source(self.root,ref)
        with patch.object(F,'MAX_SOURCE_BYTES',len(raw)+1):
            report=F.consume(self.root,document([result_event(2)]),self.ready)
        self.assertEqual(report['source_fault'],'feedback_source_budget')
        self.assertEqual(report['source_unavailable_results'],1)
        self.assertEqual(report['durably_received'],0)
        self.assertEqual(report['new_results'],1)
        self.assertEqual(report['applied_results'],0)
        self.assertEqual(self.state()['successor_followups'][F.result_key(result_event(1))]['status'],'SUCCESSOR_RESERVED')
        self.assertNotIn(F.result_key(result_event(2)),self.state()['receptions'])
        self.assertEqual(F.read_source(self.root,ref),raw)

    def test_crash_after_reference_commit_preserves_pack_and_resumes_redundant_file_cleanup(self):
        originals,frozen=self.seed64()
        with patch.object(Path,'unlink',side_effect=OSError('synthetic_cleanup_denied')):
            report=F.consume(self.root,document([result_event()]),self.wait)
        self.assertEqual(report['source_fault'],'feedback_source_io')
        self.assertEqual(report['durably_received'],0)
        self.assertTrue(all(r['path'].endswith('.zip') for r in self.state()['fixture_references']))
        for raw,ref in zip(originals,frozen):
            self.assertEqual(F.read_source(self.root,ref),raw)
        report=F.consume(self.root,document([result_event()]),self.wait)
        self.assertEqual(report['durably_received'],1)
        self.assertEqual(len(list((self.root/'state/feedback_sources').iterdir())),1)

    def test_committed_pack_hash_damage_is_detected_not_replaced_or_accepted_as_new_source(self):
        originals,frozen=self.seed64()
        F.consume(self.root,document([result_event()]),self.wait)
        pack=next((self.root/'state/feedback_sources').iterdir())
        damaged=pack.read_bytes()+b'changed';pack.write_bytes(damaged)
        with self.assertRaisesRegex(ValueError,'reference_unavailable'):
            F.read_source(self.root,frozen[0])
        report=F.consume(self.root,document([result_event(2)]),self.wait)
        self.assertEqual(report['source_fault'],'feedback_source_archive_hash')
        self.assertEqual(report['durably_received'],0)
        self.assertEqual(pack.read_bytes(),damaged)

    def test_unknown_source_file_does_not_stop_phase2_or_destroy_any_original(self):
        F.consume(self.root,document([result_event(1)]),self.wait)
        ref=next(iter(self.state()['receptions'].values()))['source_ref']
        raw=F.read_source(self.root,ref)
        unknown=self.root/'state/feedback_sources/UNKNOWN-original';unknown.write_bytes(b'keep-me')
        report=F.consume(self.root,document([result_event(2)]),self.ready)
        self.assertEqual(report['source_fault'],'feedback_source_directory')
        self.assertEqual(report['new_results'],1)
        self.assertEqual(unknown.read_bytes(),b'keep-me')
        self.assertEqual(F.read_source(self.root,ref),raw)

    def test_same_invalid_event_with100_observation_versions_retains_one_rejection_source(self):
        invalid=dict(result_event(1),mode='LIVE')
        first=F.consume(self.root,document([invalid]),self.wait)
        before=copy.deepcopy(next(iter(self.state()['rejected_results'].values())))
        for n in range(1,100):
            row=dict(invalid,observed_at='2026-10-24T16:%02d:%02dZ'%divmod(n,60),snapshot_sha256=('%064x'%n))
            F.consume(self.root,document([row],generated_at='2026-10-24T16:%02d:%02dZ'%divmod(n,60)),self.wait)
        state=self.state();self.assertEqual(len(state['rejected_results']),1)
        item=next(iter(state['rejected_results'].values()))
        self.assertEqual(item['attempts'],100)
        self.assertEqual(item['raw_sha256'],before['raw_sha256'])
        self.assertEqual(item['source_ref'],before['source_ref'])
        self.assertEqual(len(list((self.root/'state/feedback_sources').iterdir())),1)
        self.assertEqual(json.loads(F.read_source(self.root,item['source_ref']))['simulation']['result_events'],[invalid])

    def test_missing_event_identity_is_finite_rejection_class_even_when_claimed_run_changes(self):
        for n in range(80):
            row=dict(result_event(n+1,'untrusted-'+str(n)),event_id=None,
                observed_at='2026-10-24T16:%02d:%02dZ'%divmod(n,60))
            F.consume(self.root,document([row]),self.wait)
        state=self.state()
        self.assertEqual(len(state['rejected_results']),1)
        rejection=next(iter(state['rejected_results'].values()))
        self.assertEqual(rejection['rejection_scope'],'REJECTION_CLASS_NOT_BUSINESS_IDENTITY')
        self.assertEqual(rejection['attempts'],80)
        self.assertEqual(len(list((self.root/'state/feedback_sources').iterdir())),1)

    def test_legacy_raw_hash_rejection_migrates_index_without_erasing_first_original(self):
        row=dict(result_event(),mode='LIVE');raw=S.canonical(document([row]))
        ref=F._save_source(self.root,raw,'SYNTHETIC_OLD_GET')
        oldkey=S.digest(row)
        old={'reason':'result_event_type_or_mode','attempts':1,'raw_sha256':oldkey,'source_ref':ref}
        S.atomic(self.root/'state/feedback_consumed.json',{'rejected_results':{oldkey:old}})
        changed=dict(row,observed_at='2026-10-24T17:00:00Z',snapshot_sha256='c'*64)
        F.consume(self.root,document([changed]),self.wait)
        state=self.state();self.assertEqual(list(state['rejected_results']),[oldkey])
        self.assertEqual(state['rejected_results'][oldkey]['raw_sha256'],oldkey)
        self.assertEqual(state['rejected_results'][oldkey]['source_ref'],ref)
        self.assertEqual(state['rejected_results'][oldkey]['attempts'],2)
        stable,_=F.rejection_key(row,'result_event_type_or_mode')
        self.assertEqual(state['rejection_identity_index'][stable],oldkey)
        self.assertEqual(F.read_source(self.root,ref),raw)

    def test_bad_legacy_pending_types_survive_and_cannot_starve_other_durable_events(self):
        for n,bad in enumerate(('bad',['bad'],123,True,{'event':'not-an-object'})):
            with self.subTest(bad=bad):
                self.root=fixture(Path(self.tmp.name)/('independent-'+str(n)))
                F.consume(self.root,document([result_event()]),self.wait)
                state=self.state();state['pending_result']=bad
                S.atomic(self.root/'state/feedback_consumed.json',state)
                report=F.consume(self.root,document([]),self.ready)
                self.assertEqual(self.state()['pending_result'],bad)
                self.assertIsNotNone(report['legacy_pending_unresolved'])
                self.assertEqual(report['new_results'],1)
                self.assertEqual(report['applied_results'],0)

    def test_bad_legacy_parent_blocks_its_own_disposition_not_other_receipt_or_phase2(self):
        event=result_event(1)
        S.atomic(self.root/'state/feedback_consumed.json',{'pending_result':{'event':event,'parent':'BAD'}})
        report=F.consume(self.root,document([event,result_event(2)]),self.ready)
        state=self.state();self.assertEqual(state['pending_result'],{'event':event,'parent':'BAD'})
        self.assertEqual(report['durably_received'],2)
        self.assertEqual(report['new_results'],1)
        self.assertEqual(state['successor_followups'][F.result_key(event)]['status'],'WAITING_IDENTITY_EVIDENCE')
        self.assertEqual(state['successor_followups'][F.result_key(result_event(2))]['status'],'SUCCESSOR_RESERVED')

    def test_real_original_replenish_can_process_received_event_with_unknown_legacy_pending(self):
        S.atomic(self.root/'state/feedback_consumed.json',{'pending_result':'UNKNOWN-LEGACY-CONTROL'})
        report=F.consume(self.root,document([result_event()]),S.replenish)
        self.assertEqual(report['new_results'],1)
        self.assertEqual(self.state()['pending_result'],'UNKNOWN-LEGACY-CONTROL')
        jobs=[j for j in S.jobs(self.root) if j.get('parent_feedback')]
        self.assertEqual(len(jobs),1)
        self.assertEqual(jobs[0]['parent_feedback']['event_id'],result_event()['event_id'])

    def test_distinct_invalid_identity_capacity_is_explicit_without_poisoning_phase2(self):
        F.consume(self.root,document([result_event(100)]),self.wait)
        with patch.object(F,'MAX_REJECTIONS',2):
            report=F.consume(self.root,document([dict(result_event(n),mode='LIVE') for n in range(1,4)]),self.ready)
        self.assertEqual(len(self.state()['rejected_results']),2)
        self.assertEqual(report['invalid_unretained'],1)
        self.assertEqual(report['new_results'],1)
        self.assertEqual(report['reception_status'],'SOURCE_BOUND_UNRESOLVED')


class RowEvidence(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=fixture(Path(self.tmp.name))
        put(self.root/'freeze/feedback_policy.json',{'schema_version':1,'diagnostic_packages':[{
            'package_sha256':'a'*64,'strategy_class':'QFThinP1',
            'reason':'synthetic source retention benchmark','evidence_ref':'synthetic-only-no-business'}]})

    def tearDown(self):self.tmp.cleanup()

    def state(self):return S.load(self.root/'state/feedback_consumed.json')

    def wire(self,rows,marker='current',as_of='2026-10-24T16:00:00Z'):
        doc=document(rows,generated_at=as_of)
        doc.update(producer_id='test-producer',projection_kind='hub_receipts_v1',source_list=[
            {'source_id':'hub_prepared_runs','source_at':as_of,'ref':'freqtrade_consumer:runs'},
            {'source_id':'hub_orders','source_at':as_of,'ref':'freqtrade_consumer:order_events'},
            {'source_id':'hub_simulation','source_at':as_of,'ref':'native:entry_gate'}],
            observation_marker=marker,unrelated_observation_padding='')
        doc['unrelated_observation_padding']='x'*(48000-len(S.canonical(doc)))
        raw=S.canonical(doc);self.assertEqual(len(raw),48000)
        return doc,raw

    def poll(self,doc,raw):
        S.atomic_bytes(self.root/'inbox/hub_status.json',raw,50000)
        return F.consume(self.root,doc,lambda *a,**kw:[])

    def metrics(self,n):
        originals,_,files=F._source_inventory(self.root)
        state_bytes=(self.root/'state/feedback_consumed.json').stat().st_size
        source_bytes=sum(map(len,originals.values()))
        return {'unique_feedback':n,'state_bytes':state_bytes,'state_remaining_bytes':S.MAX_STATE-state_bytes,
            'logical_source_bytes':source_bytes,'source_remaining_bytes':F.MAX_SOURCE_BYTES-source_bytes,
            'physical_source_bytes':sum(p.stat().st_size for p in files),'source_files':len(files),
            'source_documents':len(originals)}

    def run200(self,legacy64=False):
        first,first_raw=self.wire([result_event(n) for n in range(1,8)])
        self.assertEqual(self.poll(first,first_raw)['durably_received'],7)
        frozen_first=copy.deepcopy(self.state()['first_full_get'])
        old_originals=[]
        if legacy64:
            for n in range(63):
                doc,raw=self.wire([result_event(i) for i in range(1,8)],'old-'+str(n))
                old_originals.append((raw,F._save_source(self.root,raw,'HTTP_BODY_AS_RECEIVED')))
            state=self.state();state['legacy_full_get_refs']=[ref for raw,ref in old_originals]
            S.atomic(self.root/'state/feedback_consumed.json',state)
        stats=[]
        for n in range(8,201):
            doc,raw=self.wire([result_event(n)])
            report=self.poll(doc,raw)
            self.assertEqual(report['durably_received'],1)
            self.assertFalse(report['source_fault'])
            self.assertEqual(report['applied_results'],0)
            if n in (168,200):stats.append(self.metrics(n))
        state=self.state();self.assertEqual(len(state['receptions']),200)
        self.assertEqual(F.read_source(self.root,frozen_first),first_raw)
        self.assertEqual(F.read_source(self.root,state['first_full_get']),first_raw)
        for n in range(1,8):
            self.assertEqual(state['receptions'][F.result_key(result_event(n))]['source_ref']['sha256'],S.digest(first_raw))
        for raw,old_ref in old_originals:
            self.assertEqual(F.read_source(self.root,old_ref),raw)
        originals,_,_=F._source_inventory(self.root)
        typed=[json.loads(raw) for raw in originals.values()
               if json.loads(raw).get('evidence_kind')=='STATUS_RESULT_ROW_CANONICAL_V1']
        self.assertEqual(len(typed),193)
        self.assertEqual(sum(raw==first_raw for raw in originals.values()),1)
        self.assertTrue(all(item['source_get']['body_bytes']==48000 for item in typed))
        self.assertTrue(all(len(S.canonical(item))<4000 for item in typed))
        self.assertTrue(all(item['source_get']['retained_form']=='PARSED_ROW_ONLY_NOT_ORIGINAL_HTTP_BODY' for item in typed))
        for entry in stats:
            self.assertGreater(entry['source_remaining_bytes'],0)
            self.assertGreater(entry['state_remaining_bytes'],0)
        print(json.dumps({'counterexample':'48KB_GET_200_unique','legacy64':legacy64,'metrics':stats},sort_keys=True))
        return stats

    def test_exact_48KB_200_unique_rows_keep_first7_original_and_fit_existing_caps(self):
        stats=self.run200()
        self.assertLess(stats[-1]['logical_source_bytes'],1024*1024)

    def test_existing64_complete_GETs_remain_byte_exact_while_200_row_history_fits(self):
        stats=self.run200(legacy64=True)
        self.assertGreater(stats[-1]['logical_source_bytes'],64*48000)
        self.assertLess(stats[-1]['logical_source_bytes'],F.MAX_SOURCE_BYTES)

    def test_later_witness_binds_actual_row_wire_hash_asof_and_published_refs_not_signature(self):
        first,raw=self.wire([result_event(1)]);self.poll(first,raw)
        row=result_event(2)
        later,later_raw=self.wire([row],as_of='2026-10-24T16:01:00Z')
        self.poll(later,later_raw)
        reference=self.state()['receptions'][F.result_key(row)]['source_ref']
        self.assertEqual(reference['representation'],'CANONICAL_PARSED_RESULT_ROW_NOT_HTTP_BODY')
        witness=json.loads(F.read_source(self.root,reference))
        self.assertEqual(witness['event'],row)
        self.assertEqual(witness['event_canonical_sha256'],S.digest(row))
        self.assertEqual(witness['source_get']['body_sha256'],S.digest(later_raw))
        self.assertEqual(witness['source_get']['as_of'],later['generated_at'])
        self.assertEqual(witness['source_get']['row_pointer'],'/simulation/result_events/0')
        self.assertEqual(witness['source_get']['response_signature'],'NOT_PROVIDED_BY_STATUS_V1')
        self.assertEqual(witness['historical_snapshot_replay'],'NOT_GUARANTEED_BY_STATUS_V1')
        self.assertEqual(witness['hub_ledger_refs'],later['source_list'])
        before=self.metrics(2)
        changed=dict(row,observed_at='2026-10-24T16:02:00Z',snapshot_sha256='c'*64)
        doc,raw=self.wire([changed],as_of='2026-10-24T16:02:00Z')
        self.assertEqual(self.poll(doc,raw)['durably_received'],0)
        self.assertEqual(self.metrics(2)['source_documents'],before['source_documents'])
        self.assertEqual(self.state()['receptions'][F.result_key(row)]['source_ref'],reference)

    def test_old_v5_pack_reference_fields_are_preserved_and_v5_reader_contract_still_works(self):
        raw=S.canonical({'v5_original':'exact'})
        ref=F._save_source(self.root,raw,'V5_ORIGINAL')
        # v5 carried these derived fields; do not erase them during migration.
        ref.update(original_path=ref['path'],entry=ref['sha256']+'.json',container_sha256='0'*64)
        state={'old_ref':copy.deepcopy(ref)}
        for n in range(63):F._save_source(self.root,S.canonical({'v5other':n}),'V5_ORIGINAL')
        S.atomic(self.root/'state/feedback_consumed.json',state)
        F._save_source(self.root,S.canonical({'new':True}),'ROW_WITNESS',state)
        migrated=S.load(self.root/'state/feedback_consumed.json')['old_ref']
        self.assertEqual(migrated['original_path'],ref['original_path'])
        self.assertEqual(migrated['entry'],ref['entry'])
        self.assertIn(migrated['container_sha256'],migrated['path'])
        self.assertEqual(F.read_source(self.root,ref),raw)
        self.assertEqual(F.read_source(self.root,migrated),raw)

    def test_legacy_rejection_index_can_read_the_explicit_typed_row_witness(self):
        first,raw=self.wire([]);self.poll(first,raw)
        row=dict(result_event(2),mode='LIVE')
        later,later_raw=self.wire([row]);self.poll(later,later_raw)
        state=self.state();record=next(iter(state['rejected_results'].values()))
        raw_key=S.digest(row);state['rejected_results']={raw_key:record}
        state.pop('rejection_identity_version',None);state.pop('rejection_identity_index',None)
        # A fresh legacy root models the pre-journal old hash key. Rewriting a
        # live journal root must not erase its already authoritative stable key.
        previous=self.root;self.root=fixture(Path(self.tmp.name)/'legacy-rejection')
        shutil.copytree(previous/'state/feedback_sources',self.root/'state/feedback_sources')
        state={k:v for k,v in state.items() if not k.startswith('_feedback_')}
        S.atomic(self.root/'state/feedback_consumed.json',state)
        changed=dict(row,observed_at='2026-10-24T16:10:00Z')
        doc,raw=self.wire([changed]);self.poll(doc,raw)
        state=self.state();self.assertEqual(list(state['rejected_results']),[raw_key])
        self.assertEqual(state['rejected_results'][raw_key]['attempts'],2)
        self.assertEqual(state['rejected_results'][raw_key]['raw_sha256'],raw_key)


if __name__=='__main__':unittest.main(verbosity=2)
