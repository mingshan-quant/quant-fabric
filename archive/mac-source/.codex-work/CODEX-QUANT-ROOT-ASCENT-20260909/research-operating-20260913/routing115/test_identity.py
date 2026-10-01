"""Offline staged-helper tests; no Windows mutation, model, or Hub writes."""
import ast
import copy
import hashlib
import importlib.util
import io
import json
import ntpath
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

B = Path(__file__).resolve().parent
OLD = B.parents[1] / 'continuation-20260913'
spec = importlib.util.spec_from_file_location('staged_helper', B / 'deepseek_harness_canary.py')
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)
RUNTIME = B / 'test-runtime'
RUNTIME.mkdir(exist_ok=True)
DEPENDENCIES = OLD / 'worker/test-runtime/node_modules'
link = RUNTIME / 'node_modules'
if not link.exists():
    link.symlink_to(OLD / 'worker/test-runtime/node_modules', target_is_directory=True)
PROBE_RESULTS = []


def shim(target=r'node_modules\@deepseek-ai\dsh\lib\bin.js', pathext=True):
    return ('@ECHO off\r\nGOTO start\r\n:find_dp0\r\nSET dp0=%~dp0\r\nEXIT /b\r\n'
            ':start\r\nSETLOCAL\r\nCALL :find_dp0\r\n\r\n'
            'IF EXIST "%dp0%\\node.exe" (\r\n  SET "_prog=%dp0%\\node.exe"\r\n'
            ') ELSE (\r\n  SET "_prog=node"\r\n)\r\n\r\n'
            'endLocal & goto #_undefined_# 2>NUL || title %COMSPEC% & '
            + ('set PATHEXT=%PATHEXT:;.JS;=;% & ' if pathext else '')
            + '"%_prog%"  "%dp0%\\' + target + '" %*\r\n').encode()


class WinFS:
    """Windows lexical paths with bounded, explicit synthetic file identities."""
    def __init__(self, prefix=r'C:\Program Files\nodejs', target=None, adjacent=True):
        self.prefix = prefix
        self.launcher = ntpath.join(prefix, 'dsh.CMD')
        self.target = target or r'node_modules\@deepseek-ai\dsh\lib\bin.js'
        self.entry = ntpath.normpath(ntpath.join(prefix, self.target))
        self.anchor = ntpath.join(ntpath.dirname(ntpath.dirname(self.entry)), 'package.json')
        self.node = ntpath.join(prefix, 'node.exe') if adjacent else r'C:\Runtime\Node\node.exe'
        self.paths = {}
        self.put(self.launcher, shim(self.target))
        self.put(self.anchor, json.dumps({'name': '@deepseek-ai/dsh', 'version': '0.1.5-rc.1',
                                        'bin': {'dsh': 'lib/bin.js'}}).encode())
        self.put(self.entry, b'#!/usr/bin/env node\n// inert fixture; never executed\n')
        self.put(self.node, b'MZ fixture; never executed')
        self.commands = {'dsh': self.launcher, 'node': self.node}
        self.reads = []
        self.lookups = []

    def put(self, p, raw):
        self.paths[ntpath.normcase(p)] = raw

    def remove(self, p):
        del self.paths[ntpath.normcase(p)]

    def exists(self, p):
        return ntpath.normcase(p) in self.paths

    def which(self, name):
        self.lookups.append(name)
        return self.commands.get(name)

    def read(self, p, limit, keep=False):
        self.reads.append((p, limit, keep))
        try:
            raw = self.paths[ntpath.normcase(p)]
        except KeyError:
            raise FileNotFoundError(p) from None
        if isinstance(raw, Exception):
            raise raw
        if not 0 < len(raw) <= limit:
            raise h.RoutingIdentityError('INSTALLATION_FILE_SIZE_OR_TYPE_INVALID')
        result = {'path': p, 'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw),
                  'signature': (1, 2, len(raw), 3, 4), 'limit': limit}
        if keep:
            result['raw'] = raw
        return result

    def inspect(self, env=None, observed=None):
        return h._routing_installation(env or {}, self.which, self.read, self.exists, observed)


