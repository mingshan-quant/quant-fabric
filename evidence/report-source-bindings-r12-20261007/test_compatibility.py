"""Affected runtime wire / historical custody edges only; no sender or collection."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'candidate'))
import operating_report as report
import reporting_evidence as evidence
import reporting_snapshot as snapshot

END='2026-10-06T22:00:00Z';NOW='2026-10-07T01:10:00Z'


def put(root,name,doc):
    path=Path(root)/('04_reports/source-input/'+name+'.json');path.parent.mkdir(parents=True,exist_ok=True)
    raw=snapshot.json_bytes(doc);path.write_bytes(raw)
    return {'path':str(path.relative_to(root)),'sha256':hashlib.sha256(raw).hexdigest()}


def read_runtime(root,doc):
    source=put(root,'runtime',doc)
    index=put(root,'index',{'schema':evidence.BINDINGS_SCHEMA,'records':[
        {'id':'original-r7-runtime','kind':'runtime_state_return','source':source}]})
    return evidence.read_bindings(root,index,observed_at=NOW,clock=lambda:snapshot.stamp(NOW))['records'][0]


def historical(root):
    end=snapshot.stamp(END);now=snapshot.stamp(NOW)
    folder=report.directory(root,end);folder.mkdir(parents=True)
    sealed=report.seal(folder,end,now)
    snap=dict(schema_version=snapshot.SCHEMA,report_id=snapshot.report_id(end),window=snapshot.window_for(end),
        source_observed_at=NOW,source_identity=snapshot.digest({}),source_watermarks={},coverage_complete=False,
        events=[],gaps=[],current_state={'observed_at':NOW,'active_tasks':[],'programs':[]},
        identities={'root':{'version':'SYNTHETIC_ROOT'},'report_schema':snapshot.SCHEMA},
        authority='DERIVED_READ_ONLY_NOT_CONTROL_OR_ACCEPTANCE',revision=1)
    body=report.project_report(snap,as_of=NOW,generated_at=NOW)
    from reporting_front import first_screen
    body['owner_first_screen']=first_screen(body,report.owner_operating_summary(body))
    body['owner_first_screen']['items'][2]['display']='SYNTHETIC_FROZEN_PRIOR_FRONT_ALGORITHM'
    body['seal']=sealed
    raw=snapshot.json_bytes(body);md=b'SYNTHETIC ORIGINAL HISTORICAL SEALED MD\n'
    rev=folder/'revisions';rev.mkdir();(rev/'0001.json').write_bytes(raw);(rev/'0001.md').write_bytes(md)
    pointer={'report_id':body['report_id'],'source_identity':body['source_identity'],
        'json':{'path':'revisions/0001.json','sha256':report._sha(raw)},
        'md':{'path':'revisions/0001.md','sha256':report._sha(md)}}
    (folder/'current.json').write_bytes(snapshot.json_bytes(pointer))
    delivery={'kind':'MAIN','report_id':body['report_id'],'revision':1,'job_id':report.JOB_ID,
        'window':body['window'],'source_identity':body['source_identity'],
        'artifact':{'json_sha256':report._sha(raw),'md_sha256':report._sha(md),
                    'seal_sha256':report._sha((folder/'seal.json').read_bytes())},'message_sha256':report._sha(md)}
    (folder/'delivery.json').write_bytes(snapshot.json_bytes(delivery));(folder/'delivery_message.md').write_bytes(md)
    return folder,body,raw,md,delivery


class Compatibility(unittest.TestCase):
    def original(self):
        raw=(HERE/'fixtures/runtime-return-825a.json').read_bytes()
        self.assertEqual(len(raw),9756)
        self.assertEqual(hashlib.sha256(raw).hexdigest(),'ab25aba4c651bdfd5963b49c99048e6113bbe12eb85cad1fd2726e0518e0f9d7')
        return json.loads(raw)

    def test_actual_runtime_original_accepts_original_wire_identity_context_only(self):
        doc=self.original()
        self.assertNotEqual(doc['response_sha256'],snapshot.digest(doc['response']))
        with tempfile.TemporaryDirectory() as root:
            item=read_runtime(root,doc)
            self.assertEqual(item['status'],'SOURCE_REPORTED_OBSERVATION')
            self.assertIsNone(item['known_at']);self.assertIsNone(item['event_at'])
            self.assertFalse(item['independent_acceptance']);self.assertFalse(item['changes_canonical_metrics'])

    def test_pretty_digest_is_not_alternative_runtime_identity(self):
        doc=self.original();doc['response_sha256']=snapshot.digest(doc['response'])
        with tempfile.TemporaryDirectory() as root:
            item=read_runtime(root,doc);self.assertEqual(item['status'],'SOURCE_UNAVAILABLE')
            self.assertIsNone(item['value'])

    def test_inner_snapshot_drift_rejected_even_with_recomputed_envelope(self):
        doc=self.original();doc['response']['snapshot']['coverage_scope']='SYNTHETIC_DRIFT'
        doc['response_sha256']=evidence.runtime_state_v1_digest(doc['response'])
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(read_runtime(root,doc)['status'],'SOURCE_UNAVAILABLE')

    def test_exact_historical_front_and_md_ready_without_rewrite(self):
        with tempfile.TemporaryDirectory() as root:
            folder,body,raw,md,_=historical(root)
            with self.assertRaisesRegex(ValueError,'OWNER_FIRST_SCREEN_JSON_DRIFT'):report.render_markdown(body)
            ready=report.read_ready(folder,snapshot.stamp(END))
            self.assertIsNotNone(ready);self.assertEqual(ready[0],body);self.assertEqual(ready[1],md)
            self.assertEqual((folder/'revisions/0001.json').read_bytes(),raw)
            self.assertEqual((folder/'revisions/0001.md').read_bytes(),md)

    def test_historical_front_has_no_unbound_renderer_bypass(self):
        with tempfile.TemporaryDirectory() as root:
            folder,_,_,_,_=historical(root);(folder/'delivery.json').unlink()
            self.assertIsNone(report.read_ready(folder,snapshot.stamp(END)))

    def test_existing_delivery_identity_wrong_source_report_revision_or_hash_still_refused(self):
        for key,value in [('source_identity','0'*64),('report_id','wrong'),('revision',True),
                          ('revision',2),('message_sha256','0'*64)]:
            with self.subTest(key=key,value=value),tempfile.TemporaryDirectory() as root:
                folder,_,_,_,delivery=historical(root);delivery[key]=value
                (folder/'delivery.json').write_bytes(snapshot.json_bytes(delivery))
                self.assertIsNone(report.read_ready(folder,snapshot.stamp(END)))

    def test_other_renderer_failure_is_not_historical_custody_permission(self):
        with tempfile.TemporaryDirectory() as root:
            folder,*_=historical(root)
            with patch.object(report,'render_markdown',side_effect=ValueError('DIFFERENT_BOUNDARY_FAILURE')):
                self.assertIsNone(report.read_ready(folder,snapshot.stamp(END)))

    def test_unknown_front_schema_or_inner_identity_not_legacy_permission(self):
        for field,value in [('schema','quant-fabric/owner-first-screen/99'),
                            ('source_identity','0'*64),('report_id','wrong'),('revision',True)]:
            with self.subTest(field=field),tempfile.TemporaryDirectory() as root:
                folder,body,_,_,delivery=historical(root);body['owner_first_screen'][field]=value
                raw=snapshot.json_bytes(body);(folder/'revisions/0001.json').write_bytes(raw)
                pointer=json.loads((folder/'current.json').read_bytes())
                pointer['json']['sha256']=report._sha(raw);delivery['artifact']['json_sha256']=report._sha(raw)
                (folder/'current.json').write_bytes(snapshot.json_bytes(pointer))
                (folder/'delivery.json').write_bytes(snapshot.json_bytes(delivery))
                self.assertIsNone(report.read_ready(folder,snapshot.stamp(END)))


if __name__=='__main__':unittest.main(verbosity=2)
