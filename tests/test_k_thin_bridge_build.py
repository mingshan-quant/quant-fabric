"""Build-only regression and fixed runtime-lightness checks on local Source."""
import ast
import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

W = Path(__file__).resolve().parents[1]
D = W/'tools/root_ops/owned_governed_thin_bridge/r2'
R = W
R1 = W/'tools/root_ops/owned_governed_thin_bridge/r1/observer_owned_governed_entry.Source.py'
ORIGINAL = W/'runtime/hub/observer_candidate_bridge.py'
OLD = W/'tools/root_ops/owned_governed_thin_bridge/historical/observer_candidate_bridge.old-cron.Source.py'
spec = importlib.util.spec_from_file_location('owned_bridge_source_builder', D/'build_entry_R2.Source.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class DeterministicBuild(unittest.TestCase):
    def test_exact_rebuild_and_create_only(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)/'fresh'
            builder.build(R1, ORIGINAL, OLD, output)
            expected = D/'generated'
            self.assertEqual(sorted(p.name for p in output.iterdir()),
                             sorted(p.name for p in expected.iterdir()))
            for path in output.iterdir():
                self.assertEqual(path.read_bytes(), (expected/path.name).read_bytes())
            before = {p.name: p.read_bytes() for p in output.iterdir()}
            with self.assertRaises(FileExistsError):
                builder.build(R1, ORIGINAL, OLD, output)
            self.assertEqual(before, {p.name: p.read_bytes() for p in output.iterdir()})

    def test_all_three_bad_inputs_refuse_before_output(self):
        inputs = [R1, ORIGINAL, OLD]
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            for index, source in enumerate(inputs):
                bad = base/('bad-%s.py' % index)
                bad.write_bytes(source.read_bytes() + b'\n# altered\n')
                args = list(inputs)
                args[index] = bad
                output = base/('never-created-%s' % index)
                with self.assertRaisesRegex(ValueError, 'INPUT_WHOLE'):
                    builder.build(*args, output)
                self.assertFalse(output.exists())

    def test_small_literal_exact_functions_and_complete_closure(self):
        entry = (D/'generated/observer_owned_governed_entry.Source.py').read_bytes()
        tree = ast.parse(entry)
        literal = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                       and any(isinstance(t, ast.Name) and t.id == 'ORIGINAL_HELPERS_SOURCE'
                               for t in n.targets))
        proof = json.loads((D/'generated/BUILD_HELPER_AST_GLOBALS_PROOF.json').read_bytes())
        self.assertEqual(proof['helper_source'], {'bytes': len(literal.encode()),
            'sha256': hashlib.sha256(literal.encode()).hexdigest()})
        self.assertLess(len(literal.encode()), 16384)
        self.assertEqual(set(builder.function_map(literal)), set(builder.HELPERS))
        self.assertEqual(proof['unbound_globals'], [])
        original = builder.function_map(ORIGINAL.read_bytes())
        selected = builder.function_map(literal)
        for name in builder.HELPERS:
            self.assertEqual(builder.dump(selected[name]), builder.dump(original[name]))
        # Replacing a required namespace key is a real missing-global countercase.
        missing = builder.globals_used(literal) - (builder.NAMESPACE_KEYS - {'re'})
        self.assertIn('re', missing)

    def test_runtime_only_small_compile_all_dynamic_gates_same_AST(self):
        raw = (D/'generated/observer_owned_governed_entry.Source.py').read_bytes()
        tree = ast.parse(raw)
        imports = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        self.assertFalse(imports & {'ast', 'symtable', 'builtins'})
        self.assertFalse(any(isinstance(n, ast.Name) and n.id in {'ast', 'symtable'}
                             for n in ast.walk(tree)))
        before, after = builder.function_map(R1.read_bytes()), builder.function_map(raw)
        self.assertEqual(before.keys(), after.keys())
        for name in before.keys() - {'original_helpers'}:
            self.assertEqual(builder.dump(before[name]), builder.dump(after[name]))
        calls = [n for n in ast.walk(after['original_helpers']) if isinstance(n, ast.Call)]
        compiled = [n for n in calls if isinstance(n.func, ast.Name) and n.func.id == 'compile']
        self.assertEqual(len(compiled), 1)
        self.assertEqual(ast.dump(compiled[0].args[0]), ast.dump(ast.Name(id='ORIGINAL_HELPERS_SOURCE', ctx=ast.Load())))
        self.assertTrue(any(isinstance(n.func, ast.Attribute) and n.func.attr == 'raw_file' for n in calls))
        owner = json.loads((D/'generated/RUN-owner-scope.json').read_bytes())
        self.assertEqual(set(owner['import_modules']), {'main'})
        self.assertEqual(owner['entrypoints'], {'/opt/quant-fabric/' + builder.ENTRY_REL:
            hashlib.sha256(raw).hexdigest()})


if __name__ == '__main__':
    unittest.main(verbosity=2)