class LayoutTests(unittest.TestCase):
    def test_adjacent_machine_installation(self):
        fs = WinFS()
        r = fs.inspect()
        self.assertEqual(r['node_basis'], 'SHIM_ADJACENT_NODE')
        self.assertEqual(fs.lookups, ['dsh'])
        self.assertEqual(len(fs.reads), 4)
        self.assertEqual(r['anchor'].lower(), fs.anchor.lower())

    def test_roaming_npm_prefix_node_not_adjacent(self):
        fs = WinFS(r'C:\Windows\System32\config\systemprofile\AppData\Roaming\npm', adjacent=False)
        r = fs.inspect()
        self.assertEqual(r['node'], fs.node)
        self.assertEqual(r['node_basis'], 'SHIM_FALLBACK_PROCESS_COMMAND_SEARCH')
        self.assertEqual(fs.lookups, ['dsh', 'node'])

    def test_custom_d_drive_prefix_spaces(self):
        fs = WinFS(r'D:\Quant Tools\npm-global', adjacent=False)
        r = fs.inspect({'NPM_CONFIG_PREFIX': 'SECRET_SENTINEL_WRONG_PREFIX'})
        self.assertEqual(r['anchor'].lower(), fs.anchor.lower())
        self.assertNotIn('SECRET_SENTINEL', json.dumps(r))

    def test_explicit_bin_relative_package_target(self):
        for target in (r'..\node_modules\@deepseek-ai\dsh\lib\bin.js',
                       r'..\..\lib\node_modules\@deepseek-ai\dsh\lib\bin.js'):
            with self.subTest(target=target):
                fs = WinFS(r'D:\Tools\dsh\bin', target, adjacent=False)
                self.assertEqual(fs.inspect()['anchor'].lower(), fs.anchor.lower())

    def test_no_path_standard_fallback_reported_not_fabricated_path(self):
        fs = WinFS(); fs.commands['dsh'] = None
        r = fs.inspect({'ProgramFiles': r'C:\Program Files'})
        self.assertEqual(r['launcher_basis'], 'STANDARD_SYSTEM_LOCATION_NOT_PATH')

    def test_path_shadow_cannot_silently_fallback(self):
        fs = WinFS(); fs.commands['dsh'] = r'C:\Unreviewed\dsh.ps1'
        with self.assertRaisesRegex(h.RoutingIdentityError, 'SELECTED_LAUNCHER_TYPE'):
            fs.inspect({'ProgramFiles': r'C:\Program Files'})
        self.assertEqual(fs.reads, [])

    def test_node_batch_shadow_not_skipped_for_good_node(self):
        fs = WinFS(adjacent=False); fs.commands['node'] = r'C:\Worker\node.cmd'
        with self.assertRaisesRegex(h.RoutingIdentityError, 'NODE_FALLBACK_SHADOW'):
            fs.inspect()

    def test_node_unavailable_separate_from_package(self):
        fs = WinFS(adjacent=False); fs.commands['node'] = None
        with self.assertRaisesRegex(h.RoutingIdentityError, 'NODE_NOT_FOUND'):
            fs.inspect()

    def test_package_missing_preserves_launcher_observation(self):
        fs = WinFS(); fs.remove(fs.anchor); seen = {}
        with self.assertRaisesRegex(h.RoutingIdentityError, 'SHIM_DECLARED_PACKAGE_MISSING'):
            fs.inspect(observed=seen)
        self.assertIn('launcher', seen)
        self.assertIn('node_selected_path_sha256', seen)
        self.assertNotIn('package', seen)

    def test_entry_missing_not_package_missing(self):
        fs = WinFS(); fs.remove(fs.entry)
        with self.assertRaisesRegex(h.RoutingIdentityError, 'SHIM_DECLARED_ENTRY_MISSING'):
            fs.inspect()

    def test_access_denied_not_absence(self):
        fs = WinFS(); fs.put(fs.anchor, PermissionError('SECRET_SENTINEL'))
        with self.assertRaises(PermissionError):
            fs.inspect()

    def test_bad_package_name_version_bin_or_duplicate_keys(self):
        for raw in (b'{"name":"@deepseek-ai/dsh","name":"fake"}',
                    b'{"name":"@deepseek-ai/dsh","version":"0.1.5-rc.2","bin":{"dsh":"lib/bin.js"}}',
                    b'{"name":"@deepseek-ai/dsh","version":"0.1.5-rc.1","bin":{"dsh":"../entry.js"}}'):
            with self.subTest(raw=raw):
                fs = WinFS(); fs.put(fs.anchor, raw)
                with self.assertRaises(h.RoutingIdentityError): fs.inspect()

    def test_unreviewed_shebang_no_runtime(self):
        fs = WinFS(); fs.put(fs.entry, b'#!/usr/bin/env node --require malware\n')
        with self.assertRaisesRegex(h.RoutingIdentityError, 'SHEBANG_UNREVIEWED'): fs.inspect()

    def test_empty_entry_rejected(self):
        fs = WinFS(); fs.put(fs.entry, b'')
        with self.assertRaises(h.RoutingIdentityError): fs.inspect()

    def test_bounded_process_search(self):
        fs = WinFS()
        with self.assertRaisesRegex(h.RoutingIdentityError, 'PROCESS_SEARCH_LIMIT'):
            fs.inspect({'PATH': ';'.join(['C:\\x'] * 65)})
        self.assertEqual(fs.lookups, [])

    def test_restart_replay_identity_and_readonly(self):
        fs = WinFS(); before = dict(fs.paths)
        self.assertEqual(fs.inspect(), fs.inspect())
        self.assertEqual(before, fs.paths)


