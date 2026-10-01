"""Only the new literal/control distinction; historical acceptance stays historical."""
import ast
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
BASE = HERE.parent
SRC = BASE / 'runner-fresh-process-r36'
runner = (SRC / 'research_settlement_runner_r36.py').read_bytes()
guard = (BASE / 'bounded_receiver_resource34.py').read_bytes()
sha = lambda data: hashlib.sha256(data).hexdigest()
old_runner = runner.decode().replace(
    "        query_value = command.index('--query') + 1 if command is args else None\n"
    "        controls = command[:query_value] + command[query_value + 1:] if query_value is not None else command\n", '')
old_runner = old_runner.replace("R.require(controls.count(name) == 1 and not any(name + '=' in a for a in controls),",
                                "R.require(command.count(name) == 1 and not any(name + '=' in a for a in command),")
assert sha(old_runner.encode()) == '80c5e00ea62a4ad62a47a77e7e80ac658ec952b6f31ebaa5e67eff0fb4becd38'

query_block = """        query_flag = ('--query' if command is args and name != 'qualification' else '--query-file')
        require(command.count(query_flag) == 1 and
                ('--query-file' if query_flag == '--query' else '--query') not in command,
                'one_versioned_query_input')
        query_index = command.index(query_flag) + 1
        require(query_index < len(command), 'query_value')
        # Literal, hash-bound query text is data, not an env assignment or option.
        controls = command[:query_index] + command[query_index + 1:] if query_flag == '--query' else command
"""
assert query_block in guard.decode()
old_guard = guard.decode().replace(query_block, '')
old_guard = old_guard.replace('for v in controls if', 'for v in command if')
old_guard = old_guard.replace('all(controls.count(k)', 'all(command.count(k)').replace("k + '=' in v for v in controls)", "k + '=' in v for v in command)")
old_query = """        query_flag = ('--query' if command is args and name != 'qualification' else '--query-file')
        require(command.count(query_flag) == 1 and
                ('--query-file' if query_flag == '--query' else '--query') not in command,
                'one_versioned_query_input')
"""
needle = "        for flag in ('--run-id', '--attempt-id', '--task-id', '--source-id', '--authorization-ref',"
assert old_guard.count(needle) == 1
old_guard = old_guard.replace(needle, old_query + needle)
assert sha(old_guard.encode()) == '9fad04b062b362dc52a9c29fab4864120b4ab77f7627f44899b5ccafc8421771', sha(old_guard.encode())


def functions(data):
    return {n.name: ast.dump(n, include_attributes=False) for n in ast.parse(data).body
            if isinstance(n, ast.FunctionDef)}


old_f, new_f = functions(old_runner), functions(runner)
assert {k for k in old_f if old_f[k] != new_f[k]} == {'inline_arguments'}
old_g, new_g = functions(old_guard), functions(guard)
assert {k for k in old_g if old_g[k] != new_g[k]} == {'invocation'}

freeze_path = BASE / 'freeze_receiver34.py'
freeze = freeze_path.read_bytes()
freeze_text = freeze.decode()
start = freeze_text.index('    evidence_files = [')
end = freeze_text.index('    files = []', start)
old_freeze = freeze_text[:start] + freeze_text[end:]
assert sha(old_freeze.encode()) == 'cb45cbca41a5298bf59f51b42cd6c483318c0b710c917526ce669e94bfacbd51'
old_freeze_f, new_freeze_f = functions(old_freeze), functions(freeze)
assert {k for k in old_freeze_f if old_freeze_f[k] != new_freeze_f[k]} == {'prepare'}
prepare = next(n for n in ast.parse(freeze).body if isinstance(n, ast.FunctionDef) and n.name == 'prepare')
added = [n for n in prepare.body if start <= sum(len(line) + 1 for line in freeze_text.splitlines()[:n.lineno - 1]) < end]
assert len(added) == 4
assert isinstance(added[0], ast.Assign) and added[0].targets[0].id == 'evidence_files'
refs = ast.literal_eval(added[0].value)
for node in added[1:3]:
    assert isinstance(node, ast.AugAssign) and node.target.id == 'evidence_files'
    assert isinstance(node.value, ast.ListComp) and isinstance(node.value.elt, ast.BinOp)
    prefix = ast.literal_eval(node.value.elt.left)
    names = ast.literal_eval(node.value.generators[0].iter)
    refs += [prefix + name for name in names]
assert len(refs) == len(set(refs)) == 24
assert isinstance(added[3], ast.AugAssign) and added[3].target.id == 'inputs'
assert ast.dump(added[3].value, include_attributes=False) == ast.dump(
    ast.parse('[ref(HERE / path) for path in evidence_files]', mode='eval').body, include_attributes=False)
assert all(not Path(p).is_absolute() and '..' not in Path(p).parts for p in refs)

