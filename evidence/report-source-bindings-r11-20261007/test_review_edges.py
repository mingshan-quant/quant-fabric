"""Only two R10 independent findings: pinned event-clock and current-state order."""
import ast
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'candidate'))
import reporting_evidence as evidence
import reporting_snapshot as snapshot
import reporting_front as front
import operating_report as report

END='2026-10-06T22:00:00Z';NOW='2026-10-06T23:45:00Z'


def put(root,name,doc):
    rel='04_reports/source-input/'+name+'.json';p=Path(root)/rel;p.parent.mkdir(parents=True,exist_ok=True)
    raw=json.dumps(doc,sort_keys=True,separators=(',',':')).encode();p.write_bytes(raw)
    return {'path':rel,'sha256':hashlib.sha256(raw).hexdigest()},raw


def source(root,ident,status,at,*,leaf='event_at',category='native_task_state',task='SYNTHETIC_CARD',scope='ONE_TASK',version=None):
    original={'status':status,leaf:at,'task_id':task}
    if version is not None:original['version']=version
    ref,raw=put(root,ident+'-original',original)
    fields={'status':['status'],'event_at':[leaf],'task_id':['task_id']}
    # Build exact frozen ABI shape to test consumer refusal independently from
    # the corrected producer. It is synthetic, never an accepted original.
    doc=dict(schema='quant-fabric/report-source-event/1',id=ident,category=category,scope=scope,
        status=status,task_id=task,event_at=snapshot.iso(snapshot.stamp(at)),recorded_at=NOW,
        original_source=ref,original_document_identity=snapshot.digest(original),fields=fields,
        authority='SOURCE_REPORTED_NOT_GRANT_OR_ACCEPTANCE')
    wrapper,_=put(root,ident+'-wrapper',doc)
    return {'id':ident,'kind':'producer_event','source':wrapper},(raw,ref,fields)


def projected(root,rows):
    index,_=put(root,'index',dict(schema=evidence.BINDINGS_SCHEMA,records=rows))
    context=evidence.read_bindings(root,index,observed_at=NOW,clock=lambda:snapshot.stamp(NOW))
    snap=dict(schema_version=snapshot.SCHEMA,report_id=snapshot.report_id(snapshot.stamp(END)),
        window=snapshot.window_for(snapshot.stamp(END)),source_observed_at=NOW,
        source_identity=snapshot.digest({}),source_watermarks={},coverage_complete=False,
        events=[],gaps=[],current_state={'observed_at':NOW,'active_tasks':[],'programs':[]},
        identities={'root':{'version':'SYNTHETIC_ROOT'},'report_schema':snapshot.SCHEMA},
        authority='DERIVED_READ_ONLY_NOT_CONTROL_OR_ACCEPTANCE',revision=1,report_source_input=context)
    return report.project_report(snap,as_of=NOW,generated_at=NOW)