class ShimAndPathTests(unittest.TestCase):
    def test_official_grammar_variants(self):
        for raw in (shim(), shim(pathext=False), b'\xef\xbb\xbf' + shim(), shim().replace(b'\r\n', b'\n')):
            self.assertEqual(h._routing_shim_target(raw), r'node_modules\@deepseek-ai\dsh\lib\bin.js')

    def test_target_spelling_not_silently_lowercased(self):
        target = r'Node_Modules\@DeepSeek-AI\DSH\lib\bin.js'
        self.assertEqual(h._routing_shim_target(shim(target)), target)

    def test_shim_mutations_and_secret_safe_errors(self):
        mutations = [shim() + b'curl SECRET_SENTINEL\n',
                     shim().replace(b'SETLOCAL', b'SETLOCAL & curl SECRET_SENTINEL'),
                     shim().replace(b'_prog=node"', b'_prog=SECRET_SENTINEL"'),
                     shim().replace(b'"%_prog%"  ', b'"%_prog%" --require SECRET_SENTINEL '),
                     shim().replace(b'%*\r\n', b'%* & SECRET_SENTINEL\r\n'),
                     shim().replace(b'SETLOCAL', b'SET DSH_HOME=SECRET_SENTINEL\r\nSETLOCAL'),
                     b'"%dp0%\\node.exe" "%dp0%\\node_modules\\@deepseek-ai\\dsh\\lib\\bin.js" %*']
        for raw in mutations:
            with self.subTest(raw=raw):
                with self.assertRaises(h.RoutingIdentityError) as exc: h._routing_shim_target(raw)
                self.assertNotIn('SECRET_SENTINEL', str(exc.exception))

    def test_target_traversal_and_injection(self):
        for target in (r'..\..\..\node_modules\@deepseek-ai\dsh\lib\bin.js',
                       r'node_modules\..\@deepseek-ai\dsh\lib\bin.js',
                       r'C:\node_modules\@deepseek-ai\dsh\lib\bin.js',
                       r'node_modules\%EVIL%\@deepseek-ai\dsh\lib\bin.js',
                       r'node_modules\@other\dsh\lib\bin.js',
                       r'node_modules\@deepseek-ai\dsh\lib\bin.js:stream'):
            with self.subTest(target=target):
                with self.assertRaises(h.RoutingIdentityError): h._routing_shim_target(shim(target))

    def test_path_variants_accept_and_refuse(self):
        for path in (r'C:\Program Files\nodejs\dsh.CMD', r'D:\node\node.exe'):
            self.assertEqual(h._routing_local_path(path), path)
        for path in (r'\\server\share\node.exe', r'\\?\C:\node.exe', r'C:node.exe',
                     r'C:\a\..\node.exe', r'C:\node.exe:stream', r'C:\bad.\node.exe',
                     r'C:\%secret%\node.exe', 'C:\\a\\' + 'x' * 1025):
            with self.subTest(path=path):
                with self.assertRaises(h.RoutingIdentityError): h._routing_local_path(path)

    def test_oversize_non_utf8_shim(self):
        for raw in (b'x' * 8193, b'\xff'):
            with self.assertRaises(h.RoutingIdentityError): h._routing_shim_target(raw)


