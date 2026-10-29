"""Public startup/recovery counterexamples; no launchctl, Docker or VM action."""
from pathlib import Path
from types import SimpleNamespace
import copy,hashlib,importlib.util,json,os,plistlib,shutil,subprocess,sys,tempfile,unittest
from unittest.mock import patch
BASE=Path(__file__).resolve().parents[1]
def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
A=module('startup_adapter',BASE/'adapters/macos/run_local_factory.py')
T=module('startup_tool',BASE/'tools/mini_launchagent.py')
N=module('startup_node',BASE/'producer/node_runtime_v1.py')
def put(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x))


class Startup(unittest.TestCase):
    def setUp(self):
        # Public Linux CI models the requested Mac host contract; all native
        # operations below are mocked. Actual Mac/ARM observations are separate.
        platform_patch=patch.object(sys,'platform','darwin');platform_patch.start();self.addCleanup(platform_patch.stop)
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name).resolve()
        self.release=self.root/'release';self.data=self.root/'data';self.data.mkdir();self.release.mkdir()
        self.adapter=self.release/'adapters/macos/run_local_factory.py';self.adapter.parent.mkdir(parents=True);shutil.copyfile(BASE/'adapters/macos/run_local_factory.py',self.adapter)
        reader=self.release/'producer/node_runtime_v1.py';reader.parent.mkdir();shutil.copyfile(BASE/'producer/node_runtime_v1.py',reader)
        public_script=self.release/'producer/public_market_proxy_v1.py';shutil.copyfile(BASE/'core/producer/public_market_proxy_v1.py',public_script)
        put(self.release/'config/qfthin_bt.json',{'datadir':'/qf/data'})
        source={'source_commit':'a'*40,'files':{'adapters/macos/run_local_factory.py':{'sha256':T.sha(self.adapter)},
            'producer/node_runtime_v1.py':{'sha256':T.sha(reader)},
            'producer/public_market_proxy_v1.py':{'bytes':public_script.stat().st_size,'sha256':T.sha(public_script)}}}
        put(self.release/'NODE_SOURCE_MANIFEST.json',source)
        self.node={'schema_version':2,'node_id':'fixture','platform':'darwin','root':str(self.release),
            'python':str(Path(sys.executable).resolve()),'data_dir':str(self.data),'producer':{'producer_id':'research-01','display_name':'研究工蜂一号'},
            'source_commit':'a'*40,'source_manifest_sha256':T.sha(self.release/'NODE_SOURCE_MANIFEST.json'),
            'runtime':{'kind':'colima-arm64','docker_context':'colima-quant-fabric','image':N.FT_IMAGE,'cpus':14,
                       'memory_bytes':32*1024**3,'concurrency':1,'total_threads':4}}
        self.node_path=self.root/'node.json';put(self.node_path,self.node)
        binary=self.root/'synthetic-cli';binary.write_text('SYNTHETIC_NOT_EXECUTED')
        self.plan={'schema_version':1,'label':T.LABEL,'uid':os.getuid(),'python':self.node['python'],'colima':str(binary),'docker':str(binary),
            'profile':'quant-fabric','context':'colima-quant-fabric','proxy_container':'qf-mini-public-fixture-proxy',
            'adapter':str(self.adapter),'adapter_sha256':T.sha(self.adapter),'node_config':str(self.node_path),
            'node_config_sha256':T.sha(self.node_path),'public_network':'qf-mini-public-fixture',
            'factory_container':'qf-mini-fixture','tool_sha256':T.sha(T.__file__)}
        public={'schema_version':1,'plan_id':'c'*64,'metadata_sha256':'b'*64,'proxy_source_sha256':T.sha(public_script),
            'endpoint':'http://qf-public-egress:8080/https://fapi.binance.com/fapi/v1'}
        put(self.release/'freeze/public_egress.json',public)
        self.contract={'schema_version':1,'scope':'PUBLIC_MARKET_GET_ONLY','source_manifest_sha256':self.node['source_manifest_sha256'],
            'image_id':'sha256:SYNTHETIC','config':{'User':'1000:1000','Entrypoint':['python'],
            'Cmd':['-B','/qf/code/producer/public_market_proxy_v1.py','--state-dir','/qf/state','--plan-id','c'*64,
                   '--upstream-proxy','http://host.lima.internal:1082'],
            'Env':{'PATH':'SYNTHETIC_IMAGE_DEFAULT','QF_PUBLIC_METADATA_SHA256':'b'*64}},
            'host_config':{'NetworkMode':'bridge','ReadonlyRootfs':True,'Privileged':False,'PortBindings':{},
                'CapDrop':['ALL'],'CapAdd':None,'SecurityOpt':['no-new-privileges'],'NanoCpus':4_000_000_000,'Memory':8*1024**3,
                'PidsLimit':256,'RestartPolicy':{'Name':'on-failure','MaximumRetryCount':3},'PidMode':'','IpcMode':'private',
                'PublishAllPorts':False,'Tmpfs':{'/tmp':'rw,nosuid,noexec,size=256m'}},
            'mounts':[{'Type':'volume','Name':'qf-mini-public-code','Destination':'/qf/code','RW':False},
                      {'Type':'volume','Name':'qf-mini-public-state','Destination':'/qf/state','RW':True}],
            'network_names':['bridge',self.plan['public_network']],
            'code_files':{'producer/public_market_proxy_v1.py':source['files']['producer/public_market_proxy_v1.py']}}
        self.proxy_plan_raw=(json.dumps(T.proxy_plan_document(self.contract),sort_keys=True,separators=(',',':'),ensure_ascii=False)+'\n').encode()
        self.contract['code_files']['PUBLIC_PROXY_PLAN.json']={'bytes':len(self.proxy_plan_raw),'sha256':hashlib.sha256(self.proxy_plan_raw).hexdigest()}
        p=self.root/'proxy_contract.json';put(p,self.contract);self.plan.update(proxy_contract=str(p),proxy_contract_sha256=T.sha(p))
        self.proxy={'Image':'sha256:SYNTHETIC','Config':{k:copy.deepcopy(v) for k,v in self.contract['config'].items() if k!='Env'},
            'HostConfig':copy.deepcopy(self.contract['host_config']),'Mounts':copy.deepcopy(self.contract['mounts']),
            'State':{'Running':False},'NetworkSettings':{'Networks':{'bridge':{},self.plan['public_network']:{'Aliases':['qf-public-egress']}},'Ports':{}}}
        self.proxy['Config'].update(Labels={'qf.source_manifest':self.node['source_manifest_sha256']},
            Env=[k+'='+v for k,v in self.contract['config']['Env'].items()])
        self.bundle=self.root/'bundle'
    def test_prepare_is_data_only_and_user_domain(self):
        with patch.object(T,'command',side_effect=AssertionError('no command while preparing')):v=T.prepare(self.plan,self.bundle)
        self.assertEqual(v['state'],'PREPARED_NOT_INSTALLED');p=T.plist(self.plan,self.bundle)
        self.assertNotIn('UserName',p);self.assertEqual(p['ThrottleInterval'],60)
        self.assertEqual(p['KeepAlive'],{'SuccessfulExit':False});self.assertEqual(v['cold_boot'],'UNKNOWN')
    def test_launchd_path_resolves_selected_clis_without_interactive_shell(self):
        binaries=self.root/'selected-bin';binaries.mkdir()
        selected={}
        for name in ('docker','colima'):
            path=binaries/name;path.write_text('#!/bin/sh\nprintf "selected-'+name+'\\n"\n');path.chmod(0o755)
            selected[name]=str(path)
        default='/usr/bin:/bin:/usr/sbin:/sbin'
        # A system CLI may exist on CI; it must never be executed by this test.
        # The default launchd environment cannot resolve the selected binaries.
        for name,path in selected.items():self.assertNotEqual(shutil.which(name,path=default),path)
        plan=dict(self.plan,**selected)
        with patch.dict(os.environ,{'PATH':'/untrusted-interactive-shell-only'}):T.prepare(plan,self.bundle)
        actual=plistlib.loads((self.bundle/(T.LABEL+'.plist')).read_bytes())['EnvironmentVariables']
        self.assertEqual(actual,{'PATH':str(binaries)+':'+default})
        program="import json,shutil,subprocess;print(json.dumps({n:{'resolved':shutil.which(n),'stdout':subprocess.check_output([n],text=True).strip()} for n in ('docker','colima')}))"
        child=subprocess.run([sys.executable,'-I','-B','-c',program],env=actual,capture_output=True,text=True,timeout=5,check=True)
        observed=json.loads(child.stdout)
        for name,path in selected.items():self.assertEqual(observed[name],{'resolved':path,'stdout':'selected-'+name})
    def test_draft_freezes_exact_creation_argv_source_and_plan_without_execution(self):
        image={'Architecture':'arm64','Os':'linux','Id':'sha256:'+'f'*64,
            'RepoDigests':[self.node['runtime']['image']],'Config':{'Env':['PATH=SYNTHETIC_IMAGE_DEFAULT']}}
        ip=self.root/'image.json';put(ip,[image]);out=self.root/'draft'
        state=self.root/'public-state';state.mkdir();(state/'exchangeInfo.json').write_bytes(b'SYNTHETIC_PUBLIC_METADATA')
        public=T.load(self.release/'freeze/public_egress.json');public['metadata_sha256']=T.sha(state/'exchangeInfo.json')
        put(self.release/'freeze/public_egress.json',public)
        put(state/'ledger.json',{'schema_version':1,'plan_id':public['plan_id'],'max_new_bytes':2_000_000_000,
            'charged_new_bytes':77,'cache':{'bytes':(state/'exchangeInfo.json').stat().st_size,'sha256':public['metadata_sha256']}})
        with patch.object(T,'command',side_effect=AssertionError('draft cannot execute')):
            result=T.draft(self.node_path,ip,out,python=self.node['python'],colima=self.plan['colima'],docker=self.plan['docker'],state_seed=state)
        self.assertEqual(result['state'],'DRAFT_NOT_EXECUTED');plan=T.load(out/'plan.json');contract=T.load(out/'proxy_contract.json')
        self.assertEqual(plan['factory_container'],'qf-mini-fixture');self.assertEqual(contract['network_names'],['bridge','qf-mini-public-fixture'])
        self.assertEqual(contract['code_files']['PUBLIC_PROXY_PLAN.json']['sha256'],T.sha(out/'proxy-code/PUBLIC_PROXY_PLAN.json'))
        commands=T.load(out/'PROVISION_COMMANDS.json',262144)['commands']
        self.assertEqual(T.load(out/'PROVISION_COMMANDS.json',262144)['charged_new_bytes_preserved'],77)
        self.assertTrue(any('--restart' in c and 'on-failure:3' in c for c in commands))
        self.assertFalse(any(c[-2:]==['start',plan['proxy_container']] for c in commands))
        seed=next(c for c in commands if 'PUBLIC_CACHE_SEED_VERIFIED' in c[-1]);compile(seed[-1],'<synthetic-seed>','exec')
        self.assertFalse(any('type=bind' in x or '/var/run/docker.sock' in x for c in commands for x in c))
        with self.assertRaisesRegex(ValueError,'draft_must_be_new'):
            T.draft(self.node_path,ip,out,python=self.node['python'],colima=self.plan['colima'],docker=self.plan['docker'],state_seed=state)
    def test_changed_source_and_wrong_profile_rejected(self):
        with self.assertRaisesRegex(ValueError,'startup_existing_vm_scope'):T.validate(dict(self.plan,profile='new-vm'))
        self.adapter.write_text('changed')
        with self.assertRaisesRegex(ValueError,'startup_fixed_source'):T.validate(self.plan)
    def test_existing_profile_missing_does_not_create_vm(self):
        T.prepare(self.plan,self.bundle)
        with patch.object(T.Path,'home',return_value=self.root/'home'),patch.object(T,'command',side_effect=AssertionError('must not create VM')):
            with self.assertRaisesRegex(ValueError,'existing_profile_required'):T.run(self.plan,self.bundle)
    def test_paused_agent_runs_no_vm_or_container_command(self):
        T.prepare(self.plan,self.bundle);(self.bundle/'.paused').write_text('paused\n')
        with patch.object(T,'command',side_effect=AssertionError('paused')):self.assertEqual(T.run(self.plan,self.bundle),0)
    def test_vm_cache_then_factory_order_and_bad_proxy_refuses_factory(self):
        T.prepare(self.plan,self.bundle);home=self.root/'home';marker=home/'.colima/quant-fabric/colima.yaml';marker.parent.mkdir(parents=True);marker.write_text('SYNTHETIC_PROFILE_MARKER_ONLY')
        proxy=copy.deepcopy(self.proxy)
        calls=[]
        def cmd(args,**kw):
            calls.append(args)
            if 'network' in args:return SimpleNamespace(returncode=0,stdout=json.dumps([{'Internal':True,'Driver':'bridge'}]))
            if 'image' in args:return SimpleNamespace(returncode=0,stdout=json.dumps([{'Id':'sha256:SYNTHETIC'}]))
            if 'inspect' in args:return SimpleNamespace(returncode=0,stdout=json.dumps([proxy]))
            if 'run' in args:return SimpleNamespace(returncode=0,stdout='PUBLIC_PROXY_CODE_AND_PLAN_VERIFIED')
            return SimpleNamespace(returncode=0,stdout='0')
        with patch.object(T.Path,'home',return_value=home),patch.object(T,'command',side_effect=cmd):
            self.assertEqual(T.run(self.plan,self.bundle),0)
            start_proxy=next(i for i,c in enumerate(calls) if 'start' in c and self.plan['proxy_container'] in c)
            adapter=next(i for i,c in enumerate(calls) if '--resume-existing' in c)
            self.assertLess(start_proxy,adapter);self.assertIn('wait',calls[-1])
            calls.clear();proxy['Mounts'][0]['Type']='bind'
            with self.assertRaisesRegex(ValueError,'startup_proxy_mount_changed'):T.run(self.plan,self.bundle)
            self.assertFalse(any('--resume-existing' in c for c in calls))
    def test_proxy_same_label_cannot_hide_command_env_caps_network_or_mount_drift(self):
        T.validate_proxy(self.node,self.plan,self.contract,self.proxy,{'Id':'sha256:SYNTHETIC'})
        cases=[]
        x=copy.deepcopy(self.proxy);x['Config']['Cmd']+=['--unexpected'];cases.append(x)
        x=copy.deepcopy(self.proxy);x['Config']['Env']+=['API_KEY=SYNTHETIC'];cases.append(x)
        x=copy.deepcopy(self.proxy);x['HostConfig']['CapAdd']=['SYS_ADMIN'];cases.append(x)
        x=copy.deepcopy(self.proxy);x['HostConfig']['SecurityOpt']=[];cases.append(x)
        x=copy.deepcopy(self.proxy);x['NetworkSettings']['Networks']['unexpected']={};cases.append(x)
        x=copy.deepcopy(self.proxy);x['Mounts'][0]['Name']='qf-mini-public-wrong-code';cases.append(x)
        x=copy.deepcopy(self.proxy);x['HostConfig']['Memory']*=2;cases.append(x)
        for x in cases:
            with self.assertRaises(ValueError):T.validate_proxy(self.node,self.plan,self.contract,x,{'Id':'sha256:SYNTHETIC'})
    def test_proxy_code_and_readonly_plan_real_hash_checker_rejects_changed_bytes(self):
        code=self.root/'proxy-code';(code/'producer').mkdir(parents=True)
        shutil.copyfile(self.release/'producer/public_market_proxy_v1.py',code/'producer/public_market_proxy_v1.py')
        (code/'PUBLIC_PROXY_PLAN.json').write_bytes(self.proxy_plan_raw)
        def run_checker(args,**kw):
            self.assertIn('none',args);self.assertIn('type=volume,src=qf-mini-public-code,dst=/qf/code,readonly',args)
            program=args[-1].replace("pathlib.Path('/qf/code')",'pathlib.Path('+repr(str(code))+')')
            done=subprocess.run([sys.executable,'-I','-B','-c',program],capture_output=True,text=True)
            return done
        with patch.object(T,'command',side_effect=run_checker):
            T.verify_proxy_code([],self.node,self.contract,'qf-mini-public-code')
            (code/'producer/public_market_proxy_v1.py').write_text('SAME_LABEL_CHANGED_SOURCE')
            with self.assertRaisesRegex(ValueError,'startup_proxy_code_unverified'):T.verify_proxy_code([],self.node,self.contract,'qf-mini-public-code')
    def test_install_pause_resume_withdraw_only_manages_owned_user_agent(self):
        T.prepare(self.plan,self.bundle);home=self.root/'home';calls=[]
        def cmd(args,**kw):calls.append(args);return SimpleNamespace(returncode=1 if 'print' in args else 0,stdout='')
        with patch.object(T.Path,'home',return_value=home),patch.object(T,'command',side_effect=cmd):
            T.operate('install',self.plan,self.bundle);target=home/'Library/LaunchAgents'/(T.LABEL+'.plist');self.assertTrue(target.exists())
            T.operate('pause',self.plan,self.bundle);self.assertTrue((self.bundle/'.paused').exists())
            T.operate('resume',self.plan,self.bundle);self.assertFalse((self.bundle/'.paused').exists())
            T.operate('withdraw',self.plan,self.bundle);self.assertFalse(target.exists());self.assertTrue((self.bundle/'plan.json').exists())
        self.assertFalse(any('sudo' in x or 'system' in x or 'stop' in x or 'volume' in x for call in calls for x in call))
    def existing(self):
        plan={'container':'qf-mini-fixture','runtime_volume':'qf-mini-fixture-runtime','data_volume':'qf-mini-fixture-data',
            'source_manifest_sha256':'a'*64,'network':'none','historical_dedup':'UNKNOWN','cpu_limit':4}
        env={'QF_THIN_ROOT':'/qf/runtime','QF_THIN_DATA_DIR':'/qf/data','QF_THIN_PYTHON':'/usr/local/bin/python',
            'QF_LOCAL_RESEARCH_ONLY':'1','QF_RESEARCH_CONCURRENCY':'1','QF_TOTAL_RESEARCH_THREADS':'4','QF_HISTORY_DEDUP':'UNKNOWN'}
        current={'Image':'sha256:SYNTHETIC','Config':{'Labels':{'qf.source_manifest':'a'*64},'User':'1000:1000','Entrypoint':['python'],
            'Cmd':['-B','/qf/runtime/producer/loop.py','--root','/qf/runtime','--resident'],'Env':[k+'='+v for k,v in env.items()]},
            'HostConfig':{'NetworkMode':'none','ReadonlyRootfs':True,'Privileged':False,'PortBindings':{},'NanoCpus':4_000_000_000,
            'Memory':32*1024**3,'PidsLimit':256,'CapDrop':['ALL'],'CapAdd':None,'SecurityOpt':['no-new-privileges'],
            'RestartPolicy':{'Name':'no','MaximumRetryCount':0}},'State':{'Running':False,'Status':'exited','Pid':0,'Dead':False},
            'Mounts':[{'Type':'volume','Name':plan['runtime_volume'],'Destination':'/qf/runtime','RW':True},
                      {'Type':'volume','Name':plan['data_volume'],'Destination':'/qf/data','RW':False}]}
        return plan,current
    def test_recovery_identity_checks_mounts_image_environment_and_restart_policy(self):
        plan,current=self.existing();A.validate_existing(self.node,plan,current,'sha256:SYNTHETIC')
        cases=[]
        for k,v in [('Image','sha256:wrong')]:x=copy.deepcopy(current);x[k]=v;cases.append(x)
        x=copy.deepcopy(current);x['Mounts'][0]['Type']='bind';cases.append(x)
        x=copy.deepcopy(current);x['Config']['Env'].append('QF_RESEARCH_CONCURRENCY=4');cases.append(x)
        x=copy.deepcopy(current);x['Config']['Env'].append('API_KEY=SYNTHETIC');cases.append(x)
        x=copy.deepcopy(current);x['HostConfig']['RestartPolicy']['Name']='always';cases.append(x)
        for x in cases:
            with self.assertRaisesRegex(ValueError,'mini_existing_container_identity'):A.validate_existing(self.node,plan,x,'sha256:SYNTHETIC')
    def test_resume_requires_explicit_option_and_never_recreates_or_resets(self):
        plan,current=self.existing();calls=[]
        def run(args,**kw):
            call=args[3:];calls.append(call)
            if call[:2]==['image','inspect']:data=[{'Architecture':'arm64','Os':'linux','Id':'sha256:SYNTHETIC'}]
            elif call[:1]==['info']:data={'Architecture':'aarch64','NCPU':14,'MemTotal':40*1024**3}
            elif call[:2]==['container','inspect']:data=[current]
            elif call[:1]==['run']:return SimpleNamespace(returncode=0,stdout='EXISTING_FROZEN_SOURCE_VERIFIED')
            else:return SimpleNamespace(returncode=0,stdout='')
            return SimpleNamespace(returncode=0,stdout=json.dumps(data))
        with patch.object(A.subprocess,'run',side_effect=run):
            self.assertEqual(A.execute(self.node,plan)['state'],'EXISTING_EXITED_REQUIRES_RECOVERY_START')
            self.assertFalse(any(c[:1]==['start'] for c in calls));calls.clear()
            self.assertEqual(A.execute(self.node,plan,resume_existing=True)['state'],'EXISTING_STARTED_ORIGINAL_LOOP_RECONCILES')
        self.assertEqual(sum(c[:1]==['start'] for c in calls),1)
        self.assertFalse(any(c[0] in ('create','cp','rm','volume') for c in calls))


if __name__=='__main__':unittest.main(verbosity=2)
