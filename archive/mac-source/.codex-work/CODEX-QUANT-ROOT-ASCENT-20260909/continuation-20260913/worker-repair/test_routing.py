"""Offline Builder tests using the actual published official composition library."""
import ast
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import types
import socket
import uuid
import sys
from datetime import datetime, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

B = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('candidate_helper', B/'deepseek_harness_canary.py')
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)
RUNTIME = B/'test-runtime'
RUNTIME.mkdir(exist_ok=True)
DEPENDENCIES = B.parent/'worker/test-runtime/node_modules'
PROBE_RESULTS = []
if not (RUNTIME/'node_modules').exists():
    (RUNTIME/'node_modules').symlink_to(DEPENDENCIES, target_is_directory=True)


class OfficialCompositionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='fixture-',dir=RUNTIME)
        self.root = Path(self.tmp.name)
        self.home = self.root/'home'
        self.profile = self.home/'profiles/headless'
        self.profile.mkdir(parents=True)
        self.anchor = self.root/'app/package.json'
        self.anchor.parent.mkdir()
        (self.anchor.parent/'lib').mkdir()
        (self.anchor.parent/'lib/bin.js').write_text('// fixture launch identity, not executed\n')
        self.anchor.write_text(json.dumps({'name':'@deepseek-ai/dsh','version':'0.1.5-rc.1','bin':{'dsh':'lib/bin.js'}}))
        (self.profile/'package.json').write_text(json.dumps({'dsh':{'profile':{
            'bundles':['@deepseek-ai/dsh-base','@deepseek-ai/dsh-headless'],'patchReload':'startup'}}}))
        self.input = {'home':str(self.home),'anchor':str(self.anchor),'cwd':str(self.root)}
        self.env = dict(os.environ, DSH_HOME=str(self.home))
        for key in ('NODE_OPTIONS','NODE_PATH'): self.env.pop(key,None)

    def tearDown(self):
        self.tmp.cleanup()

    def run_probe(self, program=None):
        proc = subprocess.run(['node','-e',program or h.ROUTING_PROGRAM],input=json.dumps(self.input),
                              capture_output=True,text=True,env=self.env,cwd=self.root,timeout=30)
        self.assertEqual(proc.stderr,'')
        self.assertNotIn('SECRET_SENTINEL',proc.stdout)
        try: result=json.loads(proc.stdout)
        except Exception: self.fail('no sanitized JSON: '+repr(proc.stdout[:200]))
        PROBE_RESULTS.append({'case':self.id(),'returncode':proc.returncode,'result':result,
                              'program_sha256':hashlib.sha256((program or h.ROUTING_PROGRAM).encode()).hexdigest()})
        return result

    def settings(self, text):
        (self.home/'settings.yaml').write_text(text)

    def patch(self, text, home=False):
        ((self.home if home else self.profile)/'cordis.patch.yml').write_text(text)

    def test_native_default_flash_and_no_mutation(self):
        (self.home/'.credentials.yaml').write_text('SECRET_SENTINEL: do-not-open\n')
        before={str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        result=self.run_probe()
        self.assertTrue(result['status_ok'],result)
        self.assertEqual(result['configured_default_selection']['model'],'deepseek-flash')
        self.assertEqual(result['migration']['decision'],'KEEP_FLASH')
        self.assertEqual(result['loaded_model'],'NOT_BOOTED')
        self.assertEqual(before,{str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_no_credential_file_or_research_session_is_opened(self):
        guard = "const readGuard=fs.readFileSync.bind(fs); fs.readFileSync=(p,...a)=>{if(String(p).includes('.credentials') || String(p).includes('sessions')) fail('FORBIDDEN_READ'); return readGuard(p,...a)};"
        instrument=h.ROUTING_PROGRAM.replace("let stage = 'PROGRAM_INPUT';", "let stage = 'PROGRAM_INPUT';"+guard)
        self.assertTrue(self.run_probe(instrument)['status_ok'])

    def test_settings_overrides_native_composition_model_only(self):
        self.settings('# keep\nagent-default-model:\n  model: deepseek-v4-pro # chosen\n  reasoningEffort: high\nllm-deepseek:\n  apiKey: SECRET_SENTINEL\n')
        before=(self.home/'settings.yaml').read_bytes()
        r=self.run_probe()
        self.assertTrue(r['status_ok'],r)
        self.assertEqual(r['configured_default_selection']['model'],'deepseek-v4-pro')
        self.assertEqual(r['configured_default_selection']['reasoningEffort'],'high')
        self.assertEqual(r['migration']['decision'],'MODEL_ONLY_MIGRATION_CANDIDATE')
        self.assertEqual(r['migration']['expected_settings_sha256'],hashlib.sha256(before).hexdigest())
        expected=before.replace(b'deepseek-v4-pro',b'"deepseek-flash"')
        self.assertEqual(r['migration']['candidate_settings_sha256'],hashlib.sha256(expected).hexdigest())
        self.assertEqual((self.home/'settings.yaml').read_bytes(),before)

    def test_home_patch_beats_profile_and_settings_beats_both(self):
        self.patch('- id: agent-default-model\n  config: {provider: deepseek-official, model: deepseek-v4-pro}\n')
        self.patch('- id: agent-default-model\n  config: {provider: deepseek-official, model: deepseek-chat}\n',home=True)
        self.settings('agent-default-model: {model: deepseek-flash}\n')
        r=self.run_probe()
        self.assertTrue(r['status_ok'],r)
        self.assertEqual(r['composition_default_selection']['model'],'deepseek-chat')
        self.assertEqual(r['configured_default_selection']['model'],'deepseek-flash')

    def test_model_alias_not_misrepresented_as_flash(self):
        self.settings('agent-default-model: {model: deepseek-chat}\n')
        r=self.run_probe()
        self.assertTrue(r['status_ok'],r)
        self.assertEqual(r['configured_default_selection']['model'],'deepseek-chat')
        self.assertEqual(r['migration']['decision'],'MODEL_ONLY_MIGRATION_CANDIDATE')

    def test_duplicate_key_is_rejected_without_source_echo(self):
        self.settings('agent-default-model: {model: deepseek-flash, model: SECRET_SENTINEL}\n')
        r=self.run_probe()
        self.assertFalse(r['status_ok'])
        self.assertEqual(r['failure_reason'],'CONFIG_PARSE_OR_DUPLICATE_KEY')

    def test_yaml_alias_is_rejected(self):
        self.settings('a: &route {provider: deepseek-official, model: deepseek-flash}\nagent-default-model: *route\n')
        self.assertEqual(self.run_probe()['failure_reason'],'YAML_ALIAS_REFUSED')

    def test_dynamic_settings_tag_never_evaluated(self):
        self.settings('agent-default-model: {model: !!js "deepseek-flash"}\n')
        self.assertEqual(self.run_probe()['failure_reason'],'SETTINGS_TAG_REFUSED')

    def test_dynamic_composition_route_refused(self):
        self.patch('- id: agent-default-model\n  config: {provider: deepseek-official, model: !!js "process.env.SECRET_SENTINEL"}\n')
        self.assertEqual(self.run_probe()['failure_reason'],'MODEL_ID_NOT_REVIEWED')

    def test_unknown_provider_no_automatic_migration(self):
        self.settings('agent-default-model: {provider: other, model: deepseek-flash}\n')
        self.assertEqual(self.run_probe()['failure_reason'],'PROVIDER_NOT_OFFICIAL_ROUTE')

    def test_broken_parse_safe_error(self):
        self.settings('SECRET_SENTINEL: [\n')
        self.assertFalse(self.run_probe()['status_ok'])

    def test_custom_settings_not_scanned(self):
        self.patch('- id: settings\n  config: {path: SECRET_SENTINEL}\n')
        self.assertEqual(self.run_probe()['failure_reason'],'CUSTOM_SETTINGS_LOCATION_REQUIRES_REVIEW')

    def test_symlink_settings_not_read(self):
        outside=self.root/'private.yaml'
        outside.write_text('SECRET_SENTINEL\n')
        (self.home/'settings.yaml').symlink_to(outside)
        self.assertEqual(self.run_probe()['failure_reason'],'CONFIG_LINK_REFUSED')

    def test_changed_read_set_refused(self):
        self.settings('agent-default-model: {model: deepseek-flash}\n')
        instrument=h.ROUTING_PROGRAM.replace("stage='READ_SET_REVALIDATION';", "stage='READ_SET_REVALIDATION'; fs.appendFileSync(settingsPath,'# race\\n');")
        self.assertEqual(self.run_probe(instrument)['failure_reason'],'SOURCE_CHANGED_DURING_READ')

    def test_missing_file_appears_during_read_refused(self):
        instrument=h.ROUTING_PROGRAM.replace("stage='READ_SET_REVALIDATION';", "stage='READ_SET_REVALIDATION'; fs.writeFileSync(settingsPath,'{}\\n');")
        self.assertEqual(self.run_probe(instrument)['failure_reason'],'SOURCE_CHANGED_DURING_READ')

    def test_wrong_cli_version_fails(self):
        self.anchor.write_text(json.dumps({'name':'@deepseek-ai/dsh','version':'0.1.5-rc.2','bin':{'dsh':'lib/bin.js'}}))
        self.assertEqual(self.run_probe()['failure_reason'],'INSTALLED_DSH_VERSION_OR_ENTRY_UNREVIEWED')

    def test_retired_profile_no_silent_normalization(self):
        p=self.profile/'package.json'
        v=json.loads(p.read_text());v['dsh']['profile']['bundles'].insert(1,'@deepseek-ai/dsh-web-app');p.write_text(json.dumps(v))
        before=p.read_bytes()
        self.assertEqual(self.run_probe()['failure_reason'],'PROFILE_REQUIRES_OFFICIAL_NORMALIZATION')
        self.assertEqual(before,p.read_bytes())

    def test_disabled_default_cannot_be_attested(self):
        self.patch('- id: agent-default-model\n  disabled: true\n')
        self.assertEqual(self.run_probe()['failure_reason'],'ROUTE_OWNER_MISSING_OR_AMBIGUOUS')

    def test_routing_row_dynamic_condition_is_refused(self):
        self.patch('- id: agent-default-model\n  disabled: !!js false\n')
        self.assertEqual(self.run_probe()['failure_reason'],'ROUTING_ROW_RUNTIME_CONDITION_UNSUPPORTED')

    def test_patch_alias_is_refused(self):
        self.patch('- id: agent-default-model\n  config: &route {provider: deepseek-official, model: deepseek-flash}\n')
        self.assertEqual(self.run_probe()['failure_reason'],'YAML_ALIAS_REFUSED')

    def test_bounded_oversize_settings_refused(self):
        self.settings('#'+('x'*4194305))
        self.assertEqual(self.run_probe()['failure_reason'],'NOT_BOUNDED_REGULAR_FILE')

    def test_no_settings_owner_uses_composition(self):
        self.patch('- id: settings\n  disabled: true\n')
        self.settings('agent-default-model: {model: deepseek-v4-pro}\n')
        r=self.run_probe()
        self.assertTrue(r['status_ok'],r)
        self.assertEqual(r['configured_default_selection']['model'],'deepseek-flash')
        self.assertEqual(r['selection_basis'],'official_composition_no_settings_provider')

    def test_repeat_restart_same_input_identity(self):
        a=self.run_probe(); b=self.run_probe()
        self.assertTrue(a['status_ok'],a)
        self.assertEqual(a,b)

    def test_worker_install_env_is_not_fresh_model_workspace_env(self):
        (self.root/'.env').write_text('NODE_OPTIONS=SECRET_SENTINEL\n')
        self.assertTrue(self.run_probe()['status_ok'])

    def test_home_env_bootstrap_failure_visible_but_secret_safe(self):
        (self.home/'.env').write_text('NODE_OPTIONS=SECRET_SENTINEL\n')
        r=self.run_probe()
        self.assertFalse(r['status_ok'])
        self.assertEqual(r['failure_stage'],'OFFICIAL_ENVIRONMENT_VALIDATION')

    def test_wrong_settings_provider_type_cannot_claim_usable_config(self):
        self.patch('- id: settings\n  config: {watch: "SECRET_SENTINEL"}\n')
        self.assertEqual(self.run_probe()['failure_reason'],'SETTINGS_PROVIDER_CONFIG_UNSUPPORTED')

    def test_misplaced_reasoning_is_not_runtime_effort(self):
        self.patch('- id: agent-default-model\n  config: {provider: deepseek-official, model: deepseek-flash, reasoningEffort: high}\n')
        self.assertEqual(self.run_probe()['failure_reason'],'COMPOSITION_MODEL_SCHEMA_UNSUPPORTED')

    def default_home(self, value=None):
        # Node's own homedir reads HOME on POSIX and USERPROFILE on Windows.
        # Neither the process user's real home nor another profile is searched.
        os_home=self.root/'os-home'
        os_home.mkdir()
        target=os_home/'.dsh'
        self.home.rename(target)
        self.home=target
        self.profile=target/'profiles/headless'
        self.env.update(HOME=str(os_home),USERPROFILE=str(os_home))
        self.env.pop('DSH_HOME',None)
        if value is not None: self.env['DSH_HOME']=value
        self.input.pop('home',None)
        return os_home

    def test_official_default_unset_home_is_composed_readonly(self):
        self.default_home()
        before={str(p):p.read_bytes() for p in self.home.rglob('*') if p.is_file()}
        result=self.run_probe()
        self.assertTrue(result['status_ok'],result)
        self.assertEqual(result['home_resolution']['basis'],'OFFICIAL_NODE_HOMEDIR_DEFAULT')
        self.assertEqual(result['home_identity_sha256'],hashlib.sha256(str(self.home).encode()).hexdigest())
        self.assertFalse(result['home_resolution']['profile_search'])
        self.assertFalse(result['home_resolution']['home_created'])
        expected=json.loads((DEPENDENCIES/'@deepseek-ai/dsh-home-paths/package.json').read_text())['version']
        self.assertEqual(result['component_versions']['@deepseek-ai/dsh-home-paths'],expected)
        self.assertEqual(result['configured_default_selection']['model'],'deepseek-flash')
        self.assertEqual(result['loaded_model'],'NOT_BOOTED')
        self.assertEqual(result['requested_model'],'NO_NEW_MODEL_REQUEST')
        self.assertEqual(result['returned_model'],'NO_NEW_MODEL_RESPONSE')
        self.assertEqual(before,{str(p):p.read_bytes() for p in self.home.rglob('*') if p.is_file()})

    def test_official_default_blank_env_matches_unset(self):
        self.default_home()
        for value in ('','   ','\t'):
            with self.subTest(override=value):
                self.env['DSH_HOME']=value
                result=self.run_probe()
                self.assertTrue(result['status_ok'],result)
                self.assertEqual(result['home_resolution']['basis'],'OFFICIAL_NODE_HOMEDIR_DEFAULT')

    def test_explicit_home_wins_over_os_home_without_search(self):
        self.env.update(HOME=str(self.root/'absent-os-home'),USERPROFILE=str(self.root/'absent-os-home'))
        result=self.run_probe()
        self.assertTrue(result['status_ok'],result)
        self.assertEqual(result['home_resolution']['basis'],'OFFICIAL_ENV_DSH_HOME')
        self.assertEqual(result['home_identity_sha256'],hashlib.sha256(str(self.home).encode()).hexdigest())
        self.assertFalse((self.root/'absent-os-home').exists())

    def test_unset_home_ignores_program_input_home(self):
        self.default_home()
        self.input['home']=str(self.root/'SECRET_SENTINEL-not-authority')
        result=self.run_probe()
        self.assertTrue(result['status_ok'],result)
        self.assertEqual(result['home_resolution']['basis'],'OFFICIAL_NODE_HOMEDIR_DEFAULT')

    def test_default_missing_profile_actionable_and_no_initialization(self):
        self.default_home()
        (self.profile/'package.json').unlink()
        result=self.run_probe()
        self.assertFalse(result['status_ok'])
        self.assertEqual(result['failure_stage'],'PROFILE_IDENTITY')
        self.assertEqual(result['runtime_error_code'],'ENOENT')
        self.assertEqual(result['home_resolution']['basis'],'OFFICIAL_NODE_HOMEDIR_DEFAULT')
        self.assertEqual(result['next_action'],'VERIFY_EXISTING_SYSTEM_HEADLESS_PROFILE_AT_RESOLVED_HOME_NO_SEARCH_OR_CREATION')
        self.assertFalse((self.profile/'package.json').exists())
        self.assertFalse((self.profile/'cordis.yml').exists())

    def test_default_missing_home_does_not_fall_back_to_other_profile(self):
        self.env.pop('DSH_HOME')
        self.env.update(HOME=str(self.root/'absent-os-home'),USERPROFILE=str(self.root/'absent-os-home'))
        # An existing alternate self.home must not be discovered or reused.
        result=self.run_probe()
        self.assertFalse(result['status_ok'])
        self.assertEqual(result['runtime_error_code'],'ENOENT')
        self.assertEqual(result['home_resolution']['basis'],'OFFICIAL_NODE_HOMEDIR_DEFAULT')
        self.assertFalse((self.root/'absent-os-home').exists())

    def test_default_home_access_denied_is_not_nonexistent(self):
        self.default_home()
        guard="const originalRead=fs.readFileSync.bind(fs);fs.readFileSync=(p,...a)=>{if(String(p).includes('profiles') && String(p).endsWith('package.json')){const e=new Error('SECRET_SENTINEL');e.code='EACCES';throw e;}return originalRead(p,...a)};"
        program=h.ROUTING_PROGRAM.replace("let stage = 'PROGRAM_INPUT';","let stage = 'PROGRAM_INPUT';"+guard)
        result=self.run_probe(program)
        self.assertFalse(result['status_ok'])
        self.assertEqual(result['runtime_error_code'],'EACCES')
        self.assertEqual(result['next_action'],'VERIFY_SYSTEM_READ_ACCESS_TO_RESOLVED_PROBE_INPUT')

    def test_invalid_explicit_home_keeps_v112_absolute_local_gate(self):
        for value in ('relative','~/.dsh','//server/share','\\\\server\\share'):
            with self.subTest(value=value):
                self.env['DSH_HOME']=value
                result=self.run_probe()
                self.assertFalse(result['status_ok'])
                self.assertEqual(result['failure_reason'],'EXPLICIT_LOCAL_DSH_HOME_REQUIRED')

    def test_home_changed_during_probe_fails_closed(self):
        self.default_home()
        program=h.ROUTING_PROGRAM.replace("stage='READ_SET_REVALIDATION';", "process.env.DSH_HOME=path.join(home,'changed');stage='READ_SET_REVALIDATION';")
        self.assertEqual(self.run_probe(program)['failure_reason'],'HOME_IDENTITY_CHANGED_DURING_PROBE')

    def test_default_home_does_not_read_credentials_sessions_or_list_profiles(self):
        self.default_home()
        self.settings('agent-default-model: {model: deepseek-flash}\nllm-deepseek: {apiKey: SECRET_SENTINEL}\n')
        guard="const guardedRead=fs.readFileSync.bind(fs);fs.readFileSync=(p,...a)=>{if(String(p).includes('.credentials') || String(p).includes('sessions'))fail('FORBIDDEN_READ');return guardedRead(p,...a)};fs.readdirSync=()=>fail('FORBIDDEN_PROFILE_SCAN');globalThis.fetch=()=>fail('FORBIDDEN_NETWORK');"
        program=h.ROUTING_PROGRAM.replace("let stage = 'PROGRAM_INPUT';","let stage = 'PROGRAM_INPUT';"+guard)
        self.assertTrue(self.run_probe(program)['status_ok'])


class HandlerTests(unittest.TestCase):
    def method(self):
        t=ast.parse((B/'local_worker_client.py').read_text())
        n=next(n for n in ast.walk(t) if isinstance(n,ast.FunctionDef) and n.name=='_execute_deepseek_harness_attestation')
        ns={'json':json,'VERSION':'1.1.23.113'}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[n],type_ignores=[])),'handler','exec'),ns)
        return ns[n.name]

    def invoke(self,params,payload=None):
        probe=Mock(return_value={'returncode':0,'_stdout_full':json.dumps(payload or {}),'stderr':'SECRET_SENTINEL'})
        final=Mock(side_effect=lambda a,b,c,d:c)
        o=SimpleNamespace(_deepseek_harness_probe=probe,_finalize_light_evidence=final)
        result=self.method()(o,'isolated-test-task',params)
        self.assertNotIn('SECRET_SENTINEL',json.dumps(result)) if params.get('attestation_scope') else None
        return result,probe

    def params(self):
        return dict(attestation_scope='effective_routing_v1',expected_worker_version='1.1.23.113',
                    read_only=True,no_model_call=True,research_only=True,trading_forbidden=True)

    def test_new_scope_failure_not_wrapped_success(self):
        r,p=self.invoke(self.params(),{'status_ok':False,'schema_version':'qf_dsh_effective_routing_v1'})
        self.assertFalse(r['status_ok']);p.assert_called_once_with('effective_routing',timeout=40)

    def test_new_scope_success_contract(self):
        r,p=self.invoke(self.params(),dict(status_ok=True,schema_version='qf_dsh_effective_routing_v1',no_model_call=True,read_only=True))
        self.assertTrue(r['status_ok'])

    def test_bad_scope_version_flags_no_probe(self):
        for key,value in [('attestation_scope','shell'),('expected_worker_version','1.1.23.111'),('no_model_call',False),('read_only',False)]:
            v=self.params();v[key]=value
            r,p=self.invoke(v);self.assertFalse(r['status_ok']);p.assert_not_called()

    def test_legacy_call_unchanged(self):
        r,p=self.invoke({}, {'legacy':True})
        self.assertTrue(r['status_ok']);p.assert_called_once_with('attestation',timeout=45)

    def test_legacy_helper_functions_identical(self):
        before=ast.parse((B.parent/'worker/baseline/deepseek_harness_canary.py').read_text())
        after=ast.parse((B/'deepseek_harness_canary.py').read_text())
        new={n.name:ast.dump(n) for n in after.body if isinstance(n,ast.FunctionDef)}
        for n in before.body:
            if isinstance(n,ast.FunctionDef) and n.name not in ('main','blind_hypothesis'):
                self.assertEqual(ast.dump(n),new[n.name],n.name)

    def test_merged_research_functions_exact_challenger_candidate(self):
        expected=ast.parse((B.parent/'research/candidate/deepseek_harness_canary.py').read_text())
        actual=ast.parse((B/'deepseek_harness_canary.py').read_text())
        old={n.name:ast.dump(n) for n in expected.body if isinstance(n,ast.FunctionDef)}
        new={n.name:ast.dump(n) for n in actual.body if isinstance(n,ast.FunctionDef)}
        for name in ('blind_hypothesis','blind_response_schema_errors'):
            self.assertEqual(old[name],new[name])