class FileGuardTests(unittest.TestCase):
    def test_permission_probe_is_not_false_missing(self):
        with patch.object(h, '_routing_local_path', side_effect=lambda p: p), \
             patch.object(h.Path, 'stat', side_effect=PermissionError('SECRET_SENTINEL')):
            with self.assertRaises(PermissionError): h._routing_exists('fixture')

    def test_real_stream_identity_link_and_size(self):
        with tempfile.TemporaryDirectory(dir=RUNTIME) as td:
            root = Path(td); p = root / 'node.exe'; p.write_bytes(b'MZ' + b'x' * 131072)
            # Only path syntax is substituted on POSIX; production reader executes unchanged.
            with patch.object(h, '_routing_local_path', side_effect=lambda p: p):
                r = h._routing_file(str(p), 200000)
                self.assertEqual(r['sha256'], hashlib.sha256(p.read_bytes()).hexdigest())
                self.assertNotIn('raw', r)
                with self.assertRaises(h.RoutingIdentityError): h._routing_file(str(p), 128)
                link = root / 'link'; link.symlink_to(p)
                with self.assertRaisesRegex(h.RoutingIdentityError, 'REPARSE'): h._routing_file(str(link), 200000)
                parent = root / 'dirlink'; parent.symlink_to(root, target_is_directory=True)
                with self.assertRaisesRegex(h.RoutingIdentityError, 'REPARSE'):
                    h._routing_file(str(parent / 'node.exe'), 200000)


class CommandSearchTests(unittest.TestCase):
    def search(self, existing, env=None, need_current=True, strip_js=True):
        observed = []
        def exists(p):
            observed.append(p)
            return ntpath.normcase(p) in [ntpath.normcase(x) for x in existing]
        r = h._routing_cmd_node(env or {'PATH': 'C:\\Runtime;D:\\Tools'},
                               r'C:\Worker', need_current, exists, strip_js)
        return r, observed

    def test_cmd_current_directory_precedence_and_optout(self):
        paths = [r'C:\Worker\node.exe', r'C:\Runtime\node.exe']
        self.assertEqual(self.search(paths)[0].lower(), paths[0].lower())
        self.assertEqual(self.search(paths, need_current=False)[0].lower(), paths[1].lower())

    def test_pathext_order_shadow_must_be_visible(self):
        paths = [r'C:\Runtime\node.cmd', r'C:\Runtime\node.exe']
        env = {'PATH': 'C:\\Runtime', 'PATHEXT': '.CMD;.EXE'}
        self.assertEqual(self.search(paths, env)[0].lower(), paths[0].lower())

    def test_js_substitution_matches_selected_shim_variant(self):
        paths = [r'C:\Worker\node.js', r'C:\Runtime\node.exe']
        env = {'PATH': 'C:\\Runtime', 'PATHEXT': '.COM;.JS;.EXE;.CMD'}
        self.assertEqual(self.search(paths, env, strip_js=True)[0].lower(), paths[1].lower())
        self.assertEqual(self.search(paths, env, strip_js=False)[0].lower(), paths[0].lower())

    def test_quoted_path_spaces_and_no_prefix_query(self):
        env = {'PATH': '"D:\\Node Tools"', 'PATHEXT': '.EXE'}
        self.assertEqual(self.search([r'D:\Node Tools\node.exe'], env)[0].lower(), r'd:\node tools\node.exe')

    def test_relative_unc_bad_extension_search_fails_not_guesses(self):
        for env in ({'PATH': 'relative'}, {'PATH': r'\\server\node'},
                    {'PATH': 'C:\\Node', 'PATHEXT': '.EXE;&evil'}):
            with self.assertRaises(h.RoutingIdentityError): self.search([], env)


