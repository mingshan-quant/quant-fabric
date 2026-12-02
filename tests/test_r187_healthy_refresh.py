"""Original Mini switch bindings only; no Host/Docker/signing/financial entry."""
import copy
import importlib.util
import json
from pathlib import Path
import plistlib
import tempfile
import unittest
from unittest.mock import Mock, patch

SOURCE=Path(__file__).resolve().parents[1]/'deploy/owner_r187/R187_MINI_OWNER_SWITCH_DRAFT.py'


class HealthyRefreshBindings(unittest.TestCase):
    def test_loopback_alias_missing_or_conflicting_refuses_before_policy_or_commands(self):
        spec=importlib.util.spec_from_file_location('cache_alias_repair',SOURCE.with_name('R187_MINI_SOURCE_REPAIR.py'))
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        command=Mock()
        for aliases in (None,[],['qf-public-egress:172.17.0.1'],
                ['qf-public-egress:127.0.0.1','qf-public-egress:172.17.0.1']):
            with self.subTest(aliases=aliases),self.assertRaisesRegex(RuntimeError,'NATIVE_CACHE_LOOPBACK_ALIAS_REQUIRED'):
                m.resident_entry_precheck({'call':command},{},{'HostConfig':{'ExtraHosts':aliases}},b'')
        command.assert_not_called()
        self.assertEqual(m.native_loopback_host_args({'HostConfig':{'ExtraHosts':['qf-public-egress:127.0.0.1']}}),
            ['--add-host','qf-public-egress:127.0.0.1'])

    def setUp(self):
        spec=importlib.util.spec_from_file_location('mini_healthy_refresh',SOURCE)
        self.m=importlib.util.module_from_spec(spec);spec.loader.exec_module(self.m)
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.m.OLD=self.root/'r55-mini-original'
        old=self.root/'r55-mini-resident-load-20261113-r258';old.mkdir()
        new=self.root/'r55-mini-current-fee-reader';new.mkdir()
        self.profile={'old_release':str(old),'new_release':str(new),
            'old_container_id':'1'*64,'new_container_id':'2'*64,
            'old_config_sha256':'a'*64,'new_config_sha256':'b'*64,'old_policy_sha256':'c'*64}

    def test_old_fixed_defaults_are_unchanged_and_new_profile_is_explicit(self):
        self.assertEqual(self.m._switch_bindings(),(self.m.OLD,self.m.NEW,self.m.OLD_ID,
            self.m.NEW_ID,self.m.NEW_CONFIG_SHA,self.m.OLD_POLICY_SHA,None))
        old,new,oldid,newid,config,policy,old_config=self.m._switch_bindings(self.profile)
        self.assertEqual((str(old),str(new)),(self.profile['old_release'],self.profile['new_release']))
        self.assertEqual((oldid,newid,config,policy,old_config),('1'*64,'2'*64,'b'*64,'c'*64,'a'*64))

    def test_current_healthy_predecessor_is_not_relabelled_as_historical_r258(self):
        current=self.root/'r55-mini-native-freqai-20261119-pr508';current.mkdir()
        profile=dict(self.profile,old_release=str(current))
        with patch.object(self.m,'call')as command:
            bindings=self.m._switch_bindings(profile)
            self.assertEqual(bindings[0],current)
            for change in ({'old_release':str(current.parent.parent/current.name)},
                    {'old_release':str(self.root/'other')},
                    {'old_release':profile['new_release']},
                    {'old_container_id':profile['new_container_id']}):
                with self.subTest(change=change),self.assertRaises(RuntimeError):
                    self.m._switch_bindings(dict(profile,**change))
        command.assert_not_called()

    def test_unknown_release_alias_identity_or_fields_refuse_without_commands(self):
        alias=self.root/'r55-mini-alias';alias.symlink_to(self.profile['new_release'],target_is_directory=True)
        changes=[{'extra':'not allowed'},{'old_release':str(self.root/'other')},
            {'new_release':str(alias)},{'new_container_id':'1'*64},{'old_policy_sha256':'bad'}]
        with patch.object(self.m,'call')as command:
            for change in changes:
                with self.subTest(change=change),self.assertRaises(RuntimeError):
                    self.m._switch_bindings(dict(self.profile,**change))
        command.assert_not_called()

    def test_changed_target_after_precheck_cannot_pause_or_stop_the_healthy_current(self):
        now={'state':'READONLY_MINI_PREFLIGHT_PASSED_NOT_SWITCHED','plist_sha256':'same',
             'old_started_at':'same','public':{},'old_container_id':'1'*64,'new_container_id':'2'*64,
             'new_config_sha256':'b'*64,'target_model_sha256':'d'*64,'target_policy_sha256':'c'*64}
        prior=dict(now,new_container_id='3'*64)
        raw=b'synthetic exact Root ready frame; no action'
        with patch.object(self.m,'mini_preflight',return_value=now),\
             patch.object(self.m,'control')as control,patch.object(self.m,'call')as command:
            with self.assertRaisesRegex(RuntimeError,'refresh_profile_changed_after_precheck'):
                self.m.mini_switch(prior,refresh=self.profile,hub_paused_original=raw,
                    confirmed_hub_pause_sha256=self.m.sha(raw),emit=lambda _:None)
        control.assert_not_called();command.assert_not_called()

    def test_refresh_changes_volume_identity_without_turning_code_or_config_writable(self):
        old={'mount_contract':{'/qf/runtime':['old-source',False],
            '/qf/runtime/config':['old-config',False],'/qf/runtime/state':['data',True]},
            'mount_subpaths':{'/qf/runtime':'runtime','/qf/runtime/config':'','/qf/runtime/state':'runtime/state'}}
        new=copy.deepcopy(old)
        new['mount_contract']['/qf/runtime'][0]='new-source'
        new['mount_contract']['/qf/runtime/config'][0]='new-config'
        self.m.refresh_mounts(old,new)
        for name in ('/qf/runtime','/qf/runtime/config','/qf/runtime/state'):
            changed=copy.deepcopy(new);changed['mount_contract'][name][1]=not changed['mount_contract'][name][1]
            with self.subTest(name=name),self.assertRaisesRegex(RuntimeError,'refresh_existing_data_mounts_changed'):
                self.m.refresh_mounts(old,changed)

    def test_frozen_registered_volume_is_the_only_new_mount(self):
        old={'mount_contract':{'/qf/runtime':['code',False],'/qf/runtime/config':['config',False]},
             'mount_subpaths':{'/qf/runtime':'','/qf/runtime/config':''},'guest_env':{}}
        new=copy.deepcopy(old)
        volume='qf-r55-mini-ft11-registered-'+'e2e9d17895ba'
        new['mount_contract']['/registered-return']=[volume,False]
        new['mount_subpaths']['/registered-return']=''
        new['mount_contract']['/qf/runtime'][0]='next'
        def inspect(cfg):
            mounts=[{'Target':k,'Type':'volume','Source':v[0],'ReadOnly':not v[1],
                     'VolumeOptions':{'NoCopy':True}} for k,v in cfg['mount_contract'].items()]
            return {'Config':{},'HostConfig':{'Mounts':mounts}}
        before,after=inspect(old),inspect(new)
        self.m.refresh_mounts(old,new)
        allowed=self.m.refresh_container_differences(before,after,old,new)
        self.assertEqual(self.m.compare_container_configs(before,after,allowed)['unlisted_differences'],[])
        for key,value in [('Source','unrelated'),('ReadOnly',False),('VolumeOptions',{'NoCopy':False})]:
            changed=copy.deepcopy(after);changed['HostConfig']['Mounts'][-1][key]=value
            with self.subTest(key=key),self.assertRaisesRegex(RuntimeError,'UNDECLARED_CONTAINER_DIFFERENCES'):
                self.m.compare_container_configs(before,changed,allowed)
        shifted=copy.deepcopy(after);shifted['HostConfig']['Mounts'][0]['VolumeOptions']={}
        with self.assertRaisesRegex(RuntimeError,'UNDECLARED_CONTAINER_DIFFERENCES'):
            self.m.compare_container_configs(before,shifted,allowed)
        for target,vol,rw,sub in [('/other',volume,False,''),('/registered-return','alien',False,''),
                ('/registered-return',volume,True,''),('/registered-return',volume,False,'runtime')]:
            bad=copy.deepcopy(old);bad['mount_contract'][target]=[vol,rw];bad['mount_subpaths'][target]=sub
            with self.subTest(target=target,rw=rw,sub=sub),self.assertRaises(RuntimeError):
                self.m.refresh_mounts(old,bad)

    def test_readonly_probe_uses_declared_root_or_historical_subdirectory(self):
        cfg={'mount_contract':{'/qf/runtime':['actual-source',False]},
             'mount_subpaths':{'/qf/runtime':''},'guest_env':{'QF_NATIVE_ENGINE_IMAGE':'ft11'}}
        for sub in ('','runtime'):
            cfg['mount_subpaths']['/qf/runtime']=sub
            with self.subTest(sub=sub),patch.object(self.m,'call',side_effect=[
                    json.dumps([{'Name':self.m.DATA_VOLUME},{'Name':'actual-source'}]).encode(),b'ok']) as run:
                self.m.mounted_probe(cfg,'script')
                argv=run.call_args.args[0];self.assertIn('ft11',argv)
                self.assertIn('type=volume,src=actual-source,dst=/code,readonly,volume-nocopy'
                              +(',volume-subpath=runtime' if sub else ''),argv)
        for mount,sub in [(['actual-source',True],''),(['actual-source',False],'other')]:
            cfg['mount_subpaths']['/qf/runtime']=sub;cfg['mount_contract']['/qf/runtime']=mount
            with self.assertRaisesRegex(RuntimeError,'readonly_code_volume_binding'):
                self.m.readonly_code_mount(cfg)

    def test_create_receipt_binds_image_to_payload_even_with_intervening_flags(self):
        image='sha256:'+'a'*64
        actual={'Id':'1'*64,'Image':image,'Config':{'Image':image,'Cmd':['-I','/program.py']}}
        cfg={'container_name':'node','guest_env':{'QF_NATIVE_ENGINE_IMAGE':'freqtradeorg/freqtrade@'+image}}
        descriptor=dict(candidate=actual['Id'],started=False,name='node',image=image,
                        launch_args_sha256='2'*64,environment_sha256='3'*64)
        self.assertEqual(self.m.creation_image(descriptor,actual,cfg),image)
        command=['docker','create','--entrypoint','/python','--security-opt','no-new-privileges',
                 '--env-file','/public/env',image,*actual['Config']['Cmd']]
        full=dict(descriptor,commands=[command])
        self.assertEqual(self.m.creation_image(full,actual,cfg),image)
        for bad in [dict(full,commands=[command[:-3]+['wrong',*command[-2:]]]),
                    dict(full,commands=[command[:-1]+['other']]),dict(descriptor,candidate='other')]:
            with self.assertRaises(RuntimeError):
                self.m.creation_image(bad,actual,cfg)

    def test_actual_command_or_isolation_difference_is_found_before_stopping_healthy_current(self):
        old=Path(self.profile['old_release']);new=Path(self.profile['new_release'])
        manifest=b'original pinned manifest';host=b'inert pinned host; never executed'
        cfg={'container_name':'old','host_tool_sha256':self.m.sha(host),
            'source_manifest_sha256':self.m.sha(manifest),
            'mount_contract':{'/qf/runtime':['old-source',False],'/qf/runtime/config':['old-config',False]},
            'mount_subpaths':{'/qf/runtime':'runtime','/qf/runtime/config':''},
            'guest_env':{'QF_NATIVE_TEST_POLICY_SHA256':'c'*64}}
        target=dict(copy.deepcopy(cfg),container_name='new')
        target['mount_contract']['/qf/runtime'][0]='new-source'
        target['mount_contract']['/qf/runtime/config'][0]='new-config'
        for folder,value,key in ((old,cfg,'old_config_sha256'),(new,target,'new_config_sha256')):
            raw=json.dumps(value).encode();(folder/'RESIDENT_FIXED.json').write_bytes(raw)
            (folder/'resident_host.py').write_bytes(host);(folder/'NODE_SOURCE_MANIFEST.json').write_bytes(manifest)
            self.profile[key]=self.m.sha(raw)
        plist=self.root/'test.plist';plist.write_bytes(plistlib.dumps({'Label':self.m.LABEL,
            'ProgramArguments':['inert-python','-I','-B',str(old/'resident_host.py'),'run',
                '--config-sha256',self.profile['old_config_sha256']]}))
        actual={'Name':'/old','State':{'Running':True},
            'Config':{'Cmd':['fixed-resident'],'Entrypoint':['fixed-python'],'User':'1000:1000'},
            'HostConfig':{'Memory':4*1024**3,'NanoCpus':2000000000}}
        for group,key,value,reason in (('Config','User','0','command'),
                ('Config','Cmd',['wrong-entry'],'command'),('HostConfig','Memory',1024,'isolation')):
            candidate=copy.deepcopy(actual);candidate.update(Name='/new',State={'Status':'created','Running':False})
            candidate[group][key]=value
            with self.subTest(key=key),patch.object(self.m,'PLIST',plist),\
                 patch.object(self.m,'target_freeze',return_value=(b'model',b'policy')),\
                 patch.object(self.m,'inspect',side_effect=[actual,candidate]),\
                 patch.object(self.m,'call',return_value=b'')as command,\
                 patch.object(self.m,'control')as control:
                with self.assertRaisesRegex(RuntimeError,'UNDECLARED_CONTAINER_DIFFERENCES:'+group+'/'+key):
                    self.m.mini_preflight(refresh=self.profile)
                control.assert_not_called()
                self.assertTrue(all(call.args[0][4]=='verify'for call in command.call_args_list))

    def test_full_inspect_comparison_rejects_unlisted_settings_and_never_discloses_values(self):
        before={'Id':'a'*64,'Config':{'Env':['UNCHANGED=1','PUBLIC=2'],'WorkingDir':'/qf'},
            'HostConfig':{'ExtraHosts':['qf-public-egress:127.0.0.1'],
                'Dns':[],'PortBindings':{},'SecurityOpt':[],'ShmSize':65536,'Init':None,
                'IpcMode':'private','DeviceRequests':None,'Sysctls':{},'FutureDockerField':False}}
        reordered=copy.deepcopy(before);reordered['Config']['Env'].reverse()
        result=self.m.compare_container_configs(before,reordered,{})
        self.assertEqual(result['scope'],'FULL_CONFIG_AND_HOSTCONFIG')
        self.assertEqual(result['allowed_differences'],[])
        changes=[('Config','WorkingDir','/other'),('Config','Env',['UNCHANGED=secret-value','PUBLIC=2'])]
        changes += [('HostConfig',key,value)for key,value in {
            'ExtraHosts':None,'Dns':['1.1.1.1'],'PortBindings':{'80/tcp':[{'HostPort':'80'}]},
            'SecurityOpt':['seccomp=unconfined'],'ShmSize':131072,'Init':False,
            'IpcMode':'host','DeviceRequests':[{}],'Sysctls':{'key':'value'},'FutureDockerField':0}.items()]
        for group,key,value in changes:
            changed=copy.deepcopy(before);changed[group][key]=value
            with self.subTest(group=group,key=key),self.assertRaisesRegex(RuntimeError,'UNDECLARED_CONTAINER_DIFFERENCES')as error:
                self.m.compare_container_configs(before,changed,{})
            self.assertNotIn('secret-value',str(error.exception))
        duplicate=copy.deepcopy(before);duplicate['Config']['Env'].append('PUBLIC=other')
        with self.assertRaisesRegex(RuntimeError,'CONTAINER_ENV_DUPLICATE'):
            self.m.compare_container_configs(before,duplicate,{})
        changed=copy.deepcopy(before);changed['HostConfig']['UnknownNewField']=True
        with self.assertRaisesRegex(RuntimeError,'UnknownNewField'):
            self.m.compare_container_configs(before,changed,{})

    def test_full_inspect_allowance_is_exact_and_reasoned_not_a_field_wildcard(self):
        before={'Config':{'User':'1000:1000'},'HostConfig':{'ExtraHosts':None}}
        after=copy.deepcopy(before);after['HostConfig']['ExtraHosts']=['qf-public-egress:127.0.0.1']
        rule={('HostConfig','ExtraHosts'):{'before':None,'after':list(after['HostConfig']['ExtraHosts']),
            'reason':'Restore the observed original loopback alias'}}
        self.assertEqual(len(self.m.compare_container_configs(before,after,rule)['allowed_differences']),1)
        after['HostConfig']['ExtraHosts'].append('other:8.8.8.8')
        with self.assertRaisesRegex(RuntimeError,'HostConfig/ExtraHosts'):
            self.m.compare_container_configs(before,after,rule)
        after['HostConfig']['ExtraHosts']=['qf-public-egress:127.0.0.1'];rule[('HostConfig','ExtraHosts')]['reason']=''
        with self.assertRaisesRegex(RuntimeError,'HostConfig/ExtraHosts'):
            self.m.compare_container_configs(before,after,rule)

    def test_original_host_public_probe_must_exit_successfully_before_reading_the_fee_scope(self):
        import subprocess,sys
        import test_r55_macos_vm_recovery as existing
        f=existing.Recovery('test_optional_forward_prepare_declaration_uses_original_protocol')
        f.setUp();self.addCleanup(f.doCleanups);folder,cfg,_=f.fixture()
        config=folder/'config';config.mkdir()
        basis=json.dumps({'stake_amount':200,'dry_run':True}).encode()
        scope={'account_scope':['LIVE','binance','synthetic-account'],'reader_source_commit':'e'*40}
        forward=json.dumps({'execution_commission_read':scope,
            'commission_observations':{'ETH/USDT:USDT':{},'SOL/USDT:USDT':{}}}).encode()
        (config/'qfthin_bt.json').write_bytes(basis);(config/'forward_prepare.json').write_bytes(forward)
        cfg['forward_prepare']={'filename':'forward_prepare.json','bytes':len(forward),'sha256':self.m.sha(forward)}
        cfg['source_commit']='f'*40
        (folder/'RESIDENT_FIXED.json').write_text(json.dumps(cfg))
        dep,probe=existing.H.configuration_probe(cfg)
        # Only the legacy basis pin is rendered to an inert fixture. The real
        # Host script, its exit, exact-file/forward hash checks and new reader run.
        pin={k:dep[k]for k in('bytes','sha256')}
        probe=probe.replace(repr(pin),repr({'bytes':len(basis),'sha256':self.m.sha(basis)}),1)
        def run(argv):
            if argv[1:3]==['volume','inspect']:return b'[]'
            script=argv[-1].replace("Path('/qf/config')",'Path('+repr(str(config))+')').replace(
                'Path("/qf/config")','Path('+repr(str(config))+')')
            result=subprocess.run([sys.executable,'-I','-B','-c',script],capture_output=True)
            if result.returncode:raise RuntimeError('ORIGINAL_HOST_PROBE_REJECTED:'+result.stdout.decode())
            return result.stdout
        b={'mini_preflight':lambda **_: {'state':'READONLY_MINI_PREFLIGHT_PASSED_NOT_SWITCHED'},
           '_switch_bindings':lambda _:(None,folder),'target_freeze':lambda *a,**k:(
               b'{"qf_freqai":{"trade_horizon":60}}',b'{"producer_id":"research-01"}'),
           'inspect':lambda _: {},'call':run,'DOCKER':['inert-docker'],'PYTHON':sys.executable,
           'IMAGE':'inert-image','need':self.m.need}
        spec=importlib.util.spec_from_file_location('healthy_source_repair',SOURCE.with_name('R187_MINI_SOURCE_REPAIR.py'))
        source=importlib.util.module_from_spec(spec);spec.loader.exec_module(source)
        with patch.object(source,'source_volume_precheck',return_value={}),\
             patch.object(source.runpy,'run_path',return_value={'configuration_probe':lambda _: (dep,probe)}),\
             patch.object(source,'resident_entry_precheck',return_value={})as entry:
            result=source.healthy_refresh_precheck(b,{'new_container_id':'new', 'new_config_sha256':'b'*64})
            self.assertEqual(result['commission_read'],scope)
            self.assertEqual(result['pairs'],['ETH/USDT:USDT','SOL/USDT:USDT'])
            self.assertIs(result['candidate_fee_stage'],False)
            # The flag comes from the exact Host-pinned config, not from the
            # coordinator's claimed candidate or a mutable outer dictionary.
            staged=json.dumps(dict(json.loads(forward),candidate_fee_stage=True)).encode()
            (config/'forward_prepare.json').write_bytes(staged)
            cfg['forward_prepare'].update(bytes=len(staged),sha256=self.m.sha(staged))
            (folder/'RESIDENT_FIXED.json').write_text(json.dumps(cfg))
            dep,probe=existing.H.configuration_probe(cfg)
            pin={k:dep[k]for k in('bytes','sha256')}
            probe=probe.replace(repr(pin),repr({'bytes':len(basis),'sha256':self.m.sha(basis)}),1)
            result=source.healthy_refresh_precheck(b,{'new_container_id':'new','new_config_sha256':'b'*64})
            self.assertIs(result['candidate_fee_stage'],True)
            entry.reset_mock();(config/'forward_prepare.json').write_bytes(b'changed')
            with self.assertRaisesRegex(RuntimeError,'ORIGINAL_HOST_PROBE_REJECTED:REJECTED'):
                source.healthy_refresh_precheck(b,{'new_container_id':'new','new_config_sha256':'b'*64})
            entry.assert_not_called()


