"""Current HOME fixtures + actual mandatory source functions. No SDK initializer/Hub IO."""
import ast
import contextlib
import copy
import filecmp
import hashlib
import importlib.metadata
import importlib.util
import json
import logging
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

HERE = Path(__file__).absolute().parent
sp = importlib.util.spec_from_file_location('builder', HERE / 'build_r4.py')
g = importlib.util.module_from_spec(sp); sp.loader.exec_module(g)
OLD, OLDLOADER, NEW, LOADER, SPEC, SID, BINDING, EVIDENCE, BODIES, RULES = g.assemble()
CALLS = json.loads(json.loads(EVIDENCE['REPORT216_CONFIG_HOME_MANDATORY_SOURCE_CALL_MAP.json'])['stdout'])
R3 = HERE.parent / 'report-native-binding-state-link-r3'


def selected(raw, names, ns, filename):
    nodes = [n for n in ast.parse(raw).body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in names]
    assert {n.name for n in nodes} == set(names)
    futures = [n for n in ast.parse(raw).body if isinstance(n, ast.ImportFrom) and n.module == '__future__']
    body = ast.Module(body=[*futures, *nodes], type_ignores=[])
    ast.fix_missing_locations(body); exec(compile(body, str(filename), 'exec', dont_inherit=True), ns)
    # Whole-module compilation preserves CPython import-aware code generation.
    codes = {c.co_name:c for c in compile(raw, str(filename), 'exec', dont_inherit=True).co_consts
             if isinstance(c, types.CodeType)}
    for name in names:
        value = ns[name]
        if isinstance(value, types.FunctionType):
            target = getattr(value, '__wrapped__', value)
            target.__code__ = codes[name]