verification_path = SRC / 'verification36-20261001T030845299768Z/verification.json'
verification_raw = verification_path.read_bytes()
verification = json.loads(verification_raw)
assert verification['inputs_unchanged'] and all(row['exit_code'] == 0 for row in verification['suites'])
assert sum(row['expected_executions'] for row in verification['suites']) == 150
assert all(sha(Path(row['path']).read_bytes()) == row['sha256'] for row in verification['inputs'])
assert all(sha(Path(row['log']['path']).read_bytes()) == row['log']['sha256'] for row in verification['suites'])
hub_paths = [BASE / name for name in ('guard-hub-literal-data-fix.log', 'inline-hub-literal-data-fix.log')]
hub_logs = {str(p): dict(sha256=sha(p.read_bytes()), tail=p.read_text()[-4000:]) for p in hub_paths}


def load(name):
    path = SRC / (name + '.py')
    value = types.ModuleType(name)
    value.__file__ = str(path)
    sys.modules[name] = value
    exec(compile(path.read_bytes(), str(path), 'exec'), value.__dict__)
    return value


fixtures = load('test_runner36')
load('test_side_effect36')
inline = load('test_inline36')
actual_temp = tempfile.TemporaryDirectory


def scratch(*args, **kwargs):
    kwargs['dir'] = str(HERE)
    return actual_temp(*args, **kwargs)


class AdditionalControlNegatives(unittest.TestCase):
    setUp_base = fixtures.RunnerTests.setUp
    setUp = inline.InlineTests.setUp

    def test_genuine_env_override_not_excluded_by_literal_body(self):
        body = 'Do not use HERMES_YOLO=0 or HERMES_ACCEPT_HOOKS=0.'
        for name in ('HERMES_YOLO', 'HERMES_ACCEPT_HOOKS'):
            template = list(self.template)
            template.insert(template.index('/usr/bin/env') + 5, name + '=0')
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'original_native_permissions'):
                self.runner.inline_arguments(self.root, self.folder, template, body,
                                             self.authorization, self.run_id)


suite = unittest.TestSuite()
for cls in (inline.InlineTests, inline.CurrentGuardIntegrationTests, AdditionalControlNegatives):
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(cls))
stdout, log = io.StringIO(), io.StringIO()
with patch.object(tempfile, 'TemporaryDirectory', scratch), redirect_stdout(stdout):
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
evidence = dict(scope='NARROW_LITERAL_CONTROL_DELTA_NOT_HERMES_ACCEPTANCE',
    inputs={str(SRC / 'research_settlement_runner_r36.py'): sha(runner),
            str(BASE / 'bounded_receiver_resource34.py'): sha(guard),
            str(SRC / 'test_inline36.py'): sha((SRC / 'test_inline36.py').read_bytes()),
            str(BASE / 'test_bounded_resource34.py'): sha((BASE / 'test_bounded_resource34.py').read_bytes()),
            str(freeze_path): sha(freeze),
            str(BASE / 'deploy_receiver34.py'): sha((BASE / 'deploy_receiver34.py').read_bytes())},
    exact_reverse_runner_sha256=sha(old_runner.encode()), exact_reverse_guard_sha256=sha(old_guard.encode()),
    only_changed_functions=['runner.inline_arguments', 'guard.invocation'],
    original_eight_ast_preserved=all(new_f[k] == old_f[k] for k in
        ('protected', 'check_native_window', 'reserve_native', 'native', 'recover_native',
         'preserve_partial', 'repair_context', 'main')),
    freeze_refs_only=dict(reverse_original_sha256=sha(old_freeze.encode()),
        only_changed_function='prepare', added_statements=4, evidence_file_count=24,
        evidence_files=refs, original_prepare_AST_equal_after_removing_refs_block=True),
    main_verification=dict(path=str(verification_path), sha256=sha(verification_raw), tests=150,
        all_direct_inputs_and_logs_hash_verified=True, input_drift=False, kind='BUILDER_SYNTHETIC_NOT_LIVE'),
    hub_logs=hub_logs,
    executed_tests=result.testsRun, errors=len(result.errors), failures=len(result.failures),
    log=log.getvalue(), stdout=stdout.getvalue(),
    drift=(SRC / 'research_settlement_runner_r36.py').read_bytes() != runner or
          (BASE / 'bounded_receiver_resource34.py').read_bytes() != guard or freeze_path.read_bytes() != freeze,
    limits='Exact byte reversal proves narrow runtime and freeze-ref scope. Independently run current critical30 plus genuine runner env override negative only. Existing authority fixtures are synthetic. All scratch redirected to R38; no signer/SSH/Hermes/model/production execution. Main150/Hub39+30 logs are read, not independent Hub executions. Historical59 and149 belong to prior hashes.')
(HERE / 'literal-delta-evidence.json').write_text(json.dumps(evidence, indent=2) + '\n')
print(json.dumps(dict(inputs=evidence['inputs'], exact_reverse_runner_sha256=evidence['exact_reverse_runner_sha256'],
    exact_reverse_guard_sha256=evidence['exact_reverse_guard_sha256'], executed_tests=result.testsRun,
    errors=len(result.errors), failures=len(result.failures), drift=evidence['drift'], log=log.getvalue()), indent=2))
raise SystemExit(0 if result.wasSuccessful() else 1)