class MergedResponseTests(unittest.TestCase):
    def test_actual_worker_handler_all_twelve_response_cases(self):
        research=B.parent/'research'
        with tempfile.TemporaryDirectory(prefix='response-fixture-',dir=RUNTIME) as td:
            root=Path(td)
            handler=next(n for n in ast.walk(ast.parse((B/'local_worker_client.py').read_text()))
                         if isinstance(n,ast.FunctionDef) and n.name=='_execute_deepseek_harness_blind_hypothesis')
            ns={'json':json,'hashlib':hashlib,'uuid':uuid}
            exec(compile(ast.Module(body=[handler],type_ignores=[]),'actual-worker-method','exec'),ns)
            task=json.loads((research/'behavior-current/serialized-task.json').read_bytes())['task']
            def save(name,value):
                p=root/name;p.write_text(json.dumps(value,sort_keys=True))
                return {'path':name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
            ns.update(Path=Path,RUN=root,CALLS=[],contract=SimpleNamespace(digest=lambda x:hashlib.sha256(
                json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()),
                helper=h,copy=copy,patch=patch,types=types,task=task,save=save,invoke=ns[handler.name])
            consume=next(n for n in ast.parse((research/'challenge.py').read_text()).body
                         if isinstance(n,ast.FunctionDef) and n.name=='consume')
            exec(compile(ast.Module(body=[consume],type_ignores=[]),'challenger-consume-ast','exec'),ns)
            cases=[('positive_flow_4h',None,True),
                ('positive_abstain',lambda r:r.update(abstain=True,operator_id='',response='',horizon_hours=0,direction=0,minimum_events=0),True),
                ('nonnumeric_minimum',lambda r:r.update(minimum_events='sixty'),False),
                ('boolean_horizon',lambda r:r.update(horizon_hours=True),False),
                ('scalar_requirements',lambda r:r.update(independent_test_requirements='not-a-list'),False),
                ('boolean_minimum',lambda r:r.update(minimum_events=True),False),
                ('negative_minimum',lambda r:r.update(minimum_events=-1),False),
                ('fractional_horizon',lambda r:r.update(horizon_hours=4.0),False),
                ('string_abstain',lambda r:r.update(abstain='false'),False),
                ('boolean_direction',lambda r:r.update(direction=True),False),
                ('object_list_member',lambda r:r.update(falsifiers=[{}]),False),
                ('null_hypothesis',lambda r:r.update(hypothesis=None),False)]
            results=[]
            with patch.object(socket.socket,'connect',side_effect=AssertionError('network_forbidden')), \
                 patch.object(subprocess,'Popen',side_effect=AssertionError('process_forbidden')), \
                 patch.object(tempfile,'tempdir',str(root)):
                for name,change,expected in cases:
                    with self.subTest(name=name):
                        evidence,ref=ns['consume'](name,change)
                        self.assertIs(evidence['status_ok'],expected)
                        results.append({'case':name,'expected':expected,'actual':evidence['status_ok'],'raw':ref})
            # Keep these synthetic raw envelopes in our own branch, not any
            # project economic ledger or the other Builder's write surface.
            proof=B/'merged-response-proof'
            proof.mkdir(exist_ok=True)
            import shutil
            for p in root.rglob('*.json'):
                target=proof/p.relative_to(root);target.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(p,target)
            (proof/'RESULTS.json').write_text(json.dumps({'test_only':True,'cases':results,
                'actual_model_calls':0,'economic_dispatches':0,'helper_sha256':hashlib.sha256((B/'deepseek_harness_canary.py').read_bytes()).hexdigest()},indent=2))


class ProcessWrapperTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=RUNTIME)
        self.root=Path(self.tmp.name)
        (self.root/'node_modules/@deepseek-ai/dsh').mkdir(parents=True)
        (self.root/'node_modules/@deepseek-ai/dsh/package.json').write_text('{}')
        (self.root/'node.exe').write_bytes(b'fixture-node')
        self.shim=self.root/'dsh.cmd'
        self.shim.write_text('"%dp0%\\node.exe" "%dp0%\\node_modules\\@deepseek-ai\\dsh\\lib\\bin.js" %*')
        self.env={'DSH_HOME':str(self.root/'home')}
        self.run=Mock(return_value=SimpleNamespace(returncode=0,stdout=json.dumps({
            'schema_version':'qf_dsh_effective_routing_v1','status_ok':True}),stderr='SECRET_SENTINEL'))
        tree=ast.parse((B/'deepseek_harness_canary.py').read_text())
        node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='effective_routing_attestation')
        self.ns=dict(os=SimpleNamespace(name='nt',environ=self.env),Path=Path,
            _is_system_process=Mock(return_value=True),shutil=SimpleNamespace(which=lambda _:str(self.shim)),
            json=json,hashlib=hashlib,__file__=str(B/'deepseek_harness_canary.py'),ROUTING_PROGRAM=h.ROUTING_PROGRAM,
            subprocess=SimpleNamespace(run=self.run,TimeoutExpired=subprocess.TimeoutExpired))
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'wrapper','exec'),self.ns)
        self.call=self.ns['effective_routing_attestation']

    def tearDown(self): self.tmp.cleanup()

    def test_fixed_program_no_arbitrary_cli_or_model_argument(self):
        r=self.call(); self.assertTrue(r['status_ok'],r)
        args,kwargs=self.run.call_args
        self.assertEqual(args[0],[str(self.root/'node.exe'),'-e',h.ROUTING_PROGRAM])
        self.assertEqual(kwargs['timeout'],30)
        self.assertNotIn('SECRET_SENTINEL',json.dumps(r))
        self.assertEqual(r['process_identity']['token_sid'],'S-1-5-18')

    def test_spoofed_system_environment_not_identity(self):
        self.env['USERNAME']='SYSTEM';self.ns['_is_system_process'].return_value=False
        self.assertEqual(self.call()['failure_reason'],'SYSTEM_PROCESS_IDENTITY_REQUIRED')
        self.run.assert_not_called()

    def test_missing_explicit_home_uses_fixed_node_resolver_no_python_guess(self):
        self.env.pop('DSH_HOME')
        result=self.call()
        self.assertTrue(result['status_ok'],result)
        self.run.assert_called_once()
        request=json.loads(self.run.call_args.kwargs['input'])
        self.assertNotIn('home',request)
        self.assertNotIn('DSH_HOME',self.run.call_args.kwargs['env'])
        self.assertNotIn('DSH_HOME',self.env)

    def test_node_injection_env_refused(self):
        self.env['NODE_OPTIONS']='--require SECRET_SENTINEL'
        self.assertEqual(self.call()['failure_reason'],'NODE_INJECTION_ENVIRONMENT_REQUIRES_REVIEW')
        self.run.assert_not_called()

    def test_wrong_shim_target_refused(self):
        self.shim.write_text('node OTHER\\bin.js')
        self.assertEqual(self.call()['failure_reason'],'NPM_SHIM_IDENTITY_NOT_PROVEN')
        self.run.assert_not_called()

    def test_malformed_or_timeout_output_never_echoes_secrets(self):
        self.run.return_value.stdout='SECRET_SENTINEL'
        self.assertNotIn('SECRET_SENTINEL',json.dumps(self.call()))
        self.run.side_effect=subprocess.TimeoutExpired(['SECRET_SENTINEL'],30,output='SECRET_SENTINEL')
        self.assertEqual(self.call()['failure_reason'],'ROUTING_PROBE_TIMEOUT')


