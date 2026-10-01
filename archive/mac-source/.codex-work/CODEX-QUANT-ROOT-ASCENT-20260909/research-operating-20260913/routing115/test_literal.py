"""Literal CMD fixture attacks only; no claim about the unknown live 166 bytes."""
import hashlib
import json
import ntpath
import random
import unittest
from unittest.mock import Mock, patch


def load_suite(base):
    h, WinFS = base.h, base.WinFS

    def literal(node, entry, local=False, footer=False, newline='\r\n'):
        return (newline.join(['@echo off'] + (['setlocal'] if local else []) +
                [f'"{node}" "{entry}" %*'] + (['exit /b'] if footer else [])) + newline).encode()

    def fixture(prefix=r'D:\Quant Tools\npm-global', **kwargs):
        fs = WinFS(prefix, adjacent=False)
        fs.put(fs.launcher, literal(fs.node, fs.entry, **kwargs))
        return fs

    def invoke(test, fs, **kwargs):
        return base.WrapperTests.invoke(test, fs=fs, **kwargs)

    class LiteralTests(unittest.TestCase):
        def test_whole_templates_windows_layout_variants(self):
            for prefix in (r'C:\Program Files\nodejs', r'C:\Program Files (x86)\nodejs',
                           r'C:\Windows\System32\config\systemprofile\AppData\Roaming\npm',
                           r'D:\Research Tools\npm-global', r'D:\scoop\apps\dsh\current'):
                for local in (False, True):
                    for footer in (False, True):
                        for newline in ('\n', '\r\n'):
                            with self.subTest(prefix=prefix, local=local, footer=footer, newline=newline):
                                fs = fixture(prefix, local=local, footer=footer, newline=newline)
                                before = dict(fs.paths)
                                out = fs.inspect({'DSH_HOME': r'D:\Profiles\existing', 'NPM_CONFIG_PREFIX': 'ignored'})
                                self.assertEqual(out['launcher_grammar'], 'LITERAL_NODE_DSH_CMD_V1')
                                self.assertEqual(out['node_basis'], 'LITERAL_ABSOLUTE_NODE_NO_FALLBACK')
                                self.assertEqual(out['node'], fs.node)
                                self.assertEqual(out['anchor'], fs.anchor)
                                self.assertEqual(fs.lookups, ['dsh'])
                                self.assertEqual(len(fs.reads), 4)
                                self.assertEqual(before, fs.paths)

        def test_quoted_node_program_files_x86_and_case(self):
            node = r'C:\Program Files (x86)\Node JS\NoDe.ExE'
            entry = r'D:\Package Store\@DeepSeek-AI\DSH\lib\bin.js'
            raw = literal(node, entry).replace(b'@echo off', b'@ECHO off')
            spec = h._routing_launcher_spec(raw)
            self.assertEqual(spec['node_absolute'], node)
            self.assertEqual(spec['entry_absolute'], entry)

        def test_whitespace_is_only_spacing_not_extra_statements(self):
            fs = fixture()
            raw = fs.paths[ntpath.normcase(fs.launcher)]
            raw = b' \t\r\n' + raw.replace(b'@echo off', b' \t@echo off \t')
            raw = raw.replace(b'" "', b'"\t"').replace(b'" %*', b'"  %*') + b'\t\r\n'
            fs.put(fs.launcher, raw)
            self.assertEqual(fs.inspect()['node'], fs.node)

        def test_literal_pins_override_adjacent_path_cwd_and_prefix(self):
            fs = fixture()
            fs.put(ntpath.join(fs.prefix, 'node.exe'), b'MZ decoy')
            fs.put(r'C:\Worker\node.cmd', b'@echo fake')
            fs.commands['node'] = r'C:\Worker\node.cmd'
            lookup = Mock(side_effect=AssertionError('absolute node must not search'))
            out = h._routing_installation({'NPM_CONFIG_PREFIX': r'C:\Other', 'PATH': r'C:\Wrong'},
                                         fs.which, fs.read, fs.exists, node_lookup=lookup)
            self.assertEqual(out['node'], fs.node)
            self.assertEqual(out['anchor'], fs.anchor)
            lookup.assert_not_called()
            self.assertEqual(fs.lookups, ['dsh'])

        def test_missing_literal_node_cannot_use_healthy_adjacent_or_path(self):
            fs = fixture(); fs.remove(fs.node)
            fs.put(ntpath.join(fs.prefix, 'node.exe'), b'MZ decoy')
            with self.assertRaisesRegex(h.RoutingIdentityError, 'SELECTED_NODE_MISSING'):
                fs.inspect()
            self.assertEqual(fs.lookups, ['dsh'])

        def test_missing_literal_package_cannot_use_other_installation(self):
            fs = fixture(); fs.remove(fs.anchor)
            with self.assertRaisesRegex(h.RoutingIdentityError, 'SHIM_DECLARED_PACKAGE_MISSING'):
                fs.inspect({'ProgramFiles': r'C:\Program Files'})
            self.assertEqual(fs.lookups, ['dsh'])

        def test_whole_file_attack_families_no_execute_or_package_read(self):
            fs = fixture(local=True, footer=True)
            raw = fs.paths[ntpath.normcase(fs.launcher)]
            command = f'"{fs.node}" "{fs.entry}" %*'.encode()
            attacks = [
                raw.replace(command, b'call ' + command), raw.replace(command, b'start "" ' + command),
                raw.replace(command, b'cmd /c ' + command), raw.replace(command, b'@' + command),
                raw.replace(command, command + b' & echo SECRET_SENTINEL'),
                raw.replace(command, command + b' && echo SECRET_SENTINEL'),
                raw.replace(command, command + b' | echo SECRET_SENTINEL'),
                raw.replace(command, command + b' 2>SECRET_SENTINEL'),
                raw.replace(command, command + b'\r\n' + command),
                raw.replace(command, command.replace(b'" "', b'" --require "')),
                raw.replace(command, command.replace(b' %*', b' --profile SECRET_SENTINEL %*')),
                raw.replace(command, command.replace(b'%*', b'"%*"')),
                raw.replace(command, command.replace(b'%*', b'%1 %2')),
                raw.replace(command, command.replace(b'%*', b'%* --model SECRET_SENTINEL')),
                raw.replace(command, command + b' ^\r\n echo SECRET_SENTINEL'),
                raw.replace(b'setlocal', b'set DSH_HOME=SECRET_SENTINEL\r\nsetlocal'),
                raw.replace(b'setlocal', b'setlocal EnableDelayedExpansion'),
                raw.replace(b'setlocal', b'setlocal DisableDelayedExpansion'),
                raw.replace(b'exit /b', b'exit /b 0'),
                raw.replace(b'exit /b', b'exit /b %errorlevel%'),
                raw.replace(b'exit /b', b'endlocal & exit /b %errorlevel%'),
                raw.replace(b'exit /b', b'exit /b\r\nexit /b'),
                raw.replace(b'@echo off', b'@echo off & set X=SECRET_SENTINEL'),
                raw + b'REM SECRET_SENTINEL\r\n', raw + b':SECRET_SENTINEL\r\n',
                b'goto skip\r\n' + raw, raw.replace(b'@echo off\r\n', b''),
                raw.replace(b'setlocal', b'cd /d "C:\\SECRET_SENTINEL"'),
                raw.replace(b'setlocal', b'if exist X (') + b')\r\n',
            ]
            for attack in attacks:
                with self.subTest(sha256=hashlib.sha256(attack).hexdigest()):
                    fs = fixture(); fs.put(fs.launcher, attack)
                    out, runner = invoke(self, fs)
                    self.assertFalse(out['status_ok'])
                    self.assertEqual(out['failure_stage'], 'INSTALLATION_IDENTITY')
                    self.assertEqual([p for p, _, _ in fs.reads], [fs.launcher])
                    self.assertNotIn('SECRET_SENTINEL', json.dumps(out))
                    runner.assert_not_called()

        def test_path_attacks(self):
            fs = fixture()
            bad_nodes = [r'node.exe', r'C:node.exe', r'\\host\share\node.exe', r'\\?\C:\node.exe',
                         r'C:\x\..\node.exe', r'C:\x\.\node.exe', r'C:\bad.\node.exe',
                         r'C:\bad \node.exe', r'C:\node.exe:stream', r'C:\x\node.cmd',
                         r'C:\%SECRET_SENTINEL%\node.exe', r'C:\!SECRET_SENTINEL!\node.exe',
                         r'C:\x^\node.exe', r'C:\x&y\node.exe', r'C:\x|y\node.exe',
                         r'C:\x<y\node.exe', r'C:\x>y\node.exe', r'C:\x*\node.exe',
                         r'C:\x?\node.exe', 'C:\\x\t\\node.exe', 'C:\\' + 'x' * 1024 + '\\node.exe']
            bad_entries = [r'D:\x\@other\dsh\lib\bin.js', r'D:\x\@deepseek-ai\dsh\lib\bin.js:stream',
                           r'D:\x\@deepseek-ai\dsh\lib\other.js', r'D:\x\@deepseek-ai\dsh\..\lib\bin.js',
                           r'%dp0%\node_modules\@deepseek-ai\dsh\lib\bin.js',
                           'D:\\' + '\\'.join(['x'] * 40) + r'\@deepseek-ai\dsh\lib\bin.js']
            for node, entry in [(n, fs.entry) for n in bad_nodes] + [(fs.node, e) for e in bad_entries]:
                with self.subTest(node=node, entry=entry):
                    with self.assertRaises(h.RoutingIdentityError) as exc:
                        h._routing_launcher_spec(literal(node, entry))
                    self.assertNotIn('SECRET_SENTINEL', str(exc.exception))

        def test_encoding_controls_and_line_endings_fail_closed(self):
            fs = fixture(); raw = fs.paths[ntpath.normcase(fs.launcher)]
            mutations = [b'\xef\xbb\xbf' + raw, b'\xff' + raw, raw.replace(b'\r\n', b'\r'),
                         raw.replace(b'Node', 'Nod\u00e9'.encode()), raw.decode().encode('utf-16')]
            mutations += [raw.replace(b'\r\n', bytes([c]), 1) for c in range(32) if c not in (10, 13)]
            mutations += [b'', b'x' * 8193]
            for raw in mutations:
                with self.subTest(sha256=hashlib.sha256(raw).hexdigest()):
                    with self.assertRaises(h.RoutingIdentityError): h._routing_launcher_spec(raw)

        def test_seeded_trailing_command_fuzz(self):
            fs = fixture(); raw = fs.paths[ntpath.normcase(fs.launcher)]
            rng = random.Random(115)
            for _ in range(150):
                payload = ''.join(rng.choice('ABCabc012^&|><%!') for _ in range(rng.randint(1, 48)))
                mutated = raw + ('echo ' + payload + '\r\n').encode()
                with self.assertRaises(h.RoutingIdentityError): h._routing_launcher_spec(mutated)

        def test_structural_diagnostics_have_only_fixed_vocabulary_and_counts(self):
            fs = fixture()
            raw = literal(fs.node, fs.entry) + b'set API_KEY=SECRET_SENTINEL\r\n' + b'echo SECRET_SENTINEL\r\n' * 200
            seen = h._routing_launcher_structure(raw)
            self.assertEqual(set(seen), {'schema_version', 'sha256', 'bytes', 'line_count', 'line_kinds', 'omitted_line_count'})
            self.assertEqual(seen['bytes'], len(raw))
            self.assertEqual(seen['sha256'], hashlib.sha256(raw).hexdigest())
            self.assertEqual(seen['line_count'], 203)
            self.assertEqual(len(seen['line_kinds']), 64)
            self.assertEqual(seen['omitted_line_count'], 139)
            self.assertEqual(seen['line_kinds'][:3], ['ECHO_OFF', 'QUOTED_PAIR_FORWARD_ARGS', 'ENV_ASSIGNMENT_OR_SET_COMMAND'])
            for forbidden in ('SECRET_SENTINEL', fs.node, fs.entry, 'API_KEY'):
                self.assertNotIn(forbidden, json.dumps(seen))
            self.assertEqual(seen, h._routing_launcher_structure(raw))

        def test_unreviewed_wrapper_reports_structure_without_claiming_absence(self):
            fs = fixture(); raw = b'@echo off\nset KEY=SECRET_SENTINEL\nunknown-command\n'
            fs.put(fs.launcher, raw)
            out, runner = invoke(self, fs)
            self.assertEqual(out['failure_reason'], 'CMD_LAUNCHER_GRAMMAR_UNREVIEWED')
            self.assertEqual(out['installation_observations']['launcher_structure']['sha256'], hashlib.sha256(raw).hexdigest())
            self.assertNotIn(fs.launcher, json.dumps(out))
            self.assertNotIn('ABSENT', json.dumps(out))
            runner.assert_not_called()

        def test_binary_diagnostics_redacted(self):
            raw = b'\xffSECRET_SENTINEL\x00C:\\private\r\n'
            seen = h._routing_launcher_structure(raw)
            self.assertEqual(seen['line_kinds'], ['NON_ASCII_OR_CONTROL'])
            self.assertNotIn('SECRET_SENTINEL', json.dumps(seen))

        def test_literal_success_runs_only_fixed_composition(self):
            fs = fixture(local=True, footer=True)
            before = dict(fs.paths)
            env = {'DSH_HOME': r'D:\Profiles\existing', 'PATH': r'C:\Wrong', 'PATHEXT': '.CMD;.EXE'}
            out, runner = invoke(self, fs, env=env)
            self.assertTrue(out['status_ok'], out)
            runner.assert_called_once()
            args, kwargs = runner.call_args
            self.assertEqual(args[0], [fs.node, '-e', h.ROUTING_PROGRAM])
            self.assertEqual(kwargs['env'], env)
            self.assertEqual(kwargs['cwd'], str(base.Path.cwd()))
            self.assertEqual(json.loads(kwargs['input'])['cwd'], str(base.Path.cwd()))
            self.assertNotIn(fs.entry, args[0])
            self.assertNotIn(fs.launcher, args[0])
            self.assertEqual(before, fs.paths)
            self.assertNotIn(fs.node, json.dumps(out))

        def test_system_token_missing_never_reads_literal_or_executes(self):
            fs = fixture()
            out, runner = invoke(self, fs, identity=False, env={'USERNAME': 'SYSTEM'})
            self.assertEqual(out['failure_reason'], 'SYSTEM_PROCESS_IDENTITY_REQUIRED')
            self.assertEqual(fs.reads, [])
            runner.assert_not_called()

        def test_literal_node_injection_env_stays_blocked(self):
            for key in ('NODE_OPTIONS', 'NODE_PATH'):
                fs = fixture()
                out, runner = invoke(self, fs, env={key: 'SECRET_SENTINEL'})
                self.assertEqual(out['failure_reason'], 'NODE_INJECTION_ENVIRONMENT_REQUIRES_REVIEW')
                self.assertEqual(fs.reads, [])
                runner.assert_not_called()

        def test_literal_package_version_and_bin_policy_not_relaxed(self):
            fs = fixture()
            for key, value in [('version', '0.1.5-rc.2'), ('name', 'other'), ('bin', {'dsh': 'lib/other.js'})]:
                fs = fixture(); app = json.loads(fs.paths[ntpath.normcase(fs.anchor)])
                app[key] = value; fs.put(fs.anchor, json.dumps(app).encode())
                out, runner = invoke(self, fs)
                self.assertEqual(out['failure_reason'], 'INSTALLED_DSH_VERSION_OR_ENTRY_UNREVIEWED')
                runner.assert_not_called()

        def test_literal_all_installation_files_toctou_guarded(self):
            for role in ('launcher', 'anchor', 'entry', 'node'):
                fs = fixture()
                def change(files):
                    path = getattr(files, role)
                    files.put(path, files.paths[ntpath.normcase(path)] + b' mutation')
                out, _ = invoke(self, fs, change=change)
                self.assertEqual(out['failure_reason'], 'INSTALLATION_CHANGED_DURING_PROBE', role)

        def test_literal_path_selection_change_guarded_even_same_bytes(self):
            fs = fixture()
            def change(files):
                other = r'D:\Other\dsh.cmd'
                files.put(other, files.paths[ntpath.normcase(files.launcher)])
                files.commands['dsh'] = other
            out, _ = invoke(self, fs, change=change)
            self.assertEqual(out['failure_reason'], 'LAUNCHER_RESOLUTION_CHANGED_DURING_PROBE')

        def test_literal_restart_replay_no_mutation(self):
            fs = fixture(); before = dict(fs.paths)
            first, _ = invoke(self, fs)
            second, _ = invoke(self, fs)
            self.assertTrue(first['status_ok'])
            self.assertEqual(first, second)
            self.assertEqual(before, fs.paths)

        def test_literal_runtime_config_failure_keeps_original_scope(self):
            fs = fixture()
            out, _ = invoke(self, fs, code=2, output={'schema_version': 'qf_dsh_effective_routing_v1',
                               'status_ok': False, 'failure_stage': 'PROFILE_IDENTITY', 'runtime_error_code': 'ENOENT'})
            self.assertFalse(out['status_ok'])
            self.assertEqual(out['failure_stage'], 'PROFILE_IDENTITY')
            self.assertEqual(out['installation_identity']['launcher_grammar'], 'LITERAL_NODE_DSH_CMD_V1')

    return unittest.defaultTestLoader.loadTestsFromTestCase(LiteralTests)
