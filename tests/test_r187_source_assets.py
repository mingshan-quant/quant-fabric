"""R246 failed before its entrypoint: preserve the source-volume mount skeleton."""
import copy
import base64
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

spec=importlib.util.spec_from_file_location('r187_source_repair',
    Path(__file__).resolve().parents[1]/'deploy/owner_r187/R187_MINI_SOURCE_REPAIR.py')
M=importlib.util.module_from_spec(spec);spec.loader.exec_module(M)


class SourceVolumeAssets(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        self.root=Path(folder.name).resolve();self.tmpfs={'/qf/runtime/tmp':{},'/tmp':{}}
        self.cfg={'mount_contract':{'/qf/runtime':['source',False],'/qf/runtime/outbox':['data',True],
            '/qf/runtime/config':['config',False]},'source_commit':'a'*40,'guest_env':{}}
        bodies={'producer/loop.py':b'original loop','runner/research_item.py':b'original runner'}
        manifest={'source_commit':self.cfg['source_commit'],'files':{name:{'bytes':len(raw),
            'sha256':M.sha(raw)}for name,raw in bodies.items()}}
        bodies['NODE_SOURCE_MANIFEST.json']=json.dumps(manifest).encode()
        self.cfg['source_manifest_sha256']=M.sha(bodies['NODE_SOURCE_MANIFEST.json'])
        bodies.update({'public-cache/ledger.json':b'public ledger',
            'public-cache/exchangeInfo.json':b'public exchange',
            'public-data/public_metadata/exchangeInfo.json':b'public exchange'})
        self.cfg['guest_env'].update(QF_PUBLIC_CACHE_LEDGER_SHA256=M.sha(b'public ledger'),
            QF_PUBLIC_METADATA_SHA256=M.sha(b'public exchange'))
        for name,raw in bodies.items():
            p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
        for name in('outbox','config','tmp'):(self.root/name).mkdir()

    def snapshot(self):
        return {p.relative_to(self.root).as_posix():p.read_bytes()for p in self.root.rglob('*')if p.is_file()}

    def test_complete_skeleton_reads_all_sources_without_mutation(self):
        before=self.snapshot();result=M.source_assets(self.root,self.cfg,self.tmpfs)
        self.assertEqual(result['source_files'],2)
        self.assertEqual(result['mountpoint_directories'],['config','outbox','tmp'])
        self.assertEqual(self.snapshot(),before)

    def test_descriptor_does_not_hide_absent_or_symlink_mountpoint(self):
        p=self.root/'outbox';p.rmdir()
        with self.assertRaisesRegex(RuntimeError,'SOURCE_MOUNTPOINT_MISSING:outbox'):
            M.source_assets(self.root,self.cfg,self.tmpfs)
        p.symlink_to(self.root/'config',target_is_directory=True)
        with self.assertRaisesRegex(RuntimeError,'SOURCE_MOUNTPOINT_MISSING:outbox'):
            M.source_assets(self.root,self.cfg,self.tmpfs)
        self.assertTrue(p.is_symlink())

    def test_missing_public_metadata_or_changed_source_never_pass(self):
        for name,expected in(('public-data/public_metadata/exchangeInfo.json','SOURCE_PUBLIC_ASSET_CHANGED'),
                              ('public-cache/ledger.json','SOURCE_PUBLIC_ASSET_CHANGED'),
                              ('producer/loop.py','SOURCE_FILE_CHANGED')):
            with self.subTest(name=name):
                p=self.root/name;original=p.read_bytes();p.write_bytes(b'wrong')
                with self.assertRaisesRegex(RuntimeError,expected):M.source_assets(self.root,self.cfg,self.tmpfs)
                p.write_bytes(original)
        p=self.root/'public-cache/exchangeInfo.json';p.unlink()
        with self.assertRaisesRegex(RuntimeError,'SOURCE_ASSET_MISSING_OR_ALIAS'):
            M.source_assets(self.root,self.cfg,self.tmpfs)

    def test_manifest_identity_and_extra_source_are_checked(self):
        cfg=copy.deepcopy(self.cfg);cfg['source_manifest_sha256']='0'*64
        with self.assertRaisesRegex(RuntimeError,'SOURCE_MANIFEST_CHANGED'):
            M.source_assets(self.root,cfg,self.tmpfs)
        (self.root/'producer/stale.py').write_bytes(b'stale')
        with self.assertRaisesRegex(RuntimeError,'SOURCE_FILE_SET_CHANGED'):
            M.source_assets(self.root,self.cfg,self.tmpfs)

    def test_missing_mountpoint_stops_repair_before_control_or_process_changes(self):
        (self.root/'outbox').rmdir();control=Mock();call=Mock()
        with patch.object(M,'base',return_value={'need':Mock(),'call':call,'control':control}), \
             patch.object(M,'failed_start_precheck',side_effect=lambda:M.source_assets(self.root,self.cfg,self.tmpfs)):
            with self.assertRaisesRegex(RuntimeError,'SOURCE_MOUNTPOINT_MISSING:outbox'):
                M.repair({'resume_existing':True},emit=Mock())
        control.assert_not_called();call.assert_not_called()

    def entry_fixture(self):
        policy=b'{"fixture":"PUBLIC_POLICY_ONLY"}'
        cfg=copy.deepcopy(self.cfg)
        cfg['mount_contract']['/qf/runtime/freeze']=['data',True]
        cfg['mount_contract']['/qf/deps']=['deps',False]
        cfg['mount_subpaths']={path:('runtime/'+path.rsplit('/',1)[-1] if path.startswith('/qf/runtime/') else '')
            for path in cfg['mount_contract']}
        cfg['guest_env'].update(QF_NATIVE_ENGINE_IMAGE='image@sha256:fixed',
            QF_NATIVE_TEST_POLICY_SHA256=M.sha(policy))
        actual={'Config':{'Entrypoint':['/usr/local/bin/python3.14'],
            'Cmd':['-I','-B','-X','pycache_prefix=/qf/runtime/tmp/fresh-pycache',
                '/qf/runtime/producer/node_runtime_v1.py','--inside-native-resident','--root','/qf/runtime']},
            'HostConfig':{'NetworkMode':'bridge','ExtraHosts':['qf-public-egress:127.0.0.1'],
                'Tmpfs':{'/qf/runtime/tmp':'rw,size=64m,uid=1000,gid=1000'}}}
        def need(ok,reason):
            if not ok:raise RuntimeError(reason)
        b={'need':need,'DOCKER':['docker','--context','fixture-not-a-node'],'PYTHON':'python',
            'wire':lambda v:json.dumps(v).encode(),'call':Mock(return_value=b'{}')}
        return b,cfg,actual,policy

    def test_entry_preflight_command_uses_actual_entry_readonly_volumes_and_empty_signer(self):
        b,cfg,actual,policy=self.entry_fixture();before=self.snapshot()
        self.assertEqual(M.resident_entry_precheck(b,cfg,actual,policy),{}) # mocked transport, no adoption claim
        b['call'].assert_called_once();call=b['call'].call_args;argv,payload=call.args
        self.assertEqual(call.kwargs,{'timeout':60});self.assertIn('--read-only',argv)
        self.assertEqual(argv[argv.index('--network')+1],actual['HostConfig']['NetworkMode'])
        self.assertEqual(argv[argv.index('--add-host')+1],'qf-public-egress:127.0.0.1')
        self.assertEqual(argv[argv.index('--user')+1],'1000:1000')
        mounts=[argv[i+1]for i,v in enumerate(argv)if v=='--mount']
        self.assertEqual(len(mounts),len(cfg['mount_contract']))
        for path,(volume,_)in cfg['mount_contract'].items():
            destination='/original-freeze'if path=='/qf/runtime/freeze'else path
            expected='type=volume,src='+volume+',dst='+destination+',readonly'
            subpath=cfg['mount_subpaths'][path]
            self.assertIn(expected+(',volume-subpath='+subpath if subpath else ''),mounts)
        self.assertTrue(all('dst=/qf/runtime/freeze,'not in x for x in mounts))
        self.assertIn('/qf/runtime/freeze:rw,nosuid,nodev,size=8m,mode=0700,uid=1000,gid=1000',argv)
        env=[argv[i+1]for i,v in enumerate(argv)if v=='--env']
        limits={'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','NUMEXPR_NUM_THREADS':'1'}
        self.assertEqual(set(env),{k+'='+v for k,v in (cfg['guest_env']|limits).items()})
        self.assertFalse(limits.keys() & cfg['guest_env'].keys())
        self.assertEqual([argv[argv.index(flag)+1] for flag in ('--memory','--cpus','--pids-limit')],
                         ['1g','0.75','32'])
        request=json.loads(payload)
        self.assertEqual(set(request),{'command','policy'})
        self.assertEqual(request['command'],actual['Config']['Entrypoint']+actual['Config']['Cmd'])
        self.assertEqual(base64.b64decode(request['policy']),policy)
        self.assertEqual(self.snapshot(),before)

    def test_entry_driver_accepts_only_empty_key_boundary_not_prior_failure_or_success(self):
        b,cfg,actual,policy=self.entry_fixture();M.resident_entry_precheck(b,cfg,actual,policy)
        argv,payload=b['call'].call_args.args
        state=json.dumps({'native_test':{'active_plan':{'manifest':'freeze/plans/active.json'}}}).encode()
        originals={'/qf/runtime/state/continuation.json':state,'/original-freeze/plans/active.json':b'original active plan'}
        for rc,out,err,accepted in ((1,b'',b'Traceback\nValueError: native_stdin_key_bound\n',True),
                (1,b'',b'ValueError: local_loaded_decorator_changed\n',False),
                (0,b'',b'',False),(1,b'unexpected output',b'ValueError: native_stdin_key_bound',False)):
            with self.subTest(returncode=rc,stdout=out,stderr=err), \
                 patch('pathlib.Path.write_bytes',autospec=True)as write, \
                 patch('pathlib.Path.read_bytes',autospec=True,side_effect=lambda p:originals[str(p)])as read, \
                 patch('pathlib.Path.mkdir',autospec=True)as mkdir, \
                 patch('sys.stdin',io.StringIO(payload.decode())), \
                 patch('subprocess.run',return_value=Mock(returncode=rc,stdout=out,stderr=err))as run, \
                 contextlib.redirect_stdout(io.StringIO())as stdout:
                if accepted:exec(compile(argv[-1],'<inert-entry-driver-test>','exec'),{})
                else:
                    with self.assertRaisesRegex(RuntimeError,'ACTUAL_RESIDENT_PREKEY_FAILED'):
                        exec(compile(argv[-1],'<inert-entry-driver-test>','exec'),{})
                run.assert_called_once_with(actual['Config']['Entrypoint']+actual['Config']['Cmd'],
                    input=b'',capture_output=True,timeout=30)
                self.assertEqual([c.args for c in write.call_args_list],[
                    (Path('/qf/runtime/freeze/plans/active.json'),b'original active plan'),
                    (Path('/qf/runtime/freeze/native_test_adoption.json'),policy)])
                self.assertEqual([str(c.args[0])for c in read.call_args_list],list(originals))
                mkdir.assert_called_once_with(Path('/qf/runtime/freeze/plans'),parents=True,exist_ok=True)
                if accepted:self.assertIs(json.loads(stdout.getvalue())['signer_loaded'],False)
                else:self.assertEqual(stdout.getvalue(),'')

    def test_entry_preflight_bad_policy_or_wrong_entry_never_calls_docker(self):
        for defect,reason in (('policy','ENTRY_POLICY_CHANGED'),('command','ENTRY_NOT_RESIDENT')):
            b,cfg,actual,policy=self.entry_fixture()
            if defect=='policy':policy+=b'changed'
            else:actual['Config']['Cmd']=['--inside-local-once']
            with self.subTest(defect=defect),self.assertRaisesRegex(RuntimeError,reason):
                M.resident_entry_precheck(b,cfg,actual,policy)
            b['call'].assert_not_called()


if __name__=='__main__':unittest.main()