class SuccessorIdentityTests(unittest.TestCase):
    def test_only_version_changed_in_client(self):
        before=(B.parent/'worker/local_worker_client.py').read_bytes()
        after=(B/'local_worker_client.py').read_bytes()
        self.assertEqual(after,before.replace(b'VERSION = "1.1.23.112"',b'VERSION = "1.1.23.113"',1))

    def test_all_other_helper_function_asts_unchanged_from_112(self):
        before=ast.parse((B.parent/'worker/deepseek_harness_canary.py').read_text())
        after=ast.parse((B/'deepseek_harness_canary.py').read_text())
        functions=lambda tree:{n.name:ast.dump(n) for n in tree.body if isinstance(n,ast.FunctionDef)}
        left,right=functions(before),functions(after)
        self.assertEqual(set(left),set(right))
        for name in left:
            if name!='effective_routing_attestation': self.assertEqual(left[name],right[name],name)


if __name__=='__main__':
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__]))
    refs={}
    for name,path in {'helper':B/'deepseek_harness_canary.py','client':B/'local_worker_client.py',
                      'test':Path(__file__),'preimage_helper':B.parent/'worker/deepseek_harness_canary.py',
                      'preimage_client':B.parent/'worker/local_worker_client.py',
                      'raw112':B.parent/'routing-raw-evidence.json'}.items():
        refs[name]={'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    (B/'test-results.json').write_text(json.dumps({'status':'PASS' if result.wasSuccessful() else 'FAIL',
        'generated_at':datetime.now(timezone.utc).isoformat(),'tests':result.testsRun,
        'failures':len(result.failures),'errors':len(result.errors),'inputs':refs,
        'windows_runtime_proof':'NOT_RUN_CANDIDATE_ONLY','model_calls':0,'cloud_writes':0,
        'new_home_cases':10,'reused_112_behavior_tests':40,'successor_identity_tests':2,
        'raw_node_probes':PROBE_RESULTS,
        'failure_cases':[{'test':test.id(),'trace':trace} for test,trace in result.failures+result.errors]},indent=2)+'\n')
    sys.exit(0 if result.wasSuccessful() else 1)
