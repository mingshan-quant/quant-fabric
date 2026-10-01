import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

Q = Path(__file__).resolve().parent
C = Q.parents[2]
sys.path[:0] = [str(Q/'candidate'), str(Q/'preimage'), str(C/'operations/candidate/10_scripts'), str(Q)]
import reporting_dimensions as d
import reporting_snapshot as s
from mission_live_facts import MISSION
from prepare_capacity_reference import prepare

NOW='2026-09-20T22:30:00Z'


def raw(obj):
    return json.dumps(obj, sort_keys=True).encode()


class CapacityTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name).resolve()
        self.base=self.root/'04_reports'/MISSION
        self.delivery=json.loads((C/'r48-continuation/capacity/delivery.json').read_bytes())
        self.receipt=json.loads((C/'r48-continuation/capacity/delivery-receipt.json').read_bytes())
        self.spec={'schema':'frozen_capacity_reference_v1','scope':'BATCH_NET','batch_id':'r48-test','fields':{}}
        self.record={'at':'2026-09-20T21:27:13Z','frozen_capacity':self.spec}
        self.index={'schema':'mission-knowledge-index/v1','mission':MISSION,'entries':[]}
        self.publish()

    def tearDown(self):
        self.temp.cleanup()

    def put(self, rel, value):
        p=self.root/rel
        p.parent.mkdir(parents=True,exist_ok=True)
        b=value if isinstance(value,bytes) else raw(value)
        p.write_bytes(b)
        return {'path':rel,'sha256':hashlib.sha256(b).hexdigest()}

    def publish(self):
        a=self.put('04_reports/proof/before.json',self.delivery)
        b=self.put('04_reports/proof/after.json',self.receipt)
        for key,source,keys in [('u0',a,['baseline','used']),('u1',b,['after_delivery_fsstat','used']),
                ('target_bytes',a,['target_net_reduction']),('before_at',a,['baseline','at']),
                ('after_at',b,['after_delivery_fsstat','at']),('device',a,['baseline','filesystem']),
                ('mount',a,['baseline','mount'])]:
            self.spec['fields'][key]={'source':source,'keys':keys}
        self.publish_record()

    def publish_record(self):
        rel='knowledge-closure-test/source-reference.json'
        ref=self.put('04_reports/'+MISSION+'/'+rel,self.record)
        self.index['entries']=[dict(role='source_record',path=rel,sha256=ref['sha256'])]
        self.put('04_reports/'+MISSION+'/knowledge/delivery-checkpoint.json',self.index)

    def read(self):
        return d.read_frozen_capacity(self.root,NOW)

    def assert_unknown(self):
        value,source=self.read()
        self.assertIsNone(value)
        self.assertEqual(source['status'],'UNKNOWN')

    def test_original_final_receipt_arithmetic(self):
        value,source=self.read()
        self.assertEqual(source['status'],'READ')
        self.assertEqual([value[k] for k in ['u0','u1','net_reduction_bytes','target_bytes','shortfall_bytes']],
            [33682391040,29104517120,4577873920,6736478208,2158604288])
        self.assertEqual(value['target_status'],'NOT_MET')
        self.assertEqual(value['formal_acceptance'],'UNKNOWN')

    def test_missing_optional_backward_compatibility(self):
        del self.record['frozen_capacity'];self.publish_record()
        value,source=self.read()
        self.assertIsNone(value);self.assertEqual(source['status'],'ABSENT')

    def test_bad_hash(self):
        (self.root/'04_reports/proof/after.json').write_text('{}')
        self.assert_unknown()
        self.assertEqual(self.read()[1]['reason'],'CAPACITY_BAD_HASH')

    def test_missing_source(self):
        (self.root/'04_reports/proof/after.json').unlink();self.assert_unknown()

    def test_future_measurement(self):
        self.receipt['after_delivery_fsstat']['at']='2027-01-01T00:00:00Z'
        self.publish();self.assert_unknown()

    def test_future_source(self):
        self.record['at']='2027-01-01T00:00:00Z';self.publish_record();self.assert_unknown()

    def test_duplicate_json_key(self):
        p=self.base/'knowledge/delivery-checkpoint.json'
        p.write_bytes(b'{"schema":1,"schema":2}')
        self.assert_unknown()

    def test_nonfinite_parser(self):
        p=self.base/'knowledge/delivery-checkpoint.json'
        p.write_bytes(b'{"x":NaN}')
        self.assert_unknown()

    def test_wrong_scope(self):
        self.spec['scope']='CURRENT_MOUNT_SAMPLE';self.publish_record();self.assert_unknown()

    def test_traversal(self):
        self.spec['fields']['u1']['source']['path']='../x';self.publish_record();self.assert_unknown()

    def test_symlink(self):
        p=self.root/'04_reports/proof/after.json';p.rename(p.with_suffix('.saved'))
        p.symlink_to(p.with_suffix('.saved'));self.assert_unknown()

    def test_boolean_bytes(self):
        self.delivery['baseline']['used']=True;self.publish();self.assert_unknown()

    def test_empty_selector(self):
        self.spec['fields']['u1']['keys']=[];self.publish_record();self.assert_unknown()

    def test_duplicate_source_role(self):
        self.index['entries']*=2
        self.put('04_reports/'+MISSION+'/knowledge/delivery-checkpoint.json',self.index)
        self.assert_unknown()

    def test_target_met_is_not_acceptance(self):
        self.receipt['after_delivery_fsstat']['used']=1;self.publish()
        value,_=self.read()
        self.assertEqual(value['target_status'],'ARITHMETIC_TARGET_MET_NOT_ACCEPTANCE')
        self.assertEqual(value['formal_acceptance'],'UNKNOWN')

    def test_existing_collector_separation_and_renderer(self):
        samples=[{'at':'2026-09-20T22:00:00Z','device':'/dev/vda3','used_bytes':30000000000}]
        self.put('14_ledgers/capacity_history_v1.json',{'samples':samples})
        values,sources=d.collect_auxiliary(self.root,NOW)
        self.assertEqual(values['capacity'][0]['used_bytes'],30000000000)
        self.assertEqual(sources['capacity']['scope'],'CURRENT_MOUNT_SAMPLES')
        self.assertEqual(values['frozen_capacity']['u1'],29104517120)
        metrics={k:{'value':0} for k in ('development_evaluable','development_positive','development_negative',
            'development_zero_trade','development_indeterminate','engineering_failures','non_economic_failed_tasks')}
        period={'metrics':metrics,'observed_event_count':0,'economic_coverage_complete':False}
        extension={'retrospective':{k:period for k in ('1d','7d','30d','earliest_proven')},'dimensions':[],
            'capacity_observation':{'latest':samples[0],'whole_mount_net_change':123},
            'batch_capacity':values['frozen_capacity'],'batch_capacity_source':sources['frozen_capacity']}
        text=d.render_dimensions({'seven_dimensions':extension,'changes':[]})
        self.assertIn('2158604288',text);self.assertIn('BATCH_NET',text)
        self.assertIn('NOT_MET',text);self.assertNotIn('PASS',text)

    def test_cas_preparation_preserves_other_roles_and_history(self):
        index_raw=(C/'r48-continuation/economic-truth/publication/r27/checkpoint.json').read_bytes()
        old_raw=(C/'r48-continuation/economic-truth/publication/r27/source-reference.json').read_bytes()
        result,index,plan=prepare(index_raw,old_raw,self.spec,'knowledge-closure-successor/source-reference.json',NOW)
        new=json.loads(result);old=json.loads(old_raw)
        del new['frozen_capacity'];self.assertEqual(new,old)
        filt=lambda x:[r for r in json.loads(x)['entries'] if r['role']!='source_record']
        self.assertEqual(filt(index_raw),filt(index))
        self.assertEqual(plan['expected_checkpoint_sha256'],hashlib.sha256(index_raw).hexdigest())
        with self.assertRaises(ValueError):prepare(index_raw,b'{}',self.spec,'knowledge-closure-new/source.json',NOW)

    def test_unchanged_snapshot_caller_to_render(self):
        from contextlib import ExitStack
        good={'status':'READ','scope_complete':True,'first_commit_at':'2026-09-01T00:00:00Z'}
        with ExitStack() as stack:
            for name,value in [('read_canonical',([],good)),('project_events',([],[],[])),
                    ('read_execution_separations',{'status':'READ'}),('_read_projection',({},good)),
                    ('read_research_supply',({},good)),('read_delivery_health',([],good)),
                    ('read_paired_receipts',([],good))]:
                stack.enter_context(patch.object(s,name,return_value=value))
            snapshot=s.collect_snapshot(self.root,window_end='2026-09-20T22:00:00Z',observed_at=NOW)
        dimensions=d.build_dimensions(snapshot,as_of=NOW)
        self.assertEqual(dimensions['batch_capacity']['shortfall_bytes'],2158604288)
        text=d.render_dimensions({'seven_dimensions':dimensions,'changes':[]})
        self.assertIn('13.59%',text);self.assertIn('20.00%',text)
        self.assertEqual(snapshot['source_watermarks']['frozen_capacity']['status'],'READ')
        self.assertEqual(snapshot['formal_acceptance'],'UNKNOWN')


if __name__=='__main__':
    unittest.main(verbosity=2)