class HealthyRefreshContinuation(unittest.TestCase):
    def setUp(self):
        import test_r187_uninitialized_successor as existing
        self.f=existing.ExistingPublisherContinuation('test_wait_or_applied_is_not_a_new_financial_action')
        self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.o=self.f.o
        self.f.hub['target_policy']={'algorithm':'FORECAST_HORIZON_EXPOSURE_V1',
            'horizon_minutes':60,'prediction_column':'&-return_60m'}
        self.refresh={'plan_sha256':'7'*64,'profile':{'fixed':'public cold candidate'},
            'preflight':{'fixed':'read-only preflight'},'new_container_id':'cold-target',
            'producer_id':'research-01','commission_read':{
                'account_scope':['LIVE','binance','frozen-account'],'reader_source_commit':'e'*40},
            'pairs':['ETH/USDT:USDT','SOL/USDT:USDT'],'trade_horizon':60}
        self.f.hub['current_execution_commission']=dict(self.fee(),
            state='READONLY_CURRENT_EXECUTION_FEE_CAPTURED',cache_published=False)

    def check(self):
        self.f.pub['read_original_forward_rows'].return_value={'rows':[]}
        with patch.object(self.o,'healthy_refresh_plan',return_value=self.refresh):return self.f.precheck()

    def test_initial_precheck_uses_the_actual_healthy_plan_and_current_fee_identity(self):
        import subprocess
        target=self.f.root/'R187_MINI_FIXED_CANDIDATE';target.mkdir()
        model=json.dumps({'qf_freqai':{'trade_horizon':60}}).encode()
        (target/'forward-model-public-config.json').write_bytes(model)
        self.refresh['preflight']={'state':'READONLY_MINI_PREFLIGHT_PASSED_NOT_SWITCHED','old_container_id':'healthy-current'}
        public=dict(source_commit='e'*40,old_run='healthy-current',api_loaded_source_required_later='d'*40,
            current_execution_commission=self.fee())
        hub=dict(state='BEFORE_POST_READONLY_PREFLIGHT_PASSED_NO_HOLD_NO_SIGN_NO_ADOPTION',
            public=public,target_policy=self.f.hub['target_policy'])
        legacy=Mock(side_effect=AssertionError('HISTORICAL_MINI_PREFLIGHT_REPLAYED'))
        with patch.object(self.o,'original',side_effect=lambda name:
                {'mini_preflight':legacy}if name=='R187_MINI_OWNER_SWITCH_DRAFT.py'else self.f.pub),\
             patch.object(self.o,'healthy_refresh_plan',return_value=self.refresh),\
             patch.object(self.o,'MODEL_CONFIG_SHA256',self.o.sha(model)),\
             patch.object(self.o.subprocess,'run',side_effect=lambda *a,**kw:
                subprocess.CompletedProcess([],0,json.dumps(hub).encode(),b'')):
            check=self.o.precheck()
            self.assertEqual(check['healthy_refresh'],self.refresh)
            self.f.pub['read_original_forward_rows'].assert_called_once_with('healthy-current',[])
            legacy.assert_not_called()
            public['current_execution_commission']=dict(self.fee(),account_scope=['LIVE','binance','wrong'])
            with self.assertRaisesRegex(RuntimeError,'HEALTHY_REFRESH_FEE_SCOPE_CHANGED'):self.o.precheck()

    def test_registered_refresh_requires_current_root_and_exact_policy_and_reader(self):
        import subprocess
        from datetime import datetime, timedelta, timezone
        now=datetime.now(timezone.utc)
        account=dict(algorithm='REGISTERED_RETURN_RULE_MINIMUM_V1',drawdown_fraction='0.20',
                     rule_probe=dict(plan_sha256='3'*64,strategy_sha256='4'*64))
        rule=dict(policy=account,start=(now-timedelta(hours=1)).isoformat(),
                  end=(now+timedelta(hours=1)).isoformat(),prereg_sha256='1'*64)
        self.refresh.pop('trade_horizon')
        self.refresh['registered_rule']=rule
        self.refresh['preflight']={'state':'READONLY_MINI_PREFLIGHT_PASSED_NOT_SWITCHED','old_container_id':'old'}
        hub=dict(state='BEFORE_POST_READONLY_PREFLIGHT_PASSED_NO_HOLD_NO_SIGN_NO_ADOPTION',
                 current_predecessor_plan_sha256='2'*64,target_policy=account,
                 public=dict(source_commit='e'*40,current_execution_commission=self.fee()))
        self.f.pub['read_original_forward_rows'].return_value={'rows':[]}
        def check():
            with patch.object(self.o,'original',side_effect=lambda name:{} if 'SWITCH' in name else self.f.pub), \
                 patch.object(self.o,'healthy_refresh_plan',return_value=self.refresh), \
                 patch.object(self.o.subprocess,'run',return_value=subprocess.CompletedProcess([],0,json.dumps(hub).encode())):
                return self.o.precheck()
        self.assertEqual(check()['target_rule_plan_sha256'],'3'*64)
        for change in ({'target_policy':dict(account,drawdown_fraction='0.30')},
                       {'target_policy':dict(account,rule_probe=dict(account['rule_probe'],strategy_sha256='0'*64))},
                       {'current_predecessor_plan_sha256':None},
                       {'public':dict(hub['public'],source_commit='f'*40)}):
            with self.subTest(change=change),patch.dict(hub,change),self.assertRaisesRegex(RuntimeError,'REGISTERED_TARGET'):
                check()
        with patch.dict(rule,end=(now-timedelta(seconds=1)).isoformat()),self.assertRaisesRegex(RuntimeError,'REGISTERED_WINDOW'):
            check()

    def test_initial_healthy_hold_uses_prechecked_root_identity_and_rejects_wrong_receiver(self):
        import contextlib,io,os
        from types import SimpleNamespace as NS
        check=dict(healthy_refresh=self.refresh,mini={},forward_outbox_before={'rows':[]},
            hub={'public':dict(source_commit='e'*40,old_run='healthy-current',api_loaded_source_required_later='d'*40)})
        for scenario in ('valid','wrong-receiver','selected-paper','late-receipt'):
            with self.subTest(scenario=scenario):
                folder=self.f.root/('initial-'+scenario);folder.mkdir()
                check['healthy_refresh']=dict(self.refresh, paper_forward_config_sha256='c'*64) if scenario=='selected-paper' else self.refresh
                frame=dict(state='HUB_HELD_READY_FOR_MINI',source_commit='e'*40,old_run_id='healthy-current',
                    receiver_source_commit=('f'*40 if scenario=='wrong-receiver'else'd'*40),parent_stopped=True,
                    child_managing=True,entries_closed=True,start_fence_armed=True,api_candidate_loaded=True,
                    current_execution_commission=self.fee())
                now=[100]
                if scenario=='late-receipt':
                    check['hub'].update(current_predecessor_plan_sha256='e'*64,meta_sha256='a'*64)
                    frame['publication_until']='2098-01-01T00:00:00+00:00'
                def received(*args,**kwargs):
                    if scenario=='late-receipt':now[0]+=571
                    return self.f.receipt
                read,write=os.pipe();os.write(write,(json.dumps(frame)+'\n').encode());os.close(write)
                stdout=os.fdopen(read,'rb');self.addCleanup(stdout.close)
                process=NS(stdout=stdout,stdin=io.BytesIO(),returncode=0,poll=lambda:0,terminate=Mock())
                process.communicate=lambda **_: (json.dumps({'state':'NEW_LIVE_MULTI_DYNAMIC_LOADED_NOT_A_TRADE_CLAIM'}).encode(),None)
                switch=Mock(return_value={'new_container_id':'cold-target'});wait=Mock(side_effect=received)
                with patch.object(self.o,'OUT',folder),patch.object(self.o,'precheck',return_value=check),\
                     patch.object(self.o,'original',side_effect=lambda name:
                        {'mini_switch':switch}if name=='R187_MINI_OWNER_SWITCH_DRAFT.py'else self.f.pub),\
                     patch.object(self.o.subprocess,'Popen',return_value=process),\
                     patch.object(self.o.time,'monotonic',side_effect=lambda:now[0]),\
                     patch.dict(self.f.pub,wait_original_unique_receipt=wait),contextlib.redirect_stdout(io.StringIO()):
                    if scenario=='wrong-receiver':
                        with self.assertRaisesRegex(RuntimeError,'HUB_HOLD_NOT_CONFIRMED_INSPECT'):self.o.adopt()
                        switch.assert_not_called();wait.assert_not_called()
                    elif scenario=='late-receipt':
                        with self.assertRaisesRegex(RuntimeError,'PUBLICATION_BUDGET_EXHAUSTED'):self.o.adopt()
                        self.assertEqual(process.stdin.getvalue(),b'')
                        self.assertEqual(json.loads((folder/'OWNER_R187_ORIGINAL_FORWARD_RECEIPT.json').read_bytes()),
                                         self.f.receipt)
                        switch.assert_called_once();wait.assert_called_once()
                    else:
                        self.o.adopt()
                        switch.assert_called_once()
                        options = {'paper_config_sha256': 'c'*64} if scenario=='selected-paper' else {}
                        wait.assert_called_once_with('cold-target',[],deadline_seconds=unittest.mock.ANY,**options)

    def test_absent_receipt_can_prepare_only_the_fixed_original_refresh_without_any_action(self):
        check=self.check()
        self.assertEqual(check['state'],'SAME_ENVIRONMENT_HEALTHY_REFRESH_READONLY_READY')
        self.assertEqual(check['healthy_refresh'],self.refresh)
        self.assertFalse(check['financial_write']);self.f.mini['repair'].assert_not_called()
        self.assertFalse((self.f.root/'R187_FAILED_SELECTED_SUCCESSOR').exists())

    def test_a_valid_existing_receipt_does_not_request_any_refresh(self):
        with patch.object(self.o,'healthy_refresh_plan')as refresh:
            check=self.f.precheck()
        self.assertEqual(check['state'],'SAME_ENVIRONMENT_EXISTING_PUBLISHER_READONLY_READY')
        refresh.assert_not_called();self.assertNotIn('healthy_refresh',check)

    def test_a_cold_reader_account_mismatch_is_detected_in_readonly_precheck(self):
        self.f.hub['current_execution_commission']['account_scope']=['LIVE','binance','other-account']
        with self.assertRaisesRegex(RuntimeError,'HEALTHY_REFRESH_FEE_SCOPE_CHANGED'):self.check()
        self.assertFalse((self.f.root/'R187_FAILED_SELECTED_SUCCESSOR').exists())

    def test_unbound_missing_or_changed_public_plan_never_imports_a_switch(self):
        with patch.object(self.o,'SOURCES',self.f.root),patch.object(self.o,'original')as load:
            self.assertIsNone(self.o.healthy_refresh_plan())
            with patch.object(self.o,'HEALTHY_REFRESH_PLAN_SHA256','a'*64):
                with self.assertRaisesRegex(RuntimeError,'FIXED_REFRESH_PLAN_REQUIRED'):
                    self.o.healthy_refresh_plan()
                (self.f.root/'R187_MINI_HEALTHY_REFRESH_PLAN.json').write_bytes(b'{}')
                with self.assertRaisesRegex(RuntimeError,'FIXED_REFRESH_PLAN_CHANGED'):
                    self.o.healthy_refresh_plan()
            load.assert_not_called()

    def fee(self):
        return {'state':'CURRENT_EXECUTION_FEE_PUBLISHED','cache_published':True,
            'producer_id':'research-01','account_scope':['LIVE','binance','frozen-account'],
            'reader_source_commit':'e'*40,'valid_until':'2099-01-01T00:00:00Z',
            'obtained_pairs':self.refresh['pairs']}

    def test_unpublished_mismatched_expired_or_incomplete_fee_cannot_start_the_mini(self):
        cases=[{'cache_published':False},{'producer_id':'other'},
            {'reader_source_commit':'d'*40},{'account_scope':['LIVE','binance','other']},
            {'obtained_pairs':self.refresh['pairs'][:1]},{'valid_until':'2000-01-01T00:00:00Z'}]
        for change in cases:
            with self.subTest(change=change),self.assertRaises(RuntimeError):
                self.o.confirmed_refresh_fee(self.refresh,{'current_execution_commission':dict(self.fee(),**change)})

    def test_short_fee_validity_cannot_consume_the_original_switch_and_receipt_budget(self):
        from datetime import datetime,timedelta,timezone
        fee=dict(self.fee(),valid_until=(datetime.now(timezone.utc)+timedelta(seconds=30)).isoformat())
        with self.assertRaisesRegex(RuntimeError,'HEALTHY_REFRESH_FEE_EXPIRES_BEFORE_PUBLICATION_BUDGET'):
            self.o.confirmed_refresh_fee(self.refresh,{'current_execution_commission':fee},budget_seconds=570)

    def test_original_root_ready_then_one_switch_then_one_original_receipt_and_packet(self):
        import contextlib,io,os
        from types import SimpleNamespace as NS
        check=self.check();order=[]
        frame={'state':'HUB_HELD_READY_FOR_EXISTING_MINI','source_commit':'e'*40,'old_run_id':'old-failed',
            'parent_stopped':True,'child_quiet':True,'child_managing':False,'entries_closed':True,
            'start_fence_armed':True,'intake_ready':True,'receiver_source_commit':'d'*40,
            'current_execution_commission':self.fee()}
        read,write=os.pipe();os.write(write,(json.dumps(frame)+'\n').encode());os.close(write)
        stdout=os.fdopen(read,'rb');self.addCleanup(stdout.close);sent=[]
        class Input(io.BytesIO):
            def write(self,raw):order.append('one-packet');sent.append(raw);return super().write(raw)
        process=NS(stdout=stdout,stdin=Input(),returncode=0,poll=lambda:0,terminate=Mock())
        process.communicate=lambda **_: (json.dumps({'state':'NEW_LIVE_MULTI_DYNAMIC_LOADED_NOT_A_TRADE_CLAIM'}).encode(),None)
        def start(*args,**kwargs):order.append('root-resume');return process
        def switch(*args,**kwargs):
            self.assertEqual(kwargs['refresh'],self.refresh['profile']);order.append('healthy-switch')
            return {'new_container_id':'cold-target'}
        def receipt(*args,**kwargs):
            self.assertEqual(args,('cold-target',[self.f.old]));order.append('original-receipt');return self.f.receipt
        def imports(name):
            return {'mini_switch':switch}if name=='R187_MINI_OWNER_SWITCH_DRAFT.py'else self.f.imports(name)
        with patch.object(self.o,'resume_precheck',return_value=check),\
             patch.object(self.o,'original',side_effect=imports),\
             patch.object(self.o.subprocess,'Popen',side_effect=start),\
             patch.dict(self.f.pub,{'wait_original_unique_receipt':Mock(side_effect=receipt)}),\
             contextlib.redirect_stdout(io.StringIO()):
            self.o.adopt(continuation=True)
        self.assertEqual(order,['root-resume','healthy-switch','original-receipt','one-packet'])
        self.assertEqual(len(sent),1);self.assertEqual(json.loads(sent[0])['digest'],self.f.new)
        self.f.mini['repair'].assert_not_called()

    def test_changed_cold_plan_cannot_reuse_a_prior_local_intent(self):
        check=self.check()
        with patch.object(self.o,'resume_precheck',return_value=check),\
             patch.object(self.o,'original',side_effect=self.f.imports),\
             patch.object(self.o.subprocess,'Popen',side_effect=OSError('NO_ROOT_EFFECT')):
            with self.assertRaises(OSError):self.o.adopt(continuation=True)
        original=(self.f.root/'R187_FAILED_SELECTED_SUCCESSOR/OWNER_R187_RESUME_INTENT.json').read_bytes()
        changed=copy.deepcopy(check);changed['healthy_refresh']['plan_sha256']='8'*64
        with patch.object(self.o,'resume_precheck',return_value=changed),\
             patch.object(self.o.subprocess,'Popen')as process:
            with self.assertRaisesRegex(RuntimeError,'LOCAL_SUCCESSOR_INTENT_CHANGED_INSPECT'):
                self.o.adopt(continuation=True)
        process.assert_not_called()
        self.assertEqual((self.f.root/'R187_FAILED_SELECTED_SUCCESSOR/OWNER_R187_RESUME_INTENT.json').read_bytes(),original)


if __name__=='__main__':unittest.main()
