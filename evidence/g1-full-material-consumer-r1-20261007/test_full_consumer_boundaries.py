"""New adapter boundaries only. Tiny artificial parser fixtures are NOT data.

Never create a synthetic 9984-row archive or claim real full-history consumption.
The actual CLI's fixed input pins cannot accept these artificial zip fixtures.
"""
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
import pandas as pd

import consume_full_material as c


def parser_fixture(change=None):
    # Two-row geometry/parser branch fixture; not a candidate or research run.
    contents={};components=[]
    for role in ('ohlcv','mark','funding'):
        rows=[[1,10,11,9,10,1],[2,10,11,9,10,1]]
        if role=='mark' and change:change(rows)
        raw=c.encode(rows);name=role+'.json';contents[name]=raw
        components.append({'component':role,'artifact_path':name,'sha256':c.sha(raw),'byte_size':len(raw),'row_count':2})
    manifest={'components':components};raw=c.encode(manifest);buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,'w') as z:
        z.writestr('manifest.json',raw)
        for name,body in contents.items():z.writestr(name,body)
    return buffer.getvalue(),manifest,raw


class FullConsumerBoundaries(unittest.TestCase):
    def test_missing_real_archive_is_precise_incomplete_without_fake_rows(self):
        job=c.parse((c.HERE/'input-job.json').read_bytes())
        with tempfile.TemporaryDirectory() as root:
            before=list(Path(root).rglob('*'));r=c.consume(Path(root).resolve(),job)
            self.assertEqual(r['outcome'],'INCOMPLETE_REQUIRED_ORIGINAL')
            self.assertEqual(r['missing_reference'],job['archive_reference'])
            self.assertFalse(r['full_history_consumed']);self.assertEqual(r['calls'],[])
            self.assertEqual(r['provider_worker_calls'],0);self.assertEqual(r['read_references'],[])
            self.assertEqual(list(Path(root).rglob('*')),before)

    def test_alternate_small_archive_cannot_replace_fixed_real_scope(self):
        job=c.parse((c.HERE/'input-job.json').read_bytes());job['archive_reference']['sha256']='0'*64
        with tempfile.TemporaryDirectory() as root:
            r=c.consume(Path(root).resolve(),job)
            self.assertEqual(r['outcome'],'REJECTED');self.assertEqual(r['reason'],'full_material:FIXED_INPUT_JOB')
            self.assertEqual(r['read_references'],[]);self.assertFalse(r['full_history_consumed'])

    def test_full_mark_geometry_includes_every_retained_row(self):
        self.assertEqual(len(c.full_members(*parser_fixture())['mark']),2)
        for change in (lambda rows:rows[0].__setitem__(3,0),lambda rows:rows[0].__setitem__(5,-1)):
            with self.subTest(change=change):
                with self.assertRaisesRegex(ValueError,'FULL_MARK_GEOMETRY'):c.full_members(*parser_fixture(change))

    def test_duplicate_zip_member_and_embedded_manifest_drift_fail_closed(self):
        bundle,m,raw=parser_fixture()
        target=io.BytesIO(bundle)
        with zipfile.ZipFile(target,'a') as z:z.writestr('extra.json',b'[]')
        with self.assertRaisesRegex(ValueError,'ZIP_INVENTORY'):c.full_members(target.getvalue(),m,raw)
        with self.assertRaisesRegex(ValueError,'EMBEDDED_MANIFEST'):c.full_members(bundle,m,raw+b'\n')

    def test_existing_48_row_execution_is_never_full_startup_ready(self):
        # Reuse already-computed actual preview vectors; no renderer rerun.
        prior=c.HERE.parent/'source24-native-request-r1-20261007/preview-execution.json'
        raw=prior.read_bytes()
        self.assertEqual(c.sha(raw),'ff9b2d9d7b9e805af254b2bdf0e15842e666c3581ab77c879db9c272299f1d7b')
        rows=json.loads(raw);frame=pd.DataFrame([{'timestamp_ms':r['timestamp_ms'],**r['features'],**r['signals']} for r in rows])
        contract=c.parse((c.HERE/'execution-contract.json').read_bytes())
        r=c.execution_summary(frame,contract,rows[0]['timestamp_ms'],rows[-1]['timestamp_ms']+c.HOUR)
        self.assertEqual(r['input_rows'],48);self.assertEqual(r['eligible_all_feature_rows'],0)
        self.assertTrue(all(x['after_startup_window_finite_events']==0 for x in r['signals'].values()))
        self.assertEqual(r['entry_trigger_diagnostic'],'NO_ELIGIBLE_ENTRY_PREDICATES')

    def test_eligibility_masks_startup_window_and_feature_missing_independently(self):
        # Four scalar summary rows only; no price series/DSL/parameter search.
        contract={'startup_candle_count':2,'features':[{'name':'x'}]}
        frame=pd.DataFrame({'timestamp_ms':[0,1,2,3],'x':[1.,1.,1.,1.],
            'enter_long':[1,1,1,1],'enter_short':[0,0,0,0],'exit_long':[0,0,0,0],'exit_short':[0,0,0,0]})
        r=c.execution_summary(frame,contract,1,3)
        self.assertEqual(r['after_startup_window_rows'],1);self.assertEqual(r['eligible_all_feature_rows'],1)
        self.assertEqual(r['signals']['enter_long']['raw_predicate_events'],4)
        self.assertEqual(r['signals']['enter_long']['after_startup_window_finite_events'],1)
        frame.loc[2,'x']=float('nan')
        with self.assertRaisesRegex(ValueError,'ENTRY_WITH_MISSING_FEATURES'):c.execution_summary(frame,contract,1,3)

    def test_parent_template_does_not_invent_actual_trial_or_grant(self):
        p=c.parent_gap({'context':{'parent_lineage':None,'parent_trial':None,'parent_evidence_refs':[]}},
            {'task_id':'SYNTHETIC_NOT_DISPATCHED','params':{'parent_lineage':'template-only'}})
        self.assertTrue(p['missing_actual_parent_binding']);self.assertIsNone(p['actual_context_parent_trial'])
        self.assertFalse(p['construction_requires_own_future_signature']);self.assertFalse(p['owner_text_or_template_is_grant'])


if __name__=='__main__':unittest.main(verbosity=2)