class WrapperTests(unittest.TestCase):
    def invoke(self, fs=None, identity=True, env=None, change=None, output=None, code=0):
        fs = fs or WinFS(adjacent=False)
        env = env or {}
        output = output if output is not None else {'schema_version': 'qf_dsh_effective_routing_v1',
                  'status_ok': True, 'no_model_call': True, 'read_only': True}
        def run(args, **kwargs):
            self.assertEqual(args, [fs.node, '-e', h.ROUTING_PROGRAM])
            self.assertEqual(kwargs['timeout'], 30)
            self.assertNotIn('shell', kwargs)
            if change: change(fs)
            return SimpleNamespace(returncode=code, stdout=json.dumps(output), stderr='SECRET_SENTINEL')
        runner = Mock(side_effect=run)
        # Keep pathlib on POSIX, but present the exact Windows wrapper branch.
        with patch.object(h, 'os', SimpleNamespace(name='nt', environ=env)), \
             patch.object(h, '_is_system_process', return_value=identity), \
             patch.object(h.shutil, 'which', side_effect=fs.which), \
             patch.object(h, '_routing_file', side_effect=fs.read), \
             patch.object(h.Path, 'exists', side_effect=lambda: False), \
             patch.object(h.subprocess, 'run', runner):
            # exists() uses pathlib paths; provide the boundary explicitly, not a real Windows read.
            original = h._routing_installation
            with patch.object(h, '_routing_installation', side_effect=lambda e, w, r, ex, observed=None, node_lookup=None:
                              original(e, w, r, fs.exists, observed, lambda _: fs.which('node'))):
                result = h.effective_routing_attestation()
        self.assertNotIn('SECRET_SENTINEL', json.dumps(result))
        return result, runner

    def test_success_fixed_no_model_program_and_observed_only_auth(self):
        r, runner = self.invoke()
        self.assertTrue(r['status_ok'], r)
        self.assertEqual(r['process_identity']['token_sid'], 'S-1-5-18')
        self.assertEqual(len(r['installation_identity']['files']), 4)
        runner.assert_called_once()
        self.assertNotIn('auth_verified', r)

    def test_missing_token_no_installation_reads_or_commands(self):
        fs = WinFS(); r, runner = self.invoke(fs, identity=False, env={'USERNAME': 'SYSTEM'})
        self.assertEqual(r['failure_reason'], 'SYSTEM_PROCESS_IDENTITY_REQUIRED')
        self.assertEqual(fs.reads, []); runner.assert_not_called()

    def test_node_injection_refused(self):
        for env in ({'NODE_OPTIONS': '--require SECRET_SENTINEL'}, {'NODE_PATH': 'SECRET_SENTINEL'}):
            r, runner = self.invoke(env=env)
            self.assertEqual(r['failure_reason'], 'NODE_INJECTION_ENVIRONMENT_REQUIRES_REVIEW')
            runner.assert_not_called()

    def test_package_read_denied_redacted(self):
        fs = WinFS(); fs.put(fs.anchor, PermissionError('SECRET_SENTINEL'))
        r, runner = self.invoke(fs)
        self.assertEqual(r['failure_reason'], 'INSTALLATION_READ_ACCESS_DENIED_NOT_ABSENCE')
        self.assertIn('launcher', r['installation_observations']); runner.assert_not_called()

    def test_mutation_after_probe_rejected(self):
        r, _ = self.invoke(change=lambda fs: fs.put(fs.node, b'MZ changed executable'))
        self.assertEqual(r['failure_reason'], 'INSTALLATION_CHANGED_DURING_PROBE')

    def test_resolution_change_rejected(self):
        r, _ = self.invoke(change=lambda fs: fs.put(ntpath.join(fs.prefix, 'node.exe'), b'MZ new adjacent node'))
        self.assertEqual(r['failure_reason'], 'LAUNCHER_RESOLUTION_CHANGED_DURING_PROBE')

    def test_exit_failure_cannot_be_success(self):
        r, _ = self.invoke(code=2)
        self.assertEqual(r['failure_reason'], 'PROBE_EXIT_CONTRACT_FAILED')

    def test_config_failure_retains_install_identity(self):
        r, _ = self.invoke(output={'schema_version': 'qf_dsh_effective_routing_v1', 'status_ok': False,
                                  'failure_stage': 'PROFILE_IDENTITY', 'runtime_error_code': 'ENOENT'}, code=2)
        self.assertFalse(r['status_ok'])
        self.assertIn('installation_identity', r)

    def test_v114_preimage_rejects_literal_template_before_execution(self):
        fs = WinFS(adjacent=False)
        fs.put(fs.launcher, ('@echo off\r\n"' + fs.node + '" "' + fs.entry + '" %*\r\n').encode())
        before = ast.parse((B / 'preimage/deepseek_harness_canary.py').read_text())
        fns = [x for x in before.body if isinstance(x, ast.FunctionDef) and
               x.name in ('_routing_installation', '_routing_shim_target')]
        ns = dict(vars(h))
        exec(compile(ast.Module(body=fns, type_ignores=[]), 'exact-v114-preimage', 'exec'), ns)
        with patch.object(h.subprocess, 'run', side_effect=AssertionError('no command')) as runner:
            with self.assertRaisesRegex(h.RoutingIdentityError, 'NPM_SHIM_GRAMMAR_UNREVIEWED'):
                ns['_routing_installation']({}, fs.which, fs.read, fs.exists)
            runner.assert_not_called()
        self.assertEqual([p for p, _, _ in fs.reads], [fs.launcher])
        new = fs.inspect()
        self.assertEqual(new['node'].lower(), fs.node.lower())
        self.assertEqual(new['launcher_grammar'], 'LITERAL_NODE_DSH_CMD_V1')

    def test_other_helper_functions_and_research_unchanged(self):
        before = ast.parse((B / 'preimage/deepseek_harness_canary.py').read_text())
        after = ast.parse((B / 'deepseek_harness_canary.py').read_text())
        funcs = {x.name: ast.dump(x) for x in after.body if isinstance(x, ast.FunctionDef)}
        for fn in before.body:
            if isinstance(fn, ast.FunctionDef) and fn.name != '_routing_installation':
                self.assertEqual(ast.dump(fn), funcs[fn.name], fn.name)
        assignments = lambda tree: [ast.dump(n) for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign))]
        self.assertEqual(assignments(before), assignments(after), 'all fixed programs and policy constants unchanged')


