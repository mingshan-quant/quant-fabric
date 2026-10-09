import importlib.util,json,os,pathlib,sys,tempfile,unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'runtime/worker'))
import qf_dsh_rc2_profile_snapshot as q
import qf_dsh_rc2_owner_migration as m

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.tmp.name)
        self.install=self.root/'global/node_modules/@deepseek-ai/dsh';self.home=self.root/'home';self.profile=self.home/'profiles/headless'
        self.worker=self.root/'worker';self.worker.mkdir();self.profile.mkdir(parents=True)
        old=json.loads((ROOT/'inputs/R1_PUBLIC_SOURCES.json').read_text())
        for key,value in old.items():
            p=self.root/'global/node_modules'/key;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(value)
        api=json.loads((ROOT/'inputs/OFFICIAL_API_SOURCES.json').read_text())
        for package,files in api['packages'].items():
            for name,value in files.items():
                p=self.root/'global/node_modules'/package/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(value)
        self.profile.joinpath('package.json').write_text(json.dumps({'dsh':{'profile':{'bundles':['@deepseek-ai/dsh-base','@deepseek-ai/dsh-headless']}},'private':'DO_NOT_OUTPUT'}))
        for name in ('qf_research_profile_guard.mjs','qf_research_profile_pins.json'):
            (self.worker/name).write_bytes((ROOT/'inputs'/name).read_bytes())
    def tearDown(self):self.tmp.cleanup()
    def run_collect(self,**kw):return q.collect(self.home,self.install,self.worker,**kw)
    def test_real_official_sources_static_shape(self):
        r=self.run_collect();self.assertEqual(r['status'],'STATIC_PUBLIC_PROFILE_OBSERVED_NOT_QUALIFIED',r['first_failure'])
        self.assertEqual(len(r['bundle_sources']),2);self.assertEqual(len(r['api_sources']),7)
        self.assertTrue(all(x['official_rc2_match'] for x in r['api_sources']))
        self.assertEqual(r['skippedBundles']['state'],'NOT_RUNTIME_EVALUATED');self.assertFalse(r['profile_qualified'])
        self.assertNotIn('DO_NOT_OUTPUT',json.dumps(r));self.assertFalse(r['env_files_read'])
        req=m.migration_requirements(r);self.assertTrue(req['public_api_source_binding_complete']);self.assertFalse(req['paid_authorized'])
    def test_no_secret_env_or_config_read(self):
        (self.home/'.env').write_text('NEVER_READ_SECRET')
        (self.profile/'cordis.patch.yml').write_text('- id: x\n  config:\n    password: NEVER_OUTPUT\n    list:\n      - id: NEVER_OUTPUT_ID\n        name: secret\n- id: tools\n  disabled: !!js process.env.SECRET\n')
        r=self.run_collect();text=json.dumps(r)
        self.assertNotIn('NEVER_',text);self.assertNotIn('process.env',text)
        self.assertEqual([x['id'] for x in r['profile_patch']['shape']['entries']],['x','tools'])
        self.assertFalse(any(x['role'].endswith('.env') for x in r['files']))
    def test_bundle_origin_installation_first(self):
        p=self.profile/'node_modules/@deepseek-ai/dsh-base/package.json';p.parent.mkdir(parents=True);p.write_text('INVALID_PROFILE_SHADOW')
        r=self.run_collect();self.assertEqual(r['bundle_sources'][0]['origin'],'INSTALLATION')
        self.assertEqual(r['status'],'STATIC_PUBLIC_PROFILE_OBSERVED_NOT_QUALIFIED')
    def test_missing_bundle_not_invented_runtime_skip(self):
        p=self.profile/'package.json';p.write_text(json.dumps({'dsh':{'profile':{'bundles':['@deepseek-ai/absent']}}}))
        r=self.run_collect();self.assertEqual(r['skippedBundles']['state'],'NOT_RUNTIME_EVALUATED')
        self.assertEqual(r['skippedBundles']['items'][0]['reason'],'NOT_FOUND_IN_BOUND_SEARCH_GLOBAL_FALLBACK_NOT_OBSERVED')
    def test_api_drift_is_unqualified(self):
        p=self.root/'global/node_modules/@deepseek-ai/dsh-agent/lib/index.js';p.write_bytes(p.read_bytes()+b'\n')
        req=m.migration_requirements(self.run_collect());self.assertFalse(req['public_api_source_binding_complete'])
        self.assertIn('@deepseek-ai/dsh-agent',req['unbound_api_packages'])
    def test_project_guard_drift_rejects(self):
        (self.worker/'qf_research_profile_guard.mjs').write_text('fake')
        self.assertEqual(self.run_collect()['first_failure'],'QF_RC2_PROJECT_GUARD_PIN')
    def test_symlink_and_hardlink_reject(self):
        p=self.profile/'package.json';p.unlink();target=self.root/'original';target.write_text('{}');p.symlink_to(target)
        self.assertEqual(self.run_collect()['first_failure'],'QF_RC2_REPARSE')
        p.unlink();os.link(target,p)
        self.assertEqual(self.run_collect()['first_failure'],'QF_RC2_FILE_CUSTODY')
    def test_final_drift_after_api_read(self):
        p=self.profile/'package.json'
        r=self.run_collect(late_check=lambda:p.write_bytes(p.read_bytes()+b'\n'))
        self.assertEqual(r['first_failure'],'QF_RC2_FINAL_DRIFT')
    def test_missing_candidate_insertion_final_reject(self):
        p=self.install/'node_modules/@deepseek-ai/dsh-base/package.json'
        def change():p.parent.mkdir(parents=True);p.write_text('{}')
        self.assertEqual(self.run_collect(late_check=change)['first_failure'],'QF_RC2_ABSENCE_DRIFT')
    def test_exemptions_exact_only_not_granted(self):
        e=q.exemptions(b'{"@deepseek-ai/dsh-base@0.2.0-rc.2":["0.2.0-rc.2"],"bad@*": ["*"]}')
        self.assertEqual(e['invalid_records'],1);self.assertEqual(e['state'],'OBSERVED_NOT_GRANTED')
        self.assertEqual(q.exemptions(b'{"x":1,"x":2}')['accepted'],{})
    def test_peer_ranges_stay_unknown(self):
        x={'name':'@deepseek-ai/x','version':'0.2.0-rc.2','peerDependencies':{'@deepseek-ai/dsh':'^0.2.0'}}
        self.assertEqual(q.peer_status(x,{'accepted':{}},'0.2.0-rc.2')['state'],'UNKNOWN_SEMVER_RANGE')
        x['peerDependencies']['@deepseek-ai/dsh']='0.1.5-rc.1'
        self.assertEqual(q.peer_status(x,{'accepted':{}},'0.2.0-rc.2')['state'],'SKIPPED_EXACT_PEER_MISMATCH')
    def test_duplicate_json_and_bundle_escape(self):
        self.profile.joinpath('package.json').write_text('{"dsh":{},"dsh":{}}')
        self.assertEqual(self.run_collect()['first_failure'],'QF_RC2_JSON_DUPLICATE_KEY')
        self.profile.joinpath('package.json').write_text(json.dumps({'dsh':{'profile':{'bundles':['../../secret']}}}))
        self.assertEqual(self.run_collect()['first_failure'],'QF_RC2_BUNDLES_SHAPE')
    def test_extracted_home_relay_exact_inherited_semantics(self):
        launcher=r'D:\relay\dsh.cmd';delegate=r'D:\dsh\global\dsh.cmd';home=r'D:\synthetic-home'
        raw=('@echo off\nif not defined DSH_HOME set "DSH_HOME='+home+'"\ncall "'+delegate+'" %*\n').encode()
        # Delegated npm grammar is exercised with the original pure parser by a
        # literal fixture; selection fixture pins are explicit synthetic identities.
        import qf_dsh_rc2_profile_snapshot as mod
        leaf={'grammar':'NPM_CMD_V1','entry_relative':r'node_modules\@deepseek-ai\dsh\lib\bin.js'}
        from unittest.mock import patch
        original=mod._routing_launcher_spec
        body=b'SYNTHETIC_DELEGATE'
        def parse(b):return leaf if b==body else original(b)
        def read(p,*_):return raw if p==launcher else body
        args={'home_sha':q.sha(home.encode()),'launcher_sha':q.sha(raw),'delegate_sha':q.sha(body)}
        with patch.object(mod,'_routing_launcher_spec',parse):
            self.assertEqual(q.select_home({},launcher,read,**args)[1]['basis'],'RELAY_DECLARED_DEFAULT')
            self.assertEqual(q.select_home({'dsh_home':home},launcher,read,**args)[1]['basis'],'INHERITED_DSH_HOME')
            with self.assertRaisesRegex(ValueError,'HOME_SELECTION_PIN'):q.select_home({'DSH_HOME':r'D:\wrong'},launcher,read,**args)
            with self.assertRaisesRegex(ValueError,'HOME_AMBIGUOUS'):q.select_home({'DSH_HOME':home,'dsh_home':home},launcher,read,**args)
    def test_rc2_overlay_disables_settings_without_mutation(self):
        entries=[{'id':'x'+str(i),'name':name} for i,name in enumerate(sorted(m.RC2_KEEP|{'@deepseek-ai/dsh-settings','@deepseek-ai/dsh-llm-retry'}))]
        before=json.dumps(entries);r=m.rc2_overlay(entries)
        self.assertEqual(json.dumps(entries),before);self.assertFalse(r['paid_authorized'])
        self.assertTrue(next(x for x in r['entries'] if x['name']=='@deepseek-ai/dsh-settings')['disabled'])
        self.assertTrue(next(x for x in r['entries'] if x['name']=='@deepseek-ai/dsh-llm-retry')['disabled'])
        entries.append({'id':'old','name':'@deepseek-ai/dsh-settings-file'})
        with self.assertRaisesRegex(ValueError,'OLD_OWNER_MIX'):m.rc2_overlay(entries)
    def test_overlay_scope_and_missing_owner_reject(self):
        entries=[{'id':str(i),'name':x} for i,x in enumerate(sorted(m.RC2_KEEP|{'@deepseek-ai/dsh-settings'}))]
        entries[0]['filter']='unsafe'
        with self.assertRaisesRegex(ValueError,'UNSUPPORTED_SCOPE'):m.rc2_overlay(entries)
        entries[0].pop('filter');entries.pop()
        with self.assertRaises(ValueError):m.rc2_overlay(entries)
    def test_cli_fixed_shape_and_no_platform_execution(self):
        with self.assertRaisesRegex(ValueError,'FIXED_CLI'):q.main(['--home','arbitrary'])
        if os.name!='nt':
            with self.assertRaisesRegex(ValueError,'WINDOWS_ONLY'):q.main(['--collect-selected-headless'])
if __name__=='__main__':unittest.main(verbosity=2)
