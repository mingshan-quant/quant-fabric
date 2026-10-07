"""New source/clock/scope/revision edges only; synthetic temp roots, no sends."""
import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'candidate'))
sys.path.insert(1,'/workspace/daily-report-evidence-r2/candidate')
import reporting_snapshot as snapshot
import reporting_dimensions as dimensions
import reporting_evidence as sources
import reporting_front as front
import operating_report as report

END='2026-10-06T22:00:00Z'; NOW='2026-10-06T23:45:00Z'; EVENT='2026-10-06T19:47:52Z'


def put(root,path,document):
    p=Path(root)/path;p.parent.mkdir(parents=True,exist_ok=True)
    raw=json.dumps(document,sort_keys=True,separators=(',',':')).encode();p.write_bytes(raw)
    return {'path':path,'sha256':hashlib.sha256(raw).hexdigest()}


def index(root,rows):return put(root,'04_reports/source-input/index.json',dict(schema=sources.BINDINGS_SCHEMA,records=rows))


def view():
    src={'canonical':{'status':'READ','authorized_task_ids':[], 'watermark':{'created_at':'2026-10-06T21:01:27Z'}},
         'acceptance_registry':{'status':'READ','last_recorded_at':'2026-10-06T14:59:51Z'}}
    return dict(schema_version=snapshot.SCHEMA,report_id=snapshot.report_id(snapshot.stamp(END)),
        window=snapshot.window_for(snapshot.stamp(END)),source_observed_at=NOW,source_identity=snapshot.digest(src),
        source_watermarks=src,coverage_complete=True,coverage_scope='SYNTHETIC_SELECTED_CANONICAL_BUCKETS',
        events=[],gaps=[],current_state={'observed_at':NOW,'active_tasks':[],'programs':[]},
        identities={'root':{'version':'SYNTHETIC_ROOT'},'report_schema':snapshot.SCHEMA},
        authority='DERIVED_READ_ONLY_NOT_CONTROL_OR_ACCEPTANCE',revision=1)


def producer(root,*,at=EVENT,recorded=NOW,status='blocked',ident='native-card'):
    raw={'status':status,'event_at':at,'task_id':'SYNTHETIC_NATIVE_CARD'}
    orig=put(root,'04_reports/source-input/original-'+ident+'.json',raw)
    doc=dict(schema='quant-fabric/report-source-event/1',id=ident,category='native_task_state',
        scope='ONE_NATIVE_TASK_NOT_ALL_TASKS',status=status,task_id=raw['task_id'],event_at=at,recorded_at=recorded,
        original_source=orig,original_document_identity=snapshot.digest(raw),
        fields={'status':['status'],'event_at':['event_at'],'task_id':['task_id']},
        authority='SOURCE_REPORTED_NOT_GRANT_OR_ACCEPTANCE')
    ref=put(root,'04_reports/source-input/producer-'+ident+'.json',doc)
    return {'id':ident,'kind':'producer_event','source':ref},doc


def synthetic_collector(root,*,window_end,observed_at,evidence_index=None,source_bindings=None):
    s=view();s['report_source_input']=sources.read_bindings(root,source_bindings,observed_at=observed_at,
        clock=lambda:snapshot.stamp(observed_at))
    s['source_watermarks']['synthetic_bindings']={'status':s['report_source_input']['status'],'index':source_bindings}
    s['source_identity']=snapshot.digest(s['source_watermarks']);return s


