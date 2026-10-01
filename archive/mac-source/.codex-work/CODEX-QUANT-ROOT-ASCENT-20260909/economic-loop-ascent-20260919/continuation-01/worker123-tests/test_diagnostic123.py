"""Read-only123 diagnostic delta tests. No guessed production launcher bytes."""
import ast
import hashlib
import importlib.util
import json
import ntpath
from pathlib import Path
import random
import sys
import unittest
from unittest.mock import Mock, patch

sys.dont_write_bytecode=True
import test_transport as base
B=Path(__file__).resolve().parent
P=B.parent/'worker123-diagnostic/deepseek_harness_canary.py'
spec=importlib.util.spec_from_file_location('diagnostic123',P)
h=importlib.util.module_from_spec(spec);spec.loader.exec_module(h)

class Diagnostic123(unittest.TestCase):
    def test_ast_only_declared_diagnostic_delta(self):
        old=ast.parse(base.SOURCE.read_text());new=ast.parse(P.read_text())
        ignore={'_routing_launcher_structure','_routing_launcher_lexical_facts'}
        def retained(tree):return ast.dump(ast.Module(body=[n for n in tree.body if not isinstance(n,ast.FunctionDef) or n.name not in ignore],type_ignores=[]))
        self.assertEqual(retained(old),retained(new))

    def test_private_paths_and_values_redacted(self):
        raw=(b'@echo off\nset API_KEY=PRIVATE_CREDENTIAL_SENTINEL\n'
             b'"C:\\PrivatePerson\\node.exe" "D:\\SecretHome\\@deepseek-ai\\dsh\\lib\\bin.js" %*\n'
             b'"C:\\PrivatePerson\\something.txt" %PRIVATE_ENV_SENTINEL%\n'
             b'unknown-command https://private.example/PRIVATE_URL_SENTINEL\n')
        facts=h._routing_launcher_structure(raw);s=json.dumps(facts)
        for secret in ('PRIVATE_CREDENTIAL_SENTINEL','PrivatePerson','SecretHome','something.txt',
                       'PRIVATE_ENV_SENTINEL','private.example','PRIVATE_URL_SENTINEL','unknown-command','API_KEY'):
            self.assertNotIn(secret,s)
        self.assertFalse(facts['lexical_facts_authorize_execution'])
        self.assertEqual(facts['sha256'],hashlib.sha256(raw).hexdigest())

    def test_all_strings_belong_to_fixed_vocabulary(self):
        allowed={'@echo','echo','off','call','node','node.exe','exit','/b','/d','cd','pushd','popd',
                 'setlocal','endlocal','set','rem','enabledelayedexpansion','disabledelayedexpansion',
                 'enableextensions','disableextensions','%*','%errorlevel%','--profile','headless',
                 '--no-warnings','--enable-source-maps','ABSOLUTE_NODE_PATH','ABSOLUTE_DSH_ENTRY_PATH',
                 'ABSOLUTE_OTHER_PATH_REDACTED','LAUNCHER_RELATIVE_PATH_REDACTED','ENV_EXPANSION_REDACTED',
                 'ASSIGNMENT_REDACTED','OTHER_REDACTED','NON_ASCII_REDACTED'}
        rng=random.Random(123)
        samples=[bytes(rng.randrange(256) for _ in range(8192)),
                 b' '.join(('private-'+str(i)).encode() for i in range(100)),
                 b'call "C:\\Private\\node.exe" %PRIVATE_ENV% X=PRIVATE --profile headless\n']
        for raw in samples:
            facts=h._routing_launcher_lexical_facts(raw)
            self.assertLessEqual(len(facts),64)
            for line in facts:
                self.assertLessEqual(len(line['tokens']),32)
                for token in line['tokens']:
                    kind=token['kind'] if isinstance(token,dict) else token
                    self.assertIn(kind,allowed)
                    if isinstance(token,dict):self.assertEqual(set(token),{'kind','quoted'})

    def test_truncation_is_bounded_and_observable(self):
        facts=h._routing_launcher_structure((b' '.join([b'PRIVATE']*100)+b'\n')*100)
        self.assertEqual(len(facts['lexical_facts']),64)
        self.assertEqual(facts['omitted_line_count'],36)
        self.assertTrue(all(x['tokens_truncated'] for x in facts['lexical_facts']))

    def test_lexical_tags_do_not_authorize_unknown_whole_wrapper(self):
        fs=base.fixture();raw=base.literal(fs).replace(b'setlocal',b'setlocal EnableDelayedExpansion')
        facts=h._routing_launcher_structure(raw)
        self.assertIn('enabledelayedexpansion',json.dumps(facts))
        self.assertFalse(facts['lexical_facts_authorize_execution'])
        with self.assertRaises(h.RoutingIdentityError):h._routing_launcher_spec(raw)

    def test_all_unknown_wrappers_still_stop_before_package_or_execution(self):
        fs=base.fixture();raw=base.literal(fs)
        for variant in (raw+b'echo PRIVATE\n',raw.replace(b'" %*',b'" --profile headless %*'),
                        raw.replace(b'exit /b',b'exit /b %errorlevel%')):
            fs=base.fixture();fs.put(fs.launcher,variant)
            runner=Mock(side_effect=AssertionError('no process'))
            observed={}
            with patch.object(h.subprocess,'run',runner):
                with self.assertRaises(h.RoutingIdentityError):
                    h._routing_installation({},fs.which,fs.read,fs.exists,observed)
            runner.assert_not_called()
            self.assertEqual([x[0] for x in fs.reads],[fs.launcher])
            self.assertIn('lexical_facts',observed['launcher_structure'])
            self.assertNotIn('PRIVATE',json.dumps(observed))

    def test_restart_same_bytes_same_redacted_facts(self):
        raw=b'@echo off\nset X=PRIVATE\ncall "%PRIVATE%"\n'
        self.assertEqual(h._routing_launcher_structure(raw),h._routing_launcher_structure(raw))

if __name__=='__main__':unittest.main(verbosity=2)