class HomeTests(unittest.TestCase):
    def setUp(self):
        root = HERE / 'fixtures'; root.mkdir(mode=0o700, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=root); self.root = Path(self.temp.name).resolve()
        self.home, self.sdk = self.root / 'home', self.root / 'sdk'
        self.home.mkdir(mode=0o700); self.sdk.mkdir(mode=0o700)
        for role in (*BINDING['subdirectories'], 'backups', 'backups/config'):
            (self.home / role).mkdir(mode=0o700, parents=True, exist_ok=True)
        (self.home / 'backups').chmod(0o755)
        self.config_path = self.home / 'config.yaml'
        self.config_path.write_bytes(g.enc({'plugins': {'enabled': ['retained-provider'], 'disabled': []}, 'fixture': 1}))
        self.config_path.chmod(0o600)
        self.soul = self.home / 'SOUL.md'; self.soul.write_bytes(b'Custom current identity, not a legacy scaffold.\n'); self.soul.chmod(0o644)
        self.good = self.home / 'backups/config/config.yaml.good.20261015-current'
        self.good.write_bytes(self.config_path.read_bytes()); self.good.chmod(0o600)
        self.modules = {}
        def create(name, raw, definitions=None):
            rel = name.replace('.', '/') + '.py'
            if name == 'providers':rel = 'providers/__init__.py'
            path = self.sdk / rel; path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            path.write_bytes(raw); path.chmod(0o600)
            module = types.ModuleType(name); module.__file__ = str(path)
            module.__dict__.update(Path=Path, os=os, sys=sys, contextlib=contextlib, DEFAULT_KEEP=5)
            if definitions is None:exec(compile(raw, str(path), 'exec', dont_inherit=True), module.__dict__)
            else:selected(raw, definitions, module.__dict__, path)
            self.modules[name] = module
            return module
        const = create('hermes_constants', (R3 / 'sdk-originals/hermes_constants.py').read_bytes(),
                       ['get_managed_system', 'apply_secure_dir_policy', '_container_or_chmod_skipped',
                        '_chown_to_hermes_uid', '_resolve_hermes_uid_gid'])
        const.__dict__.update(_IGNORED_MANAGED_VALUES={'brew', 'homebrew'}, _MANAGED_FALSE_VALUES={'false','0','no','off'},
                              _MANAGED_TRUE_VALUES=('true','1','yes'), _LEGACY_MANAGED_SYSTEM='nixos',
                              get_hermes_home=lambda:self.home, _detect_container=lambda:False,
                              assert_named_profile_home_live=lambda home:None)
        self.fixture_config_raw = ('from __future__ import annotations\n'
            'def is_legacy_template_soul(text):\n    return text.startswith("# LEGACY")\n\n' +
            '\n'.join(row['original_utf8'] for row in CALLS['selected']) + '\n' +
            json.loads(BODIES['hermes_cli/config.py'])['selected'][0]['original_utf8']).encode()
        self.config = create('hermes_cli.config', self.fixture_config_raw)
        self.config.__dict__.update(get_managed_system=const.get_managed_system, apply_secure_dir_policy=const.apply_secure_dir_policy,
            get_hermes_home=lambda:self.home, _HERMES_HOME_SUBDIRS=tuple(BINDING['subdirectories']), _HERMES_HOME_ENSURED=set(),
            DEFAULT_SOUL_MD='replacement MUST NOT BE WRITTEN', _secure_file=lambda p:self.fail('secure_file repair'),
            copy=copy, _CONFIG_LOCK=threading.RLock(), _LOAD_CONFIG_CACHE={}, _CONFIG_PARSE_FAILURES={},
            _LAST_EXPANDED_CONFIG_BY_PATH={}, DEFAULT_CONFIG={'plugins': {'enabled':['unchanged-default']}},
            get_config_path=lambda:self.config_path, _load_config_cache_sig=lambda p:('fixture-stat','fixture-cache'),
            _load_config_cache_hit=lambda *a:None, fast_safe_load=json.load,
            _deep_merge=lambda a,b:{**a,**b}, _canonicalize_config=lambda x:x, _expand_env_vars=lambda x:x,
            _merge_managed_overlay=lambda x:(x,{}), _env_ref_snapshot=lambda *a:{},
            _last_known_good_fallback=lambda *a:self.fail('repair fallback forbidden'))
        self.config.fast_safe_load = lambda stream:json.loads(stream.read())
        self.config.load_config = lambda:self.config._load_config_impl(want_deepcopy=True)
        self.config.cfg_get = lambda cfg,*keys,default=None: cfg.get(keys[0],{}).get(keys[1],default)
        create('hermes_cli.config_home', BODIES['hermes_cli/config_home.py'],
               ['HomeInitializationError', '_directory_links', '_operator_owned_links', '_ensure_directory', 'initialize_home'])
        backups = create('hermes_cli.config_backups', BODIES['hermes_cli/config_backups.py'],
                         ['backups_dir', 'list_config_backups', 'backup_config', '_sweep_legacy_siblings'])
        backups.__dict__.update(BACKUPS_SUBDIR=Path('backups/config'), DEFAULT_KEEP=5, filecmp=filecmp,
            shutil=shutil,time=time,logger=logging.getLogger('fixture'),
            _LEGACY_SIBLING_GLOBS=('config.yaml.bak.[0-9]*','config.yaml.corrupt.*.bak','config.yaml.bak-pre-migrate-*'))
        plugins = create('hermes_cli.plugins_discovery', BODIES['hermes_cli/plugins_discovery.py'],
                         ['_get_enabled_plugins','_get_disabled_plugins'])
        plugins.cfg_get = self.config.cfg_get
        alias = types.ModuleType('hermes_cli.plugins'); alias._get_enabled_plugins = plugins._get_enabled_plugins
        alias._get_disabled_plugins = plugins._get_disabled_plugins; self.modules['hermes_cli.plugins'] = alias
        providers = create('providers', BODIES['providers/__init__.py'], ['_discover_entry_point_providers'])
        providers.logger = logging.getLogger('fixture')
        pkg = types.ModuleType('hermes_cli'); pkg.__path__ = [str(self.sdk / 'hermes_cli')]; self.modules['hermes_cli'] = pkg
        moa = types.ModuleType('hermes_cli.moa_config'); moa.apply_user_moa_presets = lambda *a:None
        self.modules['hermes_cli.moa_config'] = moa
        self.env = mock.patch.dict(os.environ, {'HERMES_HOME':str(self.home)})
        self.env.start()
        self.old_scalars = {k:os.environ.pop(k,None) for k in BINDING['unset_environment']}
        self.modpatch = mock.patch.dict(sys.modules, self.modules); self.modpatch.start()
        self.binding = copy.deepcopy(BINDING); self.binding['home'] = str(self.home); self.binding['owner_uid'] = os.getuid()
        self.binding['init_sources'] = {rel:{'bytes':(self.sdk/rel).stat().st_size,'sha256':g.sha((self.sdk/rel).read_bytes())}
                                       for rel in BINDING['init_sources']}
        self.ns = dict(contextlib=contextlib, hashlib=hashlib, json=json, os=os, Path=Path, sys=sys)
        names = ['ReportNativeFailure','_native_need','_native_code_equal','_native_symbol', '_report_home_noop_scope',
                 '_report_pm_no_bootstrap','_report_pm_state_scope']
        selected(NEW['operating_report.py'], names, self.ns, self.sdk/'report-fixture.py')
        self.ns['_REPORT_NATIVE_BINDING'] = {'sdk_root':str(self.sdk)}
        self.ns['_REPORT_HOME_NOOP_BINDING'] = self.binding

    def tearDown(self):
        self.modpatch.stop(); self.env.stop(); self.temp.cleanup()

    def guard(self):return self.ns['_report_pm_no_bootstrap']()
    def refused(self, call, predicate=None):
        with self.assertRaises(self.ns['ReportNativeFailure']) as caught:call()
        if predicate:self.assertEqual(caught.exception.predicate,predicate)
        return caught.exception
    def inventory(self):
        return {str(p.relative_to(self.home)):(g.sha(p.read_bytes()),p.stat().st_mode,p.stat().st_ino)
                for p in self.home.rglob('*') if p.is_file() and not p.is_symlink()}
    def discover(self):
        # Installed entry-point enumeration is a fixture seam, never ep.load().
        ep = types.SimpleNamespace(name='not-enabled-provider',load=lambda:self.fail('provider must not load'))
        with mock.patch.object(importlib.metadata,'entry_points',return_value={'hermes_agent.plugins':[ep]}):
            self.modules['providers']._discover_entry_point_providers()

    def test_original_chain_R3_failure_R4_all_native_noops_and_backup_skip(self):
        old = dict(self.ns); selected(OLD['operating_report.py'],['_report_pm_no_bootstrap'],old,self.sdk/'old-report.py')
        def old_attempt():
            with old['_report_pm_no_bootstrap']():self.discover()
        self.refused(old_attempt,'PM_WRITE_OUTSIDE_LEASE_SCOPE')
        before=self.inventory(); modes={p:p.stat().st_mode for p in self.home.rglob('*') if p.is_dir()}
        with self.guard() as state:self.discover()
        self.assertEqual(before,self.inventory())
        self.assertEqual(modes,{p:p.stat().st_mode for p in modes})
        self.assertGreaterEqual(state['home_noop']['existing_mkdir'],12)
        self.assertEqual(state['home_noop']['same_mode_chmod'],11)
        self.assertTrue(state['home_noop']['native_nonlegacy_SOUL_checked'])
        self.assertTrue(state['home_noop']['content_permissions_preserved'])
        self.assertTrue(state['home_noop']['ctime_changed_roles'])
        self.assertEqual(self.config.load_config()['plugins']['enabled'],['retained-provider'])

    def test_evolved_config_SOUL_new_good_and_safe_recreated_directory_accepted_next_window(self):
        with self.guard():self.discover()
        self.config_path.write_bytes(g.enc({'plugins':{'enabled':['retained-provider'],'disabled':[]},'evolved':2}))
        self.soul.write_bytes(b'A legitimately evolved personal identity.\n')
        good=self.good.with_name('config.yaml.good.20991231-new');good.write_bytes(self.config_path.read_bytes());good.chmod(0o600)
        memory=self.home/'memories';memory.rmdir();memory.mkdir(mode=0o700)
        before=self.inventory()
        with self.guard():self.discover()
        self.assertEqual(before,self.inventory())

    def test_missing_directory_not_created(self):
        path=self.home/'sessions';path.rmdir()
        self.refused(lambda:self.guard().__enter__())
        self.assertFalse(path.exists())

    def test_permission_repair_refused_not_applied(self):
        path=self.home/'sessions';path.chmod(0o755)
        self.refused(lambda:self.guard().__enter__(),'HOME_NOOP_REPAIR_REQUIRED')
        self.assertEqual(path.stat().st_mode&0o777,0o755)

    def test_legacy_soul_requires_maintenance_and_is_not_rewritten(self):
        self.soul.write_bytes(b'# LEGACY fixture\n');before=self.soul.read_bytes()
        def attempt():
            with self.guard():self.discover()
        self.refused(attempt,'HOME_NOOP_REPAIR_REQUIRED');self.assertEqual(before,self.soul.read_bytes())

    def test_mismatched_or_missing_good_refused_without_new_backup(self):
        self.good.write_bytes(b'different')
        self.refused(lambda:self.guard().__enter__(),'HOME_NOOP_REPAIR_REQUIRED')
        self.assertEqual(len(list((self.home/'backups/config').iterdir())),1)
        self.good.unlink()
        self.refused(lambda:self.guard().__enter__(),'HOME_NOOP_REPAIR_REQUIRED')

    def test_real_PM_link_original_lock_leases_then_native_HOME_chain(self):
        spec=importlib.util.spec_from_file_location('r3_pm_fixture',R3/'test_state_link.py')
        mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
        mod.HERE=HERE
        case=mod.StateLinkTests('runTest');case.setUp()
        try:
            self.ns['_REPORT_PM_STATE_LINK_BINDING']=case.contract
            runtime=case.originals()
            before=(case.physical/'.install.lock').stat().st_ino
            with self.ns['_report_pm_no_bootstrap'](dependency_state=case.logical):
                with runtime['runtime_lock'](case.root) as held:
                    self.assertTrue(held)
                    runtime['recover_publication'](case.root)
                    release=runtime['lease_generation'](case.environment)
                    self.discover()
                    release()
            self.assertEqual(before,(case.physical/'.install.lock').stat().st_ino)
            self.assertEqual(list((case.environment.parent/'.leases').iterdir()),[])
            journal=case.physical/'publication.json';journal.write_bytes(b'UNKNOWN preserved')
            self.refused(lambda:self.ns['_report_pm_no_bootstrap'](dependency_state=case.logical).__enter__(),
                         'PM_PUBLICATION_PENDING')
            self.assertEqual(journal.read_bytes(),b'UNKNOWN preserved')
        finally:case.tearDown()

    def test_all_content_write_roles_and_process_creation_refused(self):
        for path in (self.soul,self.good,self.home/'backups/config/new',self.home/'memories/new'):
            def attempt():
                with self.guard():path.write_bytes(b'forbidden')
            self.refused(attempt,'PM_WRITE_OUTSIDE_LEASE_SCOPE')
        def process():
            with self.guard():sys.audit('subprocess.Popen','not-executed')
        self.refused(process)

    def test_legacy_sweep_candidate_refused_not_moved(self):
        path=self.home/'config.yaml.bak.20200101';path.write_bytes(b'preserved')
        self.refused(lambda:self.guard().__enter__(),'HOME_NOOP_REPAIR_REQUIRED')
        self.assertEqual(path.read_bytes(),b'preserved')

    def test_symlink_and_permission_or_UID_changing_calls_refused(self):
        def chmod():
            with self.guard():os.chmod(self.home/'sessions',0o755)
        self.refused(chmod,'PM_WRITE_OUTSIDE_LEASE_SCOPE')
        def chown():
            with self.guard():os.chown(self.home,os.getuid(),os.getgid())
        self.refused(chown,'PM_WRITE_OUTSIDE_LEASE_SCOPE')
        path=self.home/'sessions';path.rmdir();path.symlink_to(self.home/'logs',target_is_directory=True)
        self.refused(lambda:self.guard().__enter__())

    def test_file_writes_and_fake_managed_and_network_are_denied_first_failure_sticky(self):
        before=self.config_path.read_bytes(); first=None
        def attempt():
            nonlocal first
            with self.guard():
                try:self.config_path.write_bytes(b'forbidden')
                except self.ns['ReportNativeFailure'] as e:first=e
                try:sys.audit('socket.connect','not-executed')
                except self.ns['ReportNativeFailure'] as e:self.assertIs(e,first)
        self.assertIs(self.refused(attempt,'PM_WRITE_OUTSIDE_LEASE_SCOPE'),first)
        self.assertEqual(self.config_path.read_bytes(),before)
        def managed():
            with self.guard():os.environ['HERMES_MANAGED']='true'
        self.refused(managed,'HOME_NOOP_REPAIR_REQUIRED')
        self.assertNotIn('HERMES_MANAGED',os.environ)

    def test_snapshot_drift_and_monkeypatched_native_function_refused(self):
        scope=self.ns['_report_home_noop_scope']();self.soul.write_bytes(b'drifted')
        self.refused(scope['recheck'])
        self.config._ensure_default_soul_md=lambda home:None
        def attempt():
            with self.guard():self.home.mkdir(exist_ok=True)
        self.refused(attempt)

    def test_additional_source_tamper_refused_original8_and_PM_AST_unchanged(self):
        path=self.sdk/'hermes_cli/config_backups.py';path.write_bytes(path.read_bytes()+b'\n')
        self.refused(lambda:self.guard().__enter__(),'HOME_NOOP_SOURCE_DRIFT')
        self.assertEqual(g.literal(NEW['operating_report.py'],'_REPORT_NATIVE_BINDING'),g.literal(OLD['operating_report.py'],'_REPORT_NATIVE_BINDING'))
        self.assertEqual(g.function(NEW['operating_report.py'],'_report_pm_state_scope'),g.function(OLD['operating_report.py'],'_report_pm_state_scope'))
        binding_text=json.dumps(BINDING)
        for historic in ('8557','77f2e638','739c3fbc','20260925-070939','655427'):
            self.assertNotIn(historic,binding_text)


if __name__=='__main__':unittest.main(verbosity=2)