# Reuse the unchanged official-composition regression tests with only the staged
# helper and our own temporary filesystem. No imports write to the old delivery.
source = ast.parse((OLD / 'worker-repair/test_routing.py').read_text())
cls = next(n for n in source.body if isinstance(n, ast.ClassDef) and n.name == 'OfficialCompositionTests')
exec(compile(ast.Module(body=[cls], type_ignores=[]), 'preserved-official-composition-tests', 'exec'), globals())


class InstallationBindingTests(unittest.TestCase):
    setUp = OfficialCompositionTests.setUp
    tearDown = OfficialCompositionTests.tearDown
    run_probe = OfficialCompositionTests.run_probe

    def test_installation_binds_to_actual_node_and_composes_readonly(self):
        launcher = self.root / 'dsh.cmd'; launcher.write_bytes(shim())
        entry = self.anchor.parent / 'lib/bin.js'
        paths = {'launcher': launcher, 'package': self.anchor, 'entry': entry,
                 'node': Path(shutil.which('node')).resolve()}
        self.input['installation'] = {'files': [
            {'role': role, 'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
            for role, path in paths.items()]}
        self.input['launcher'] = str(launcher)
        before = {str(p): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        r = self.run_probe()
        self.assertTrue(r['status_ok'], r)
        self.assertTrue(r['node_execution']['version'].startswith('v'))
        self.assertEqual(r['configured_default_selection']['model'], 'deepseek-flash')
        self.assertEqual(r['requested_model'], 'NO_NEW_MODEL_REQUEST')
        self.assertEqual(before, {str(p): p.read_bytes() for p in self.root.rglob('*') if p.is_file()})
    def test_wrong_before_composition_hash_rejected(self):
        self.input['installation'] = {'files': [{'role': role, 'path': str(self.anchor), 'sha256': 'f' * 64}
                                              for role in ('launcher', 'package', 'entry', 'node')]}
        self.assertEqual(self.run_probe()['failure_reason'], 'INSTALLATION_CHANGED_BEFORE_COMPOSITION')

    def test_node_execution_identity_bound(self):
        fake = self.root / 'wrong-node'; fake.write_bytes(b'not executed')
        self.input['installation'] = {'files': [
            {'role': role, 'path': str(self.anchor if role != 'node' else fake),
             'sha256': hashlib.sha256(self.anchor.read_bytes()).hexdigest()}
            for role in ('launcher', 'package', 'entry', 'node')]}
        self.assertEqual(self.run_probe()['failure_reason'], 'NODE_EXECUTION_IDENTITY_MISMATCH')

    def test_no_auth_is_not_auth_success(self):
        r = self.run_probe()
        self.assertTrue(r['status_ok'], r)
        self.assertEqual(r['endpoint_and_credentials'], 'NOT_ATTESTED_NOT_MODIFIED')
        self.assertEqual(r['requested_model'], 'NO_NEW_MODEL_REQUEST')
        self.assertFalse((self.home / '.credentials.yaml').exists())


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    from test_literal import load_suite
    suite.addTests(load_suite(sys.modules[__name__]))
    output = io.StringIO()
    with patch.object(socket.socket, 'connect', side_effect=AssertionError('network forbidden')):
        result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    report = {'scope': 'OFFLINE_BUILDER_FIXTURES_NOT_WINDOWS_ACCEPTANCE',
              'tests_run': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
              'helper_sha256': hashlib.sha256((B / 'deepseek_harness_canary.py').read_bytes()).hexdigest(),
              'stdout': output.getvalue(), 'node_probes': PROBE_RESULTS,
              'actual_model_calls': 0, 'production_changes': 0, 'windows_dispatches': 0}
    with (B / ('test-results-' + str(__import__('time').time_ns()) + '.json')).open('x') as f:
        f.write(json.dumps(report, indent=2) + '\n')
    print(output.getvalue())
    raise SystemExit(not result.wasSuccessful())
