"""Resume the observed never-started R187 container without replaying completed steps."""
import base64
import contextlib
import copy
import importlib.util
import io
import json
from pathlib import Path
import plistlib
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1] / 'deploy/owner_r187'


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / (name + '.py'))
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def need(ok, reason):
    if not ok: raise RuntimeError(reason)


def encoded(value):
    return base64.b64encode((json.dumps(value,sort_keys=True,separators=(',',':'))+'\n').encode()).decode()


class FailedStartResume(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.mini = load('R187_MINI_SOURCE_REPAIR')
        self.owner = load('OWNER_R187_COORDINATED_ADOPT')
        self.hub = load('R187_OWNER_HUB_COORDINATE')
        self.mini.OUT = self.owner.OUT = self.hub.WORK = self.root

    def mini_fixture(self):
        m = self.mini; m.NEW = self.root / 'release'; m.NEW.mkdir()
        (m.NEW / 'runtime-state').mkdir()
        (m.NEW / 'resident_host.py').write_bytes(b'fixed host')
        cfg = {'host_tool_sha256':m.sha(b'fixed host'), 'container_name':'fixed-new',
               'mount_contract':{'/qf/runtime':['source',False]},
               'mount_subpaths':{'/qf/runtime':'runtime'},
               'guest_env':{'QF_NATIVE_TEST_POLICY_SHA256':'policy-pin'}}
        raw = json.dumps(cfg).encode(); (m.NEW / 'RESIDENT_FIXED.json').write_bytes(raw)
        m.NEW_CONFIG = m.sha(raw)
        self.control = {'schema_version':1, 'pause_new':False, 'pause_upload':False}
        self.current = {'control':encoded(self.control), 'job_count':96,
                        'identity_sha256':'same-identity', 'input_version':'same-input'}
        intent = json.dumps({'mini':{'current':self.current},'forward_outbox_before':{'rows':[]}}).encode()
        (self.root / 'OWNER_R187_RESUME_INTENT.json').write_bytes(intent)
        m.FAILED_START_INTENT = m.sha(intent)
        self.plist = self.root / 'resident.plist'
        self.plist.write_bytes(plistlib.dumps({'ProgramArguments':['python','-I','-B',
            str(m.NEW / 'resident_host.py'),'run','--config-sha256',m.NEW_CONFIG]}))
        self.host = m.NEW / 'runtime-state/HOST_STATE.json'
        self.host.write_text(json.dumps({'state':'HOLD_INSPECT_NO_RESTART',
            'reason':'post_client_exit_transition_unknown','container_id':m.NEW_ID,'generation':7}))
        m.FAILED_HOST_STATE = m.sha(self.host.read_bytes())
        self.observed = {'control':dict(self.control,pause_new=True),
                         'policy':'policy-pin','model':m.MODEL_CONFIG,'forward_outbox':[]}
        self.old = {'State':{'Status':'exited','ExitCode':0,'Running':False}}
        self.new = {'State':{'Status':'created','Running':False},'Name':'/fixed-new',
            'Mounts':[{'Destination':'/qf/runtime','Name':'source','RW':False}],
            'HostConfig':{'Mounts':[{'Target':'/qf/runtime','VolumeOptions':{'Subpath':'runtime'}}]}}
        self.b = {'PLIST':self.plist,'need':need,'DOCKER':['docker'],'PYTHON':'python',
            'wire':lambda value:(json.dumps(value,sort_keys=True,separators=(',',':'))+'\n').encode(),
            'DATA_VOLUME':'data','IMAGE':'fixed-image','control':Mock(),'mounted_probe':Mock(),
            'inspect':Mock(side_effect=lambda cid: self.old if cid == m.OLD_ID else self.new),
            'call':Mock(side_effect=lambda *a,**kw: json.dumps(self.observed)),
            'probe':Mock(),'boundary':Mock(return_value=True)}
        return patch.object(m,'base',return_value=self.b), patch.object(
            m,'source_volume_precheck',return_value={'state':'SOURCE_VOLUME_READONLY_READY'})

    def test_failed_start_precheck_rejects_changed_intent_and_live_state(self):
        bp, assets = self.mini_fixture()
        with bp, assets:
            check = self.mini.failed_start_precheck()
            self.assertTrue(check['resume_existing'])
            before = self.host.read_bytes()
            for defect, code in (('new_running','PARTIAL_SWITCH_STATE_CHANGED'),
                                  ('mount','PARTIAL_SWITCH_MOUNTS_CHANGED'),
                                  ('control','PARTIAL_SWITCH_DATA_CHANGED'),
                                  ('outbox','PARTIAL_SWITCH_DATA_CHANGED'),
                                  ('host','ORIGINAL_HOST_FAILURE_CHANGED'),
                                  ('intent','ORIGINAL_RESUME_INTENT_CHANGED')):
                with self.subTest(defect=defect):
                    old_new, old_observed = copy.deepcopy(self.new), copy.deepcopy(self.observed)
                    original = (self.root/'OWNER_R187_RESUME_INTENT.json').read_bytes()
                    if defect == 'new_running': self.new['State'].update(Status='running',Running=True)
                    elif defect == 'mount': self.new['Mounts'][0]['RW'] = True
                    elif defect == 'control': self.observed['control']['pause_upload'] = True
                    elif defect == 'outbox': self.observed['forward_outbox'] = ['research-01-forward-before-stop.queued']
                    elif defect == 'host':
                        state=json.loads(before);state['generation']+=1;self.host.write_text(json.dumps(state))
                    else: (self.root/'OWNER_R187_RESUME_INTENT.json').write_bytes(b'changed')
                    with self.assertRaisesRegex(RuntimeError,code):
                        self.mini.failed_start_precheck()
                    self.new, self.observed = old_new, old_observed
                    self.host.write_bytes(before)
                    (self.root/'OWNER_R187_RESUME_INTENT.json').write_bytes(original)
            self.b['control'].assert_not_called(); self.b['mounted_probe'].assert_not_called()

    def test_repair_resumes_only_the_failed_host_and_restores_same_task_control(self):
        bp, assets = self.mini_fixture()
        with bp, assets:
            check = self.mini.failed_start_precheck(); original_intent = (
                self.root/'OWNER_R187_RESUME_INTENT.json').read_bytes()
            self.b['call'].reset_mock()
            loaded = dict(self.current,source_commit=self.mini.NEW_SOURCE,
                          control=encoded(dict(self.control,pause_new=True)))
            self.new['State'].update(Status='running',Running=True)
            self.b['probe'].return_value = loaded
            atomic = Mock()
            with patch.object(self.mini,'failed_start_precheck',return_value=check), \
                 patch.object(self.mini,'precheck',side_effect=AssertionError('old switch repeated')), \
                 patch.object(self.mini.runpy,'run_path',return_value={'atomic':atomic}):
                result = self.mini.repair(check,emit=Mock())
            self.assertTrue(result['completed_stages_not_repeated'])
            command = self.b['call'].call_args.args[0]
            self.assertEqual(self.b['call'].call_count,1)
            self.assertEqual(command[:2],['/bin/launchctl','kickstart'])
            self.b['mounted_probe'].assert_not_called()
            self.b['control'].assert_called_once_with(self.mini.NEW_ID,
                base64.b64decode(loaded['control']),base64.b64decode(self.current['control']))
            atomic.assert_called_once()
            self.assertEqual(atomic.call_args.args[1]['generation'],7)
            self.assertEqual((self.root/'OWNER_R187_RESUME_INTENT.json').read_bytes(),original_intent)

    def test_restarted_task_identity_or_control_change_cannot_be_unpaused(self):
        bp, assets = self.mini_fixture()
        with bp, assets:
            check = self.mini.failed_start_precheck(); self.new['State'].update(Status='running',Running=True)
            for defect in ('identity_sha256','control'):
                loaded = dict(self.current,source_commit=self.mini.NEW_SOURCE,
                              control=encoded(dict(self.control,pause_new=True)))
                loaded[defect] = ('changed' if defect == 'identity_sha256' else
                    encoded(dict(self.control,pause_new=True,pause_upload=True)))
                self.b['probe'].return_value = loaded; self.b['control'].reset_mock()
                with self.subTest(defect=defect), \
                     patch.object(self.mini,'failed_start_precheck',return_value=check), \
                     patch.object(self.mini.runpy,'run_path',return_value={'atomic':Mock()}):
                    with self.assertRaises(RuntimeError): self.mini.finish_failed_start(check,emit=Mock())
                self.b['control'].assert_not_called()

    def test_existing_owner_intent_and_error_log_are_preserved_on_resume(self):
        m = self.owner
        intent = self.root/'OWNER_R187_RESUME_INTENT.json'; intent.write_bytes(b'original intent')
        old_log = self.root/'OWNER_R187_HUB_RESUME.stderr'; old_log.write_bytes(b'original failure')
        with patch.object(m,'resume_precheck',return_value={'resume_existing':True}), \
             patch.object(m,'original',return_value={}),patch.object(m,'record') as record, \
             patch.object(m.subprocess,'Popen',side_effect=RuntimeError('MOCK_SESSION_BOUNDARY')) as child:
            with self.assertRaisesRegex(RuntimeError,'MOCK_SESSION_BOUNDARY'): m.adopt(continuation=True)
        child.assert_called_once(); record.assert_not_called()
        self.assertEqual(intent.read_bytes(),b'original intent')
        self.assertEqual(old_log.read_bytes(),b'original failure')

    def test_record_cannot_replace_existing_intent(self):
        p = self.root/'OWNER_R187_RESUME_INTENT.json'; p.write_bytes(b'original')
        with self.assertRaises(FileExistsError): self.owner.record(p.name,{'replacement':True})
        self.assertEqual(p.read_bytes(),b'original')

    def test_later_local_stage_stops_before_remote_or_mutation(self):
        m = self.owner; (self.root/'OWNER_R187_COORDINATED_INTENT.json').write_bytes(b'original')
        with patch.object(m,'sha',return_value='2d8a668f4c2e679265c43d4c452b79c17d51ae12562f4657eee661669cbaba09'), \
             patch.object(m,'original') as original,patch.object(m.subprocess,'run') as remote:
            for name in ('OWNER_R187_ORIGINAL_FORWARD_RECEIPT.json','OWNER_R187_COORDINATED_RESULT.json'):
                p = self.root/name; p.write_bytes(b'completed stage')
                with self.assertRaisesRegex(RuntimeError,'LATER_LOCAL_STAGE_EXISTS_INSPECT_NO_REPLAY'):
                    m.resume_precheck()
                self.assertEqual(p.read_bytes(),b'completed stage'); p.unlink()
            original.assert_not_called(); remote.assert_not_called()

    def test_existing_hub_intent_is_not_reemitted_or_hold_repeated(self):
        h = self.hub; p = self.root/'R187_RESUME_INTENT.json'; p.write_bytes(b'original hub intent')
        g = {'CFGDIR':self.root,'existing_lock':lambda p:contextlib.nullcontext(17),
             'window':Mock(),'event':Mock(),'hold_before_post':Mock(),'finish_after_post':Mock()}
        with patch.object(h,'recover_held',return_value={'public':{},'api':{}}), \
             patch.object(h,'ready_frame',return_value={}),patch.object(h,'api_adopt') as api, \
             patch.object(h,'read_publication',side_effect=RuntimeError('MOCK_READ_BOUNDARY')), \
             contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError,'MOCK_READ_BOUNDARY'): h.resume(g)
        g['event'].assert_called_once_with(self.root,'R187_RESUME_R254_INTENT',{})
        for key in ('hold_before_post','finish_after_post'): g[key].assert_not_called()
        api.assert_not_called(); self.assertEqual(p.read_bytes(),b'original hub intent')

    def test_hub_later_stage_or_r254_intent_requires_inspect_before_any_replay(self):
        h = self.hub; (self.root/'R187_RESUME_INTENT.json').write_bytes(b'original hub intent')
        g = {'before_post_meta':lambda:({'work':str(self.root)},'meta-pin'),
             'read':Mock(return_value=b'original'),'META_NAME':'PREPARED_META.json',
             'verify_release':Mock(),'event':Mock()}
        pins = ['ae2743688e6f51239bda69877404a59521cb2dde38bcaed693608789a2467710',
                '7d9310708f875501f920db16fcc807115f60f3a5677aa22b29ee02d9b8554b88',
                'd6b538fbcc7defe3e897beb7f6013b1d8b8cfccd6a202eed0fd2c60f3ce87391']
        for name, reason in (('APPLIED.json','LATER_STAGE_EXISTS_INSPECT_NO_REPLAY'),
                             ('R187_RESUME_R254_INTENT.json','R254_ALREADY_ATTEMPTED_INSPECT')):
            p = self.root/name; p.write_bytes(b'completed original')
            with self.subTest(name=name),patch.object(h,'helper_source'),patch.object(h,'sha',side_effect=pins):
                with self.assertRaisesRegex(RuntimeError,reason): h.recover_held(g)
            self.assertEqual(p.read_bytes(),b'completed original'); p.unlink()
        g['verify_release'].assert_not_called(); g['event'].assert_not_called()

    def test_r254_failure_is_separate_from_original_failure(self):
        h = self.hub; (self.root/'R187_RESUME_R254_INTENT.json').write_bytes(b'r254 attempt')
        old = self.root/'R187_HUB_RESUME_FAILED_INSPECT_ONLY.json'; old.write_bytes(b'original failure')
        g = {'event':Mock()}
        with patch.object(h,'load_operator',return_value=g), \
             patch.object(h,'resume',side_effect=RuntimeError('NEW_ATTEMPT_FAILED')), \
             patch.object(h.sys,'argv',['coordinator','--resume']),contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(h.main(),1)
        g['event'].assert_called_once_with(self.root,'R187_HUB_RESUME_R254_FAILED_INSPECT_ONLY',
            {'error_code':'NEW_ATTEMPT_FAILED','old_parent_auto_restart':False})
        self.assertEqual(old.read_bytes(),b'original failure')


if __name__ == '__main__': unittest.main()
