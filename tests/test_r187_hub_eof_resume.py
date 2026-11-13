"""Only the inspected publication EOF may resume; completed stages never replay."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

SOURCE=Path(__file__).resolve().parents[1]/'deploy/owner_r187/R187_OWNER_HUB_COORDINATE.py'


class NextReadOnlyCheck(Exception):pass


class HubEofResume(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        spec=importlib.util.spec_from_file_location('hub_eof_resume',SOURCE)
        self.h=importlib.util.module_from_spec(spec);spec.loader.exec_module(self.h);self.h.WORK=self.root
        self.meta=dict(work=str(self.root),old_run_id='live-8dca95d18e72df5902097e1eaaa79ef8',
            source_commit=self.h.FIXED['source_commit'],release='inert-release',manifest_sha256='manifest',profile_sha256='profile')
        pins=('ae2743688e6f51239bda69877404a59521cb2dde38bcaed693608789a2467710',
              '7d9310708f875501f920db16fcc807115f60f3a5677aa22b29ee02d9b8554b88',
              'd6b538fbcc7defe3e897beb7f6013b1d8b8cfccd6a202eed0fd2c60f3ce87391')
        self.pins={}
        for name,pin in zip(('ADOPTION_INTENT','BEFORE_POST_PARENT_HELD','R187_API_LOADED_BEFORE_MINI'),pins):
            raw=('synthetic original '+name).encode();(self.root/(name+'.json')).write_bytes(raw);self.pins[raw]=pin
        self.prior=dict(api_repeated=False,atUTC='2026-11-13T09:20:34.878688+00:00',
            old_run=self.meta['old_run_id'],parent_or_child_restarted=False,source_commit=self.meta['source_commit'],
            state='ORIGINAL_OWNER_HOLD_RECOVERED_READONLY')
        self.failure=dict(atUTC='2026-11-13T09:21:31.790259+00:00',
            error_code='PUBLICATION_EOF_INSPECT_NO_REPLAY',old_parent_auto_restart=False)
        self.write('R187_RESUME_INTENT',self.prior);self.write('R187_HUB_RESUME_FAILED_INSPECT_ONLY',self.failure)
        self.g={'before_post_meta':lambda:(self.meta,'meta-pin'),'read':lambda p,**kw:Path(p).read_bytes(),
            'META_NAME':'FUTURE_DYNAMIC_META.json','verify_release':Mock(side_effect=NextReadOnlyCheck),
            'event':Mock(side_effect=AssertionError('original event rewritten'))}

    def write(self,name,value):
        (self.root/(name+'.json')).write_text(json.dumps(value,sort_keys=True)+'\n')

    def snapshot(self):return {p.name:p.read_bytes()for p in self.root.iterdir()}

    def r254(self):
        self.write('R187_RESUME_R254_INTENT',dict(self.prior,atUTC='2026-11-13T12:05:56.637942+00:00'))
        self.write('R187_HUB_RESUME_R254_FAILED_INSPECT_ONLY',dict(self.failure,atUTC='2026-11-13T12:06:59.145635+00:00'))

    def recover(self):
        # Existing original-hold hashes are fixed synthetic inputs; all resume
        # records and filesystem stage decisions exercise the actual reader.
        with patch.object(self.h,'helper_source'),patch.object(self.h,'sha',side_effect=lambda b:self.pins[b]):
            return self.h.recover_held(self.g)

    def test_original_and_inspected_r254_eof_reach_remaining_readonly_checks_unchanged(self):
        for existing in (False,True):
            if existing:self.r254()
            before=self.snapshot();self.g['verify_release'].reset_mock()
            with self.subTest(r254=existing),self.assertRaises(NextReadOnlyCheck):self.recover()
            self.g['verify_release'].assert_called_once();self.g['event'].assert_not_called()
            self.assertEqual(self.snapshot(),before)

    def test_changed_failure_or_intent_is_not_general_retry_permission(self):
        self.r254()
        cases=[('R187_HUB_RESUME_R254_FAILED_INSPECT_ONLY',{'error_code':'UNKNOWN_POST_RESULT'}),
            ('R187_HUB_RESUME_R254_FAILED_INSPECT_ONLY',{'atUTC':'2026-11-13T12:07:00+00:00'}),
            ('R187_HUB_RESUME_R254_FAILED_INSPECT_ONLY',{'old_parent_auto_restart':0}),
            ('R187_RESUME_R254_INTENT',{'old_run':'different-run'}),
            ('R187_RESUME_R254_INTENT',{'source_commit':'0'*40}),
            ('R187_RESUME_R254_INTENT',{'api_repeated':True}),
            ('R187_RESUME_R254_INTENT',{'parent_or_child_restarted':0})]
        for name,delta in cases:
            self.r254();p=self.root/(name+'.json');self.write(name,dict(json.loads(p.read_bytes()),**delta));before=self.snapshot()
            with self.subTest(delta=delta),self.assertRaisesRegex(RuntimeError,'R254_RESUME_FAILURE_CHANGED'):self.recover()
            self.assertEqual(self.snapshot(),before)
        self.g['verify_release'].assert_not_called();self.g['event'].assert_not_called()

    def test_incomplete_or_orphaned_attempt_refuses(self):
        for missing in ('R187_RESUME_R254_INTENT','R187_HUB_RESUME_R254_FAILED_INSPECT_ONLY','R187_RESUME_INTENT'):
            self.write('R187_RESUME_INTENT',self.prior);self.r254();(self.root/(missing+'.json')).unlink();before=self.snapshot()
            with self.subTest(missing=missing),self.assertRaisesRegex(RuntimeError,'R254_RESUME_(STAGE_INCOMPLETE|WITHOUT_ORIGINAL)_INSPECT'):
                self.recover()
            self.assertEqual(self.snapshot(),before)
        self.g['verify_release'].assert_not_called()

    def test_later_stages_refuse_before_old_or_r254_resume(self):
        stages=('R187_EXACT_PUBLICATION_RECEIVED.json','FUTURE_DYNAMIC_META.json',
            'PREPARED_NATIVE_LIVE_RUNTIME.json','PREPARATION_RESULT.json','FAILED_POST_INSPECT_ONLY.json',
            'QUIET_COMMIT_INTENT.json','SQL_COMMITTED.json','SELECTION_COMMITTED.json',
            'START_FENCE_CLEAR_INTENT.json','FAILED_INSPECT_ONLY.json','APPLIED.json')
        for existing in (False,True):
            if existing:self.r254()
            for name in stages:
                p=self.root/name;p.write_bytes(b'unknown completed or attempted stage');before=self.snapshot()
                with self.subTest(r254=existing,stage=name),self.assertRaisesRegex(RuntimeError,'LATER_STAGE_EXISTS_INSPECT_NO_REPLAY'):
                    self.recover()
                self.assertEqual(self.snapshot(),before);p.unlink()
        self.g['verify_release'].assert_not_called();self.g['event'].assert_not_called()

    def test_wait_reuses_existing_intents_and_failure_without_hold_or_api(self):
        self.r254();before=self.snapshot();p0={'public':{'state':'held'},'api':{}}
        g=dict(self.g,CFGDIR=self.root,existing_lock=lambda p:contextlib.nullcontext(17),window=Mock(),
            hold_before_post=Mock(),prepare=Mock(),finish_after_post=Mock())
        with patch.object(self.h,'recover_held',return_value=p0),patch.object(self.h,'ready_frame',return_value={'state':'HUB_HELD_READY_FOR_MINI'}),\
             patch.object(self.h,'read_publication',side_effect=RuntimeError('PUBLICATION_EOF_INSPECT_NO_REPLAY'))as wait,\
             patch.object(self.h,'api_adopt')as api,patch.object(self.h,'exact_receipt')as receipt,\
             contextlib.redirect_stdout(io.StringIO())as output:
            with self.assertRaisesRegex(RuntimeError,'PUBLICATION_EOF_INSPECT_NO_REPLAY'):self.h.resume(g)
        self.assertEqual(json.loads(output.getvalue())['state'],'HUB_HELD_READY_FOR_MINI');wait.assert_called_once()
        for f in (g['event'],g['hold_before_post'],g['prepare'],g['finish_after_post'],api,receipt):f.assert_not_called()
        self.assertEqual(self.snapshot(),before)


if __name__=='__main__':unittest.main()
