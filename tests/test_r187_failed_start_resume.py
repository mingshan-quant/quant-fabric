"""Resume the observed pre-key R257 failure without replaying completed R187 steps."""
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
from real_stdin import real_stdin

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
        self.model_raw = b'unchanged synthetic model config'
        m.MODEL_CONFIG = m.sha(self.model_raw)
        before_policy = json.dumps({'source_manifest_sha256':'a'*64,'policy':'unchanged'}).encode()
        self.policy_raw = json.dumps({'source_manifest_sha256':'b'*64,'policy':'unchanged'}).encode()
        for name,raw in (('R257_EXECUTION_PROBE/NATIVE_TEST_BINDING_R257.json',before_policy),
                         ('R258_ENTRYPOINT_REPAIR/NATIVE_TEST_BINDING_R258.json',self.policy_raw),
                         ('R187_MINI_FIXED_CANDIDATE/forward-model-public-config.json',self.model_raw)):
            path=self.root/name;path.parent.mkdir(exist_ok=True);path.write_bytes(raw)
        cfg = {'host_tool_sha256':m.sha(b'fixed host'), 'container_name':'fixed-new',
               'mount_contract':{'/qf/runtime':['qf-r55-mini-source-r257',False],'/qf/runtime/config':['qf-r55-mini-config-r257',False]},
               'mount_subpaths':{'/qf/runtime':'runtime','/qf/runtime/config':''},
               'source_commit':'a'*40,'host_source_commit':'a'*40,'source_manifest_sha256':'a'*64,
               'config_dependency':{'volume':'qf-r55-mini-config-r257','filename':'qfthin_bt.json'},
               'guest_env':{'QF_NATIVE_TEST_POLICY_SHA256':m.sha(before_policy),
                   'QF_NATIVE_SOURCE_COMMIT':'a'*40,'QF_NATIVE_SOURCE_TAG':'release',
                   'QF_NODE_SOURCE_MANIFEST_SHA256':'a'*64}}
        self.prior_cfg = cfg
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
        self.host.write_text(json.dumps({'state':'BOUNDED_RESTART_PENDING',
            'reason':'known_container_exit_1_original_loop_recovery_required','container_id':m.NEW_ID,'generation':7}))
        m.FAILED_HOST_STATE = m.sha(self.host.read_bytes())
        self.observed = {'control':dict(self.control,pause_new=True),
                         'policy':m.sha(before_policy),'model':m.MODEL_CONFIG,'forward_outbox':[]}
        self.old = {'State':{'Status':'exited','ExitCode':0,'Running':False}}
        self.new = {'State':{'Status':'exited','ExitCode':1,'Running':False},'Name':'/fixed-new','Image':'fixed-image',
            'Mounts':[{'Destination':k,'Name':v[0],'RW':v[1]}for k,v in cfg['mount_contract'].items()],
            'Config':dict(Cmd=['fixed-entry'],Entrypoint=['python'],User='1000:1000',OpenStdin=True,Tty=False),
            'HostConfig':{'Mounts':[{'Target':k,'VolumeOptions':{'Subpath':v}}for k,v in cfg['mount_subpaths'].items()],
                'NetworkMode':'bridge','ReadonlyRootfs':True,'Privileged':False,'CapDrop':['ALL'],
                'RestartPolicy':{'Name':'no'},'Memory':4096,'NanoCpus':2,'PidsLimit':128}}
        m.TARGET = self.root/'probe-target';m.TARGET.mkdir();m.TARGET_ID='synthetic-target';m.TARGET_SOURCE='b'*40
        host = b'def configuration_probe(c):\n return c["config_dependency"], "SYNTHETIC_FIXED_CONFIG_PROBE"\n'
        (m.TARGET/'resident_host.py').write_bytes(host)
        descriptor=json.dumps({'commands':[['docker','create','synthetic-target']]}).encode()
        (m.TARGET/'PREPARE_COMMANDS.json').write_bytes(descriptor)
        target=copy.deepcopy(cfg);target.update(container_name='synthetic-target',source_commit=m.TARGET_SOURCE,
            host_source_commit=m.TARGET_SOURCE,source_manifest_sha256='b'*64,host_tool_sha256=m.sha(host),
            creation_commands_sha256=m.sha(descriptor),host_source_tag=m.TARGET.name)
        target['mount_contract']['/qf/runtime']=['qf-r55-mini-source-r258',False]
        target['guest_env'].update(QF_NATIVE_SOURCE_COMMIT=m.TARGET_SOURCE,QF_NATIVE_SOURCE_TAG=m.TARGET.name,
            QF_NODE_SOURCE_MANIFEST_SHA256='b'*64,QF_NATIVE_TEST_POLICY_SHA256=m.sha(self.policy_raw))
        self.target_cfg=target
        raw=json.dumps(target).encode();(m.TARGET/'RESIDENT_FIXED.json').write_bytes(raw);m.TARGET_CONFIG=m.sha(raw)
        (m.TARGET/'ADOPTED_CONTAINER.json').write_text(json.dumps(dict(container_id=m.TARGET_ID,
            creation_commands_sha256=m.sha(descriptor))))
        self.target=copy.deepcopy(self.new);self.target['Name']='/synthetic-target'
        self.target['State']={'Status':'created','Running':False}
        self.target['Mounts']=[{'Destination':k,'Name':v[0],'RW':v[1]}for k,v in target['mount_contract'].items()]
        self.target['Config']['Env']=[k+'='+v for k,v in target['guest_env'].items()]
        self.new['Id']=m.NEW_ID;self.target['Id']=m.TARGET_ID
        self.new['Config']['Env']=[k+'='+v for k,v in cfg['guest_env'].items()]
        for container,definition in ((self.new,cfg),(self.target,target)):
            for mount in container['HostConfig']['Mounts']:
                mount['Source']=definition['mount_contract'][mount['Target']][0]
        self.trace=[];self.public_config_result=b'FIXED_PUBLIC_CONFIG_VERIFIED'
        self.launch_loaded=('gui/501/com.quant-fabric.research01 = {\n'
            '\tactive count = 0\n\tstate = not running\n\targuments = {\n\t\t'
            +str(m.NEW/'resident_host.py')+'\n\t\t'+m.NEW_CONFIG+'\n\t}\n}\n').encode()
        self.launch_missing=Mock(returncode=113,stdout=b'',
            stderr=b'Bad request.\nCould not find service "com.quant-fabric.research01" in domain for user gui: 501\n')
        self.unload_print=patch.object(m.subprocess,'run',return_value=self.launch_missing)
        self.unload=self.unload_print.start();self.addCleanup(self.unload_print.stop)
        def call(argv,*a,**kw):
            if argv[:2]==['/bin/launchctl','bootout']:self.trace.append('bootout');return ''
            if argv[:2]==['/bin/launchctl','bootstrap']:
                self.trace.append('bootstrap');self.target['State'].update(Status='running',Running=True);return ''
            if argv[-1]=='SYNTHETIC_FIXED_CONFIG_PROBE':return self.public_config_result
            return json.dumps(self.observed)
        def freeze(*a,**kw):
            self.trace.append('freeze')
            return json.dumps({'state':'TWO_PUBLIC_FREEZE_FILES_CAS_REPLACED','sha256':{
                'forward-model-public-config.json':m.MODEL_CONFIG,'native_test_adoption.json':m.sha(self.policy_raw)}})
        self.b = {'PLIST':self.plist,'need':need,'DOCKER':['docker'],'PYTHON':'python',
            'wire':lambda value:(json.dumps(value,sort_keys=True,separators=(',',':'))+'\n').encode(),
            'DATA_VOLUME':'data','IMAGE':'fixed-image','control':Mock(),'mounted_probe':Mock(side_effect=freeze),
            'FREEZE_CAS':'SYNTHETIC_ORIGINAL_FREEZE_CAS',
            'inspect':Mock(side_effect=lambda cid: self.old if cid == m.OLD_ID else self.target if cid==m.TARGET_ID else self.new),
            'call':Mock(side_effect=call),
            'probe':Mock(),'boundary':Mock(return_value=True)}
        entry=patch.object(m,'resident_entry_precheck',return_value={'fixture':'MOCKED_ENTRY_NOT_FIELD_EVIDENCE'})
        entry.start();self.addCleanup(entry.stop)
        return patch.object(m,'base',return_value=self.b), patch.object(
            m,'source_volume_precheck',return_value={'state':'SOURCE_VOLUME_READONLY_READY'})

    def test_failed_start_precheck_rejects_changed_intent_and_live_state(self):
        bp, assets = self.mini_fixture()
        with bp, assets:
            check = self.mini.failed_start_precheck()
            self.assertTrue(check['resume_existing'])
            before = self.host.read_bytes()
            for defect, code in (('new_running','PARTIAL_SWITCH_STATE_CHANGED'),
                                  ('new_created','PARTIAL_SWITCH_STATE_CHANGED'),
                                  ('new_exit_zero','PARTIAL_SWITCH_STATE_CHANGED'),
                                  ('mount','PARTIAL_SWITCH_MOUNTS_CHANGED'),
                                  ('control','PARTIAL_SWITCH_DATA_CHANGED'),
                                  ('outbox','PARTIAL_SWITCH_DATA_CHANGED'),
                                  ('host','ORIGINAL_HOST_FAILURE_CHANGED'),
                                  ('intent','ORIGINAL_RESUME_INTENT_CHANGED')):
                with self.subTest(defect=defect):
                    old_new, old_observed = copy.deepcopy(self.new), copy.deepcopy(self.observed)
                    original = (self.root/'OWNER_R187_RESUME_INTENT.json').read_bytes()
                    if defect == 'new_running': self.new['State'].update(Status='running',Running=True)
                    elif defect == 'new_created': self.new['State']['Status']='created'
                    elif defect == 'new_exit_zero': self.new['State']['ExitCode']=0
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

    def test_old_host_must_be_explicitly_unloaded_before_precheck(self):
        bp, assets = self.mini_fixture()
        with bp, assets:
            for defect,rc,out,err in (
                ('loaded_stopped',0,self.launch_loaded,b''),
                ('loaded_running',0,self.launch_loaded.replace(b'state = not running',b'state = running'),b''),
                ('unknown',5,b'',b'Input/output error'),('empty',113,b'',b'')):
                self.unload.return_value=Mock(returncode=rc,stdout=out,stderr=err)
                with self.subTest(defect=defect),self.assertRaisesRegex(RuntimeError,'FAILED_HOST_STILL_LOADED_INSPECT'):
                    self.mini.failed_start_precheck()
            self.assertEqual(self.trace,[])
            self.b['control'].assert_not_called();self.b['mounted_probe'].assert_not_called()
            self.b['call'].assert_not_called()

    def test_repair_replaces_failed_host_but_preserves_failure_and_same_task_control(self):
        bp, assets = self.mini_fixture()
        with bp, assets:
            check = self.mini.failed_start_precheck(); original_intent = (
                self.root/'OWNER_R187_RESUME_INTENT.json').read_bytes()
            host_before=self.host.read_bytes();self.b['call'].reset_mock();self.trace.clear()
            loaded = dict(self.current,source_commit=self.mini.TARGET_SOURCE,
                          control=encoded(dict(self.control,pause_new=True)))
            self.b['probe'].return_value = loaded
            self.unload.reset_mock()
            with patch.object(self.mini,'failed_start_precheck',return_value=check), \
                 patch.object(self.mini.time,'sleep')as sleep:
                result = self.mini.repair(check,emit=Mock())
            sleep.assert_not_called()
            self.unload.assert_called_once()
            for call in self.unload.call_args_list:
                self.assertEqual(call.args[0][:2],['/bin/launchctl','print'])
                self.assertEqual(call.kwargs,{'capture_output':True,'timeout':5})
            self.assertTrue(result['completed_stages_not_repeated'])
            self.assertEqual(self.trace,['freeze','bootstrap'])
            self.assertEqual([c.args[0][1]for c in self.b['call'].call_args_list],['bootstrap'])
            self.b['mounted_probe'].assert_called_once()
            call=self.b['mounted_probe'].call_args
            self.assertEqual(call.args[1],self.b['FREEZE_CAS']);self.assertIs(call.kwargs['write'],True)
            change=json.loads(call.args[2]);model=change['files']['forward-model-public-config.json']
            self.assertEqual(model['expected_sha256'],model['after_sha256'])
            self.assertEqual(base64.b64decode(model['after']),self.model_raw)
            self.assertEqual(change['files']['native_test_adoption.json']['expected_sha256'],self.observed['policy'])
            self.assertEqual(change['paused_control_sha256'],self.mini.sha(base64.b64decode(loaded['control'])))
            self.b['control'].assert_called_once_with(self.mini.TARGET_ID,
                base64.b64decode(loaded['control']),base64.b64decode(self.current['control']))
            plist=plistlib.loads(self.plist.read_bytes())
            self.assertEqual(plist['ProgramArguments'][3],str(self.mini.TARGET/'resident_host.py'))
            self.assertEqual(plist['ProgramArguments'][-1],self.mini.TARGET_CONFIG)
            self.assertEqual(self.new['State'],{'Status':'exited','ExitCode':1,'Running':False})
            self.assertEqual(self.host.read_bytes(),host_before)
            self.assertEqual((self.root/'OWNER_R187_RESUME_INTENT.json').read_bytes(),original_intent)

    def test_unknown_unload_or_changed_original_host_cannot_freeze_or_unpause(self):
        bp, assets = self.mini_fixture()
        with bp, assets:
            check=self.mini.failed_start_precheck();host_before=self.host.read_bytes()
            plist_before=self.plist.read_bytes()
            for defect,reason in (('unknown','FAILED_HOST_STILL_LOADED_INSPECT'),
                                  ('still_loaded','FAILED_HOST_STILL_LOADED_INSPECT'),
                                  ('host_changed','ORIGINAL_FAILURE_CHANGED')):
                self.host.write_bytes(host_before);self.trace.clear()
                self.b['mounted_probe'].reset_mock();self.b['control'].reset_mock();self.unload.reset_mock()
                def unloaded(*a,**kw):
                    if defect=='host_changed':self.host.write_bytes(host_before+b'changed')
                    return (Mock(returncode=5,stdout=b'',stderr=b'Input/output error')if defect=='unknown'else
                            Mock(returncode=0,stdout=self.launch_loaded,stderr=b'')if defect=='still_loaded'else self.launch_missing)
                self.unload.side_effect=unloaded
                with self.subTest(defect=defect), \
                     patch.object(self.mini,'failed_start_precheck',return_value=check), \
                     patch.object(self.mini.time,'sleep')as sleep:
                    with self.assertRaisesRegex(RuntimeError,reason):self.mini.finish_failed_start(check,emit=Mock())
                self.assertEqual(self.trace,[]);self.assertEqual(self.plist.read_bytes(),plist_before)
                self.b['mounted_probe'].assert_not_called();self.b['control'].assert_not_called()
                sleep.assert_not_called();self.unload.assert_called_once()

    def test_restarted_task_identity_or_control_change_cannot_be_unpaused(self):
        bp, assets = self.mini_fixture()
        with bp, assets:
            check = self.mini.failed_start_precheck();original_plist=self.plist.read_bytes()
            host_before=self.host.read_bytes();original_freeze=self.b['mounted_probe'].side_effect
            for defect in ('identity_sha256','control','freeze','host'):
                self.plist.write_bytes(original_plist);self.host.write_bytes(host_before)
                self.b['mounted_probe'].side_effect=original_freeze
                loaded = dict(self.current,source_commit=self.mini.TARGET_SOURCE,
                              control=encoded(dict(self.control,pause_new=True)))
                if defect=='identity_sha256':loaded[defect]='changed'
                elif defect=='control':loaded[defect]=encoded(dict(self.control,pause_new=True,pause_upload=True))
                elif defect=='freeze':self.b['mounted_probe'].side_effect=lambda *a,**kw:'{}'
                else:self.host.write_bytes(host_before+b'changed')
                self.b['probe'].return_value = loaded; self.b['control'].reset_mock()
                with self.subTest(defect=defect), \
                     patch.object(self.mini,'failed_start_precheck',return_value=check):
                    with self.assertRaises(RuntimeError): self.mini.finish_failed_start(check,emit=Mock())
                self.b['control'].assert_not_called()

    def test_no_original_resume_cannot_reenter_removed_initial_switch(self):
        with patch.object(self.mini,'finish_failed_start')as finish:
            with self.assertRaisesRegex(RuntimeError,'ORIGINAL_RESUME_INTENT_REQUIRED_INSPECT'):
                self.mini.repair({'resume_existing':False},emit=Mock())
        finish.assert_not_called()

    def test_target_precheck_reads_only_pinned_source_and_public_config(self):
        bp, assets = self.mini_fixture()
        with bp, assets as read_assets:
            before={p:p.read_bytes()for p in self.root.rglob('*')if p.is_file()}
            result=self.mini.probe_target_precheck(self.b,self.prior_cfg,self.new)
            self.assertEqual(result['container_id'],self.mini.TARGET_ID)
            read_assets.assert_called_once_with(self.b,self.target_cfg,self.target)
            calls=[call.args[0]for call in self.b['call'].call_args_list]
            self.assertIn('verify',calls[0]);self.assertNotIn('run',calls[0])
            self.assertEqual(calls[1],['docker','volume','inspect','qf-r55-mini-config-r257'])
            helper=calls[2]
            self.assertIn('--read-only',helper);self.assertIn('none',helper)
            self.assertIn('type=volume,src=qf-r55-mini-config-r257,dst=/qf/config,readonly',helper)
            self.assertEqual(before,{p:p.read_bytes()for p in self.root.rglob('*')if p.is_file()})
            self.b['control'].assert_not_called();self.b['mounted_probe'].assert_not_called()

    def test_target_precheck_rejects_started_wrong_mount_env_and_public_bytes(self):
        bp, assets = self.mini_fixture()
        with bp, assets as read_assets:
            original=copy.deepcopy(self.target)
            for defect,reason in (('running','PROBE_ALREADY_STARTED_INSPECT'),
                                  ('mount','PROBE_ACTUAL_IMAGE_OR_MOUNTS'),
                                  ('env','UNDECLARED_CONTAINER_DIFFERENCES'),('source','SOURCE_FILE_CHANGED'),
                                  ('public','PROBE_PUBLIC_CONFIG_CHANGED')):
                self.target=copy.deepcopy(original);self.public_config_result=b'FIXED_PUBLIC_CONFIG_VERIFIED'
                read_assets.side_effect=None
                if defect=='running':self.target['State'].update(Status='running',Running=True)
                elif defect=='mount':self.target['Mounts'][0]['RW']=True
                elif defect=='env':self.target['Config']['Env'].append('QF_EXTRA=wrong')
                elif defect=='source':read_assets.side_effect=RuntimeError('SOURCE_FILE_CHANGED:producer/loop.py')
                else:self.public_config_result=b'REJECTED'
                with self.subTest(defect=defect),self.assertRaisesRegex(RuntimeError,reason):
                    self.mini.probe_target_precheck(self.b,self.prior_cfg,self.new)
            self.b['control'].assert_not_called();self.b['mounted_probe'].assert_not_called()

    def test_existing_owner_intent_and_error_log_are_preserved_on_resume(self):
        m = self.owner
        intent = self.root/'OWNER_R187_RESUME_INTENT.json'; intent.write_bytes(b'original intent')
        old_log = self.root/'OWNER_R187_HUB_RESUME.stderr'; old_log.write_bytes(b'original failure')
        with patch.object(m,'resume_precheck',return_value={'state':'SAME_ENVIRONMENT_UNFINISHED_STAGES_READONLY_READY','resume_existing':True}), \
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

    @real_stdin
    def test_existing_hub_intent_is_not_reemitted_or_hold_repeated(self):
        h = self.hub; p = self.root/'R187_RESUME_INTENT.json'; p.write_bytes(b'original hub intent')
        g = {'CFGDIR':self.root,'before_post_meta':lambda:({},'legacy-pin'),'existing_lock':lambda p:contextlib.nullcontext(17),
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
                             ('R187_RESUME_R254_INTENT.json','R254_RESUME_STAGE_INCOMPLETE_INSPECT')):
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