class ReviewEdges(unittest.TestCase):
    def test_observation_collection_and_unknown_clocks_rejected_by_producer_and_getter(self):
        with tempfile.TemporaryDirectory() as root:
            baseline=projected(root,[])
            for leaf in ('observed_at','collected_at','collection_at','read_at','generated_at','recorded_at',
                         'source_observed_at','received_at','updated_at','mtime','time','timestamp'):
                with self.subTest(leaf=leaf):
                    row,(raw,ref,fields)=source(root,'bad-'+leaf,'blocked','2026-10-06T21:00:00Z',leaf=leaf)
                    with self.assertRaisesRegex(ValueError,'CLOCK_NOT_BUSINESS_EVENT'):
                        evidence.producer_event_from_capture(raw,original_source=ref,fields=fields,ident=row['id'],
                            category='native_task_state',scope='ONE_TASK',clock=lambda:snapshot.stamp(NOW))
                    r=projected(root,[row]);item=r['report_source_context']['records'][0]
                    self.assertEqual(item['status'],'SOURCE_UNAVAILABLE');self.assertIsNone(item['value'])
                    self.assertEqual(item['period'],'UNAVAILABLE')
                    self.assertEqual(report.closed_fact_identity(r),report.closed_fact_identity(baseline))

    def test_explicit_event_transition_occurrence_fields_keep_exact_original(self):
        with tempfile.TemporaryDirectory() as root:
            for leaf in ('event_at','transition_at','occurred_at'):
                with self.subTest(leaf=leaf):
                    row,(raw,ref,fields)=source(root,'good-'+leaf,'blocked','2026-10-06T21:00:00Z',leaf=leaf)
                    doc=evidence.producer_event_from_capture(raw,original_source=ref,fields=fields,ident=row['id'],
                        category='native_task_state',scope='ONE_TASK',clock=lambda:snapshot.stamp(NOW))
                    self.assertEqual(doc['original_source'],ref)
                    r=projected(root,[row]);self.assertEqual(r['report_source_context']['records'][0]['period'],
                        'CLOSED_WINDOW_SOURCE_REPORTED_FACT')

    def test_native_row_permutations_keep_newest_blocked_and_same_business_identity(self):
        with tempfile.TemporaryDirectory() as root:
            older,_=source(root,'older-created','created','2026-10-06T20:00:00Z')
            newer,_=source(root,'newer-blocked','blocked','2026-10-06T21:00:00Z')
            a,b=projected(root,[newer,older]),projected(root,[older,newer])
            av=front.first_screen(a,report.owner_operating_summary(a));bv=front.first_screen(b,report.owner_operating_summary(b))
            self.assertEqual(report.closed_fact_identity(a),report.closed_fact_identity(b))
            self.assertEqual(av['items'][2]['display'],bv['items'][2]['display'])
            self.assertEqual(av['items'][2]['native_task_current_states'],bv['items'][2]['native_task_current_states'])
            self.assertEqual(av['items'][2]['native_task_current_states'][0]['status'],'blocked')
            self.assertEqual(len(a['report_source_context']['records']),2)
            self.assertIsNone(av['items'][2]['observed_handoff'])

    def test_material_order_uses_event_time_without_promoting_qualification(self):
        with tempfile.TemporaryDirectory() as root:
            older,_=source(root,'material-old','CREATED','2026-10-06T20:00:00Z',category='material_semantics')
            newer,_=source(root,'material-new','NOT_QUALIFIED','2026-10-06T21:00:00Z',category='material_semantics')
            displays=[]
            for rows in ([newer,older],[older,newer]):
                r=projected(root,rows);v=front.first_screen(r,report.owner_operating_summary(r));g2=v['items'][1]
                self.assertEqual(g2['material_current_states'][0]['status'],'NOT_QUALIFIED');displays.append(g2['display'])
                self.assertEqual(g2['aftereffect'],'UNKNOWN')
            self.assertEqual(displays[0],displays[1])

    def test_equal_event_time_conflicts_without_bound_version_never_infer_winner(self):
        with tempfile.TemporaryDirectory() as root:
            a,_=source(root,'z-index-id-version2','blocked','2026-10-06T21:00:00Z',version=2)
            b,_=source(root,'a-index-id-version1','created','2026-10-06T21:00:00Z',version=1)
            views=[]
            for rows in ([a,b],[b,a]):
                r=projected(root,rows);v=front.first_screen(r,report.owner_operating_summary(r));state=v['items'][2]['native_task_current_states'][0]
                self.assertEqual(state['status'],'UNKNOWN');self.assertEqual(state['selection'],'CONFLICT_SAME_EVENT_CLOCK_UNBOUND_VERSION')
                self.assertEqual(state['reported_statuses'],['blocked','created']);views.append(v['items'][2]['display'])
                self.assertEqual(len(r['report_source_context']['records']),2)
            self.assertEqual(views[0],views[1])

    def test_equal_status_duplicates_and_different_scoped_tasks_remain_deterministic(self):
        with tempfile.TemporaryDirectory() as root:
            a,_=source(root,'one-a','blocked','2026-10-06T21:00:00Z')
            b,_=source(root,'one-b','blocked','2026-10-06T21:00:00Z')
            c,_=source(root,'other','created','2026-10-06T20:00:00Z',task='OTHER_CARD')
            x=[]
            for rows in ([a,b,c],[c,b,a]):
                r=projected(root,rows);v=front.first_screen(r,report.owner_operating_summary(r));current=v['items'][2]['native_task_current_states'];x.append(current)
                self.assertEqual(len(current),2);self.assertEqual(current[-1]['status'],'blocked')
                self.assertEqual(current[-1]['selection'],'LATEST_REPORTED_EVENT');self.assertEqual(current[-1]['source_record_ids'],['one-a','one-b'])
            self.assertEqual(x[0],x[1])

    def test_causal_provenance_gate_collector_sender_and_getter_remain_frozen(self):
        old=HERE.parent/'report-source-bindings-r10-20261007/candidate'
        for name in ('operating_report.py','reporting_snapshot.py','reporting_dimensions.py'):
            self.assertEqual((old/name).read_bytes(),(HERE/'candidate'/name).read_bytes())
        def f(p,name):return next(ast.dump(x,include_attributes=False) for x in ast.parse(p.read_bytes()).body if isinstance(x,ast.FunctionDef) and x.name==name)
        self.assertEqual(f(old/'reporting_front.py','generation_binding'),f(HERE/'candidate/reporting_front.py','generation_binding'))
        with self.assertRaisesRegex(ValueError,'COLLECTION_COMPLETION_BEFORE_OBSERVATION'):
            front.generation_binding({'source_watermarks':{},'source_identity':snapshot.digest({}),'source_observed_at':NOW},
                {'generator':1,'collector':1},{'generator':1,'collector':1},completed_at=END,clock='EXPLICIT_OFFLINE_CLOCK')


if __name__=='__main__':unittest.main(verbosity=2)