class SourceBindings(unittest.TestCase):
    def test_missing_index_and_pin_drift_are_unknown_not_zero(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(sources.read_bindings(root,None,observed_at=NOW)['status'],'FIELD_NOT_CONNECTED')
            row,_=producer(root);ref=index(root,[row]);(Path(root)/row['source']['path']).write_text('{}')
            v=sources.read_bindings(root,ref,observed_at=NOW)
            self.assertEqual(v['records'][0]['status'],'SOURCE_UNAVAILABLE');self.assertIsNone(v['records'][0]['value'])

    def test_actual_fixed_owner_source_remains_forwarded_context_not_bill_or_grant(self):
        p=Path('/workspace/source24-native-request-r1-20261007/owner-fee-source.json');raw=p.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),'0840e58f43453cf7e47023d82f79a8589566cf69dbb3e3bd069d96ecfd0ca3e5')
        with tempfile.TemporaryDirectory() as root:
            ref=put(root,'04_reports/source-input/owner.json',json.loads(raw))
            v=sources.read_bindings(root,index(root,[{'id':'owner-specific','kind':'owner_fee_source','source':ref}]),observed_at=NOW)
            r=report.project_report(view()|{'report_source_input':v},as_of=END,generated_at=NOW)
            item=r['report_source_context']['records'][0]
            self.assertEqual(item['period'],'ARRIVAL_UNBOUND_SOURCE_CONTEXT_ONLY')
            self.assertEqual(item['value']['maximum_cny'],'3.00');self.assertIsNone(item['value']['actual_paid_cny'])
            self.assertEqual(item['value']['resource_grant'],'UNKNOWN')
            f=front.first_screen(r,report.owner_operating_summary(r));cost=f['items'][4]
            self.assertIn('3.00 CNY',cost['display']);self.assertIn(snapshot.iso(snapshot.stamp('2026-10-07T04:00:00Z')),cost['display'])
            self.assertFalse(item['value']['native_transcript_independently_fetched'])

    def test_producer_status_must_come_from_pinned_original(self):
        with tempfile.TemporaryDirectory() as root:
            row,doc=producer(root);doc['status']='claimed';row['source']=put(root,row['source']['path'],doc)
            v=sources.read_bindings(root,index(root,[row]),observed_at=NOW)
            self.assertIsNone(v['records'][0]['value']);self.assertEqual(v['records'][0]['status'],'SOURCE_UNAVAILABLE')

    def test_late_prior_event_changes_closed_identity_only_on_same_report_revision(self):
        with tempfile.TemporaryDirectory() as root:
            row,_=producer(root);v=sources.read_bindings(root,index(root,[row]),observed_at=NOW)
            a=report.project_report(view()|{'report_source_input':v},as_of=END,generated_at=NOW)
            b=report.project_report(view()|{'report_source_input':v},as_of=NOW,generated_at=NOW,revision=2)
            self.assertEqual(a['report_source_context']['records'][0]['period'],'NOT_KNOWN_AT_CUTOFF')
            self.assertNotEqual(report.closed_fact_identity(a),report.closed_fact_identity(b))
            self.assertEqual(a['report_id'],b['report_id']);self.assertEqual(b['metrics']['economic_runs']['value'],0)

    def test_2201_failure_never_enters_2200_closed_identity(self):
        with tempfile.TemporaryDirectory() as root:
            row,_=producer(root,at='2026-10-06T22:01:29Z');v=sources.read_bindings(root,index(root,[row]),observed_at=NOW)
            r=report.project_report(view()|{'report_source_input':v},as_of=NOW,generated_at=NOW)
            plain=report.project_report(view(),as_of=NOW,generated_at=NOW)
            self.assertEqual(r['report_source_context']['records'][0]['period'],'POST_WINDOW_CONTEXT_NOT_OLD_WINDOW_FACT')
            self.assertEqual(report.closed_fact_identity(r),report.closed_fact_identity(plain))

    def test_scoped_zero_and_unobserved_read_clock_are_not_global_completeness(self):
        r=report.project_report(view(),as_of=END,generated_at=NOW)
        before={'generator':{'sha256':'SYNTHETIC'},'collector':{'sha256':'SYNTHETIC'}}
        p=front.generation_binding(view(),before,before,completed_at=NOW,clock='SYNTHETIC')
        self.assertIsNone(p['source_reads']['canonical']['successful_read_completed_at'])
        r['generation_provenance']=p
        f=front.first_screen(r,report.owner_operating_summary(r))
        self.assertFalse(f['items'][0]['full_mission_coverage_complete']);self.assertIn('仅声明Canonical桶',f['items'][0]['display'])
        self.assertIn('UNKNOWN','\n'.join(front.render_first_screen(f)));self.assertEqual(r['metrics']['engineering_failures']['value'],0)

    def test_auxiliary_reads_have_actual_distinct_completion_not_last_event(self):
        with tempfile.TemporaryDirectory() as root:
            put(root,'14_ledgers/capacity_history_v1.json',{'samples':[{'at':EVENT,'available_bytes':6359838720}]})
            (Path(root)/'14_ledgers/canonical_delivery_registry.jsonl').write_text(json.dumps({'recorded_at':EVENT})+'\n')
            put(root,'04_reports/model_actual_usage_reconcile_latest.json',{'generated_at':EVENT,'window_days':7})
            times=iter(['2026-10-06T22:00:01Z','2026-10-06T22:00:02Z','2026-10-06T22:00:03Z'])
            # Old frozen-capacity parser is not this clock test's subject.
            with patch.object(dimensions,'read_frozen_capacity',return_value=(None,{'status':'UNKNOWN'})):
                _,s=dimensions.collect_auxiliary(root,snapshot.stamp(NOW),clock=lambda:next(times))
            self.assertNotEqual(s['capacity']['successful_read_completed_at'],s['acceptance_registry']['successful_read_completed_at'])
            self.assertEqual(s['acceptance_registry']['last_recorded_at'],snapshot.iso(snapshot.stamp(EVENT)))
            self.assertNotEqual(s['acceptance_registry']['successful_read_completed_at'],EVENT)

    def test_install_needs_same_committed_journal_and_receipt_target_pin(self):
        with tempfile.TemporaryDirectory() as root:
            receipt={'schema':'quant-fabric/github-receiver-install/2','transaction':'a'*64,'installed_at_utc':EVENT}
            ref=put(root,'04_reports/github_delivery_receiver_install/receipt.json',receipt)
            journal={'schema':'quant-fabric/github-receiver-install-transaction/4','status':'COMMITTED','kind':'FORWARD',
                'transaction':'a'*64,'targets':[{'path':ref['path'],'after':{'sha256':ref['sha256']}}]}
            witness=put(root,'04_reports/source-input/journal.json',journal)
            row={'id':'adoption','kind':'receiver_install','source':ref,'witness':witness}
            v=sources.read_bindings(root,index(root,[row]),observed_at=NOW)
            self.assertEqual(v['records'][0]['value']['status'],'COMMITTED')
            self.assertIsNone(v['records'][0]['value']['regression_verified'])
            journal['status']='PREPARED';row['witness']=put(root,witness['path'],journal)
            v=sources.read_bindings(root,index(root,[row]),observed_at=NOW);self.assertIsNone(v['records'][0]['value'])

    def test_runtime_return_is_only_observation_and_keeps_each_source_clock(self):
        with tempfile.TemporaryDirectory() as root:
            s={'generated_at':EVENT,'authority':'DERIVED_READ_ONLY_NOT_CONTROL_OR_ACCEPTANCE','formal_acceptance':False,
                'production_execution':False,'coverage_scope':'SYNTHETIC_BOUNDED_STATE','source_watermarks':{
                'canonical':{'status':'READ','collection_at':EVENT,'event_at':'2026-10-06T18:00:00Z'}}}
            s['snapshot_identity']=snapshot.digest(s)
            response={'schema':'quant-fabric/runtime-state-response/1','business_identity':'a'*64,'snapshot':s,
                'collected_at':EVENT,'status':'OBSERVED_WITH_GAPS','independent_acceptance':False}
            e={'schema':'quant-fabric/hub-runtime-state-return/1','repository_id':1400728485,'business_identity':'a'*64,
                'authority':'READ_ONLY_STATE_NOT_CUSTODY_OR_GOVERNANCE_ACCEPTANCE','response':response,'response_sha256':snapshot.digest(response)}
            row={'id':'return','kind':'runtime_state_return','source':put(root,'04_reports/source-input/state.json',e)}
            v=sources.read_bindings(root,index(root,[row]),observed_at=NOW)
            r=report.project_report(view()|{'report_source_input':v},as_of=END,generated_at=NOW)
            item=r['report_source_context']['records'][0]
            self.assertEqual(item['period'],'OBSERVATION_CONTEXT_NOT_EVENT_OR_CLOSED_WINDOW');self.assertIsNone(item['event_at'])
            self.assertEqual(item['source_reads']['canonical']['collection_at'],EVENT)
            self.assertEqual(r['metrics']['economic_runs']['value'],0)

    def test_existing_delivery_functions_and_historical_getters_unchanged(self):
        old=ast.parse(Path('/workspace/report-missing-pointer-r7/candidate/operating_report.py').read_bytes())
        new=ast.parse((HERE/'candidate/operating_report.py').read_bytes())
        funcs=lambda m:{f.name:ast.dump(f,include_attributes=False) for f in m.body if isinstance(f,(ast.FunctionDef,ast.AsyncFunctionDef))}
        a,b=funcs(old),funcs(new)
        for name in ('read_ready','_main_delivery_bound','_correction_delivery_bound','deliver','run_delivery','native_sender','_queue_correction'):
            self.assertEqual(a[name],b[name],name)

    def test_real_generate_consumes_bindings_then_appends_superseding_revision(self):
        with tempfile.TemporaryDirectory() as root:
            row,_=producer(root);ref=index(root,[row])
            # Real generate/project/getter/revision publication, synthetic sources;
            # only display's volatile helper reads are avoided. No sender invoked.
            with patch.object(report,'render_markdown',side_effect=lambda r:'\n'.join(front.render_first_screen(r['owner_first_screen']))+'\n'):
                first=report.generate(root,end=END,now=NOW,collector=synthetic_collector,source_bindings=ref,publish_compat=False)
                folder=report.directory(root,snapshot.stamp(END));sealed=(folder/'seal.json').read_bytes()
                original=(folder/'revisions/0001.json').read_bytes()
                self.assertEqual(first['report_source_context']['records'][0]['period'],'NOT_KNOWN_AT_CUTOFF')
                second=report.generate(root,end=END,now=NOW,collector=synthetic_collector,source_bindings=ref,
                    revise=True,if_changed=True,existing_only=True,publish_compat=False)
                self.assertEqual(second['revision'],2);self.assertEqual(second['supersedes_revision'],1)
                self.assertEqual(first['report_id'],second['report_id']);self.assertEqual((folder/'seal.json').read_bytes(),sealed)
                self.assertEqual((folder/'revisions/0001.json').read_bytes(),original)
                self.assertEqual(second['metrics']['economic_runs']['value'],0)
                self.assertTrue((folder/'revision_delivery/0002/request.json').is_file())

    def test_existing_main_forwards_both_inputs_and_delivery_rejects_them(self):
        ref={'path':'04_reports/source-input/index.json','sha256':'a'*64}
        with patch.object(report,'generate',return_value={'window':{'end':END}}) as g,patch.object(report,'revise_previous_window') as previous:
            self.assertEqual(report.main(['generate','--root','/tmp/SYNTHETIC','--source-bindings',json.dumps(ref),
                                        '--evidence-index',json.dumps(ref)]),0)
            self.assertEqual(g.call_args.kwargs['source_bindings'],ref);self.assertEqual(g.call_args.kwargs['evidence_index'],ref)
            self.assertEqual(previous.call_args.kwargs['source_bindings'],ref)
        with self.assertRaises(SystemExit):report.main(['deliver','--source-bindings',json.dumps(ref)])

    def test_existing_collector_records_source_return_not_one_global_timestamp(self):
        with tempfile.TemporaryDirectory() as root:
            put(root,'00_root_seed/current_root_package.json',{'version':'SYNTHETIC'})
            put(root,'14_ledgers/research_program_state.json',{'generated_at':EVENT,'programs':[]})
            put(root,'14_ledgers/latest_node_state.json',{'timestamp':EVENT,'workers':{}})
            times=iter(snapshot.stamp('2026-10-06T22:00:00Z')+snapshot.timedelta(seconds=i) for i in range(40))
            with patch.object(snapshot,'read_canonical',return_value=([],{'status':'READ','first_commit_at':'2026-10-05T21:00:00Z'})), \
                 patch.object(snapshot,'read_execution_separations',return_value={'status':'READ'}), \
                 patch.object(snapshot,'read_research_supply',return_value=({}, {'status':'UNKNOWN'})), \
                 patch.object(snapshot,'read_delivery_health',return_value=({}, {'status':'UNKNOWN'})), \
                 patch.object(snapshot,'read_paired_receipts',return_value=([], {'status':'UNKNOWN'})), \
                 patch.object(dimensions,'collect_auxiliary',return_value=({},{})):
                s=snapshot.collect_snapshot(root,window_end=END,observed_at=END,clock=lambda:next(times))
            c=s['source_watermarks']['canonical'];p=s['source_watermarks']['programs']
            self.assertNotEqual(c['successful_read_completed_at'],p['successful_read_completed_at'])
            self.assertEqual(p['source_generated_at'],EVENT)
            self.assertIsNone(s['source_watermarks']['research_supply']['successful_read_completed_at'])
            self.assertFalse(s['coverage_catalog']['complete'])

    def test_malformed_source_schema_and_fake_arrival_witness_are_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            row={'id':'malformed','kind':'owner_fee_source','source':put(root,'04_reports/source-input/bad.json',[])}
            v=sources.read_bindings(root,index(root,[row]),observed_at=NOW);self.assertIsNone(v['records'][0]['value'])

            row,doc=producer(root)
            manifest=put(root,'04_reports/source-input/manifest.json',{'commit':'a'*40,'files':[]})
            receipt=put(root,'04_reports/source-input/receipt.json',{'schema':'quant-fabric/hub-github-custody-receipt/1',
                'repository_id':1400728485,'status':'STAGED_VERIFIED_NOT_ACCEPTED','production_execution':False,
                'independent_acceptance':False,'manifest_sha256':manifest['sha256'],'commit':'a'*40,'verified_files':0,
                'received_at_utc':EVENT})
            row['arrival']={'receipt':receipt,'manifest':manifest,'original_path':'evidence/fake/source.json'}
            v=sources.read_bindings(root,index(root,[row]),observed_at=NOW);self.assertIsNone(v['records'][0]['value'])

    def test_original_publisher_pure_capture_adapter_has_no_chat_or_status_input(self):
        raw=json.dumps({'status':'blocked','event_at':EVENT,'task_id':'SYNTHETIC_CARD'}).encode()
        ref={'path':'04_reports/source-input/native.json','sha256':hashlib.sha256(raw).hexdigest()}
        fields={'status':['status'],'event_at':['event_at'],'task_id':['task_id']}
        v=sources.producer_event_from_capture(raw,original_source=ref,fields=fields,ident='native-card',
            category='native_task_state',scope='ONE_NATIVE_TASK_ONLY',clock=lambda:snapshot.stamp(NOW))
        self.assertEqual(v['status'],'blocked');self.assertEqual(v['authority'],'SOURCE_REPORTED_NOT_GRANT_OR_ACCEPTANCE')
        with self.assertRaisesRegex(ValueError,'PRODUCER_CAPTURE_PIN'):
            sources.producer_event_from_capture(b'Root chat says claimed',original_source=ref,fields=fields,ident='native-card',
                category='native_task_state',scope='ONE_NATIVE_TASK_ONLY',clock=lambda:snapshot.stamp(NOW))

    def test_natural_entry_pointer_binds_explicit_sources_without_launcher_change(self):
        with tempfile.TemporaryDirectory() as root:
            refs,meta=sources.read_input_refs(root);self.assertEqual(refs,{});self.assertEqual(meta['status'],'FIELD_NOT_CONNECTED')
            row,_=producer(root);ref=index(root,[row])
            put(root,'14_ledgers/operating_report_inputs.json',{
                'schema':'quant-fabric/report-input-refs/1','evidence_index':None,'source_bindings':ref})
            refs,meta=sources.read_input_refs(root,clock=lambda:snapshot.stamp(NOW))
            self.assertEqual(refs['source_bindings'],ref);self.assertEqual(meta['status'],'READ')
            put(root,'14_ledgers/operating_report_inputs.json',{
                'schema':'quant-fabric/report-input-refs/1','evidence_index':None,
                'source_bindings':{'path':'09_configs/SYNTHETIC_SECRET.json','sha256':'a'*64}})
            refs,meta=sources.read_input_refs(root);self.assertEqual(refs,{});self.assertEqual(meta['status'],'SOURCE_UNAVAILABLE')

    def test_arrival_and_read_clock_churn_do_not_create_another_business_revision(self):
        with tempfile.TemporaryDirectory() as root:
            row,_=producer(root);v=sources.read_bindings(root,index(root,[row]),observed_at=NOW)
            later='2026-10-06T23:50:00Z';a=view();a['source_observed_at']=later
            r=report.project_report(a|{'report_source_input':v},as_of=later,generated_at=later)
            newer=copy.deepcopy(v);newer['records'][0]['known_at']='2026-10-06T23:46:00Z'
            newer['records'][0]['successful_read_completed_at']=later
            s=report.project_report(a|{'report_source_input':newer},as_of=later,generated_at=later)
            self.assertEqual(report.closed_fact_identity(r),report.closed_fact_identity(s))



if __name__=='__main__':unittest.main(verbosity=2)
