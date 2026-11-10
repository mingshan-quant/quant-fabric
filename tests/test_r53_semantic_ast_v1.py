"""No strategy execution: exact legacy identity fixtures and fail-closed syntax."""
import ast
import copy
import hashlib
import json
import importlib
import re
import subprocess
from unittest.mock import patch
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "core/producer"), str(ROOT / "producer")]
import semantic_ast_v1 as V
import supply_core as S
import historical_research_v1 as H

FIXTURE = Path(__file__).resolve().parent / "fixtures/r53_semantic_legacy"


class LegacySemanticIdentity(unittest.TestCase):
    def test_two_old_semantics_and_candidate_ids_are_preserved(self):
        origin = json.loads((FIXTURE / "ORIGIN.json").read_bytes())
        for name, old in origin["candidates"].items():
            raw = (FIXTURE / name).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), old["strategy_sha256"])
            semantic = S.semantic_hash(raw.decode())
            self.assertEqual(semantic, old["old_semantic_sha256"])
            self.assertEqual(H.source_semantic_hash(raw.decode()), semantic)
            binding = dict(old["binding"], strategy_semantic_sha256=semantic)
            self.assertEqual(S.digest(binding), old["old_candidate_id"])

    def test_class_name_and_docstrings_remain_neutral(self):
        a = '"""说明"""\nclass Original:\n """old doc"""\n x = 1\n'
        b = 'class Renamed:\n """new doc"""\n x = 1\n'
        self.assertEqual(V.semantic_hash(a), V.semantic_hash(b))

    def test_economic_change_remains_a_different_semantic_identity(self):
        raw = (FIXTURE / "qfthin_r40td8d2ea05ee96.py").read_text()
        self.assertNotEqual(V.semantic_hash(raw), V.semantic_hash(raw.replace("stoploss = -0.035", "stoploss = -0.030")))

    def test_warmup_only_still_changes_evaluation_but_not_mechanism(self):
        raw = (FIXTURE / "qfthin_r40td8d2ea05ee96.py").read_text()
        other = raw.replace("startup_candle_count = 30", "startup_candle_count = 40")
        self.assertNotEqual(S.semantic_hash(raw), S.semantic_hash(other))
        self.assertEqual(H.mechanism_semantic_hash(raw), H.mechanism_semantic_hash(other))

    def test_same_source_reuses_parsing_without_hiding_source_changes(self):
        raw = (FIXTURE / "qfthin_r40td8d2ea05ee96.py").read_text()
        H._cached_mechanism_semantic_hash.cache_clear()
        self.addCleanup(H._cached_mechanism_semantic_hash.cache_clear)
        with patch.object(H, "source_semantic_hash", wraps=H.source_semantic_hash) as compute:
            cold = H.mechanism_semantic_hash(raw)
            self.assertEqual(H.mechanism_semantic_hash(raw), cold)
            self.assertEqual(compute.call_count, 1)
            changed = H.mechanism_semantic_hash(raw.replace("stoploss = -0.035", "stoploss = -0.030"))
            self.assertNotEqual(changed, cold)
            self.assertEqual(compute.call_count, 2)
        self.assertEqual(H.mechanism_semantic_hash(raw.encode()), cold)

    def test_mutating_the_same_ast_does_not_reuse_a_stale_digest(self):
        tree = ast.parse("class C:\n startup_candle_count = 30\n stoploss = -0.035\n")
        before = H.mechanism_semantic_hash(tree)
        self.assertEqual(ast.literal_eval(tree.body[0].body[0].value), 0)
        tree.body[0].body[1].value = ast.parse("-0.030", mode="eval").body
        self.assertNotEqual(H.mechanism_semantic_hash(tree), before)

    def test_reviewed_three_families_and_existing_gates_are_supported(self):
        for family in H.FAMILIES:
            base = S.render(H.frozen_row(family), "ReviewedLegacy")
            self.assertRegex(S.semantic_hash(base), "^[0-9a-f]{64}$")
            for gate in H.gate_variants(family):
                text = H.render_gated_strategy(base, family, gate)
                self.assertRegex(H.mechanism_semantic_hash(text), "^[0-9a-f]{64}$")

    def test_empty_new_type_params_are_neutral_but_nonempty_are_rejected(self):
        node = ast.parse("class C:\n pass")
        if "type_params" in node.body[0]._fields:
            self.assertEqual(node.body[0].type_params, [])
            node.body[0].type_params = [ast.Name(id="NewType", ctx=ast.Load())]
            with self.assertRaisesRegex(ValueError, "nonempty_type_params"):
                V.legacy_dump(node)

    def test_new_grammar_and_unsupported_old_nodes_never_get_raw_hash_fallback(self):
        for text in ("type Alias = int", "class C[T]:\n pass", 't"hello {x}"', 'x = f"hello {value}"', "match x:\n case 1: pass"):
            with self.subTest(text=text):
                with self.assertRaisesRegex(ValueError, "semantic_ast_v1_unsupported"):
                    V.semantic_hash(text)

    def test_unknown_ast_fields_are_not_silently_discarded(self):
        tree = ast.parse("x = 1")
        node = tree.body[0]
        node._fields = tuple(node._fields) + ("unknown_semantics",)
        node.unknown_semantics = "must preserve or reject"
        with self.assertRaisesRegex(ValueError, "unknown_fields"):
            V.legacy_dump(tree)

    def test_nonascii_values_and_nonfinite_or_oversize_sources_fail_closed(self):
        for text in ('x = "新"', "x = 1e1000", "#" * 50001):
            with self.assertRaisesRegex(ValueError, "semantic_ast_v1_"):
                V.semantic_hash(text)

    def test_empty_fields_are_always_in_legacy_dump(self):
        text = "class C:\n def f(self):\n  return None\n"
        dump = V.legacy_dump(ast.parse(text))
        self.assertIn("bases=[]", dump)
        self.assertIn("decorator_list=[]", dump)
        self.assertIn("posonlyargs=[]", dump)
        self.assertIn("type_ignores=[]", dump)
        self.assertIn("Constant(value=None)", dump)
        self.assertNotIn("type_params", dump)


class FrozenScienceScope(unittest.TestCase):
    def test_cold_and_late_frozen_imports_never_reuse_or_leak_current_modules(self):
        sys.path.insert(0, str(ROOT/'tests'))
        try:
            import r53_fixed_science_fixture as fixed
        finally:
            sys.path.pop(0)
        current = {name: importlib.import_module(name) for name in ('feedback_state', 'pack_new')}
        stable = {name: sys.modules[name] for name in ('json', 'unittest', 'pathlib')}
        prior_cache = fixed._modules
        prior_path = list(sys.path)
        fixed._modules = None
        try:
            with fixed.scientific_import_scope():
                source = fixed.root()
                for name, original in current.items():
                    loaded = importlib.import_module(name)
                    self.assertIsNot(loaded, original)
                    self.assertTrue(Path(loaded.__file__).resolve().is_relative_to(source))
                sys.modules['qf_fixed_scope_alias'] = sys.modules['pack_new']
                fractions = importlib.import_module('fractions')
            for name, original in current.items():
                self.assertIs(sys.modules[name], original)
            for name, original in stable.items():
                self.assertIs(sys.modules[name], original)
            self.assertIs(sys.modules['fractions'], fractions)
            self.assertNotIn('qf_fixed_scope_alias', sys.modules)
            self.assertEqual(sys.path, prior_path)
            # Exceptions must restore entry objects exactly as normal exit does.
            with self.assertRaisesRegex(RuntimeError, 'scope-original-error'):
                with fixed.scientific_import_scope():
                    importlib.import_module('feedback_state')
                    raise RuntimeError('scope-original-error')
            self.assertIs(sys.modules['feedback_state'], current['feedback_state'])
            self.assertIs(sys.modules['pack_new'], current['pack_new'])
        finally:
            fixed._modules = prior_cache

    def test_symlink_source_root_cleans_frozen_alias_and_restores_current_objects(self):
        import tempfile
        import types
        sys.path.insert(0, str(ROOT/'tests'))
        try:
            import r53_fixed_science_fixture as fixed
        finally:
            sys.path.pop(0)
        name = 'qf_r53_controlled_frozen_alias_probe'
        self.assertNotIn(name, sys.modules)
        current = sys.modules['supply_core']
        stdlib_json = sys.modules['json']
        before_path = list(sys.path)
        with tempfile.TemporaryDirectory(prefix='r53-scope-alias-') as td:
            top = Path(td).resolve()
            source = top/'source'
            (source/'core/producer').mkdir(parents=True)
            (source/'producer').mkdir()
            # Name isolation is metadata only; no synthetic/product module runs.
            (source/'core/producer/supply_core.py').touch()
            alias = top/'source-alias'
            alias.symlink_to(source, target_is_directory=True)
            module = types.ModuleType(name)
            module.__file__ = str(alias/'core/producer/not_executed.py')
            try:
                with fixed._scientific_module_scope(alias):
                    self.assertNotIn('supply_core', sys.modules)
                    sys.modules[name] = module
                self.assertNotIn(name, sys.modules)
                self.assertIs(sys.modules['supply_core'], current)
                self.assertIs(sys.modules['json'], stdlib_json)
                self.assertEqual(sys.path, before_path)
            finally:
                sys.modules.pop(name, None)

    def test_absent_current_late_import_is_removed_without_clearing_stdlib(self):
        sys.path.insert(0, str(ROOT/'tests'))
        try:
            import r53_fixed_science_fixture as fixed
        finally:
            sys.path.pop(0)
        previous = {name: sys.modules.pop(name, None) for name in ('feedback_state','pack_new')}
        stdlib_json = sys.modules['json']
        try:
            with fixed.scientific_import_scope():
                for name in previous:
                    loaded = importlib.import_module(name)
                    self.assertTrue(Path(loaded.__file__).resolve().is_relative_to(fixed.root()))
            for name in previous:
                self.assertNotIn(name, sys.modules)
            self.assertIs(sys.modules['json'], stdlib_json)
        finally:
            for name, value in previous.items():
                if value is not None:
                    sys.modules[name] = value


class FrozenScienceCI(unittest.TestCase):
    def test_missing_frozen_history_is_refused_before_clone(self):
        # S11 now runs these checks locally. A shallow/missing object must still
        # fail before any clone or fallback to present-day scientific semantics.
        spec=importlib.util.spec_from_file_location('frozen_history_contract',ROOT/'tests/r53_fixed_science_fixture.py')
        fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
        with patch.object(fixture.subprocess,'check_call',side_effect=subprocess.CalledProcessError(128,[]))as git:
            with self.assertRaises(subprocess.CalledProcessError):fixture.root()
        self.assertEqual(git.call_count,1)
        self.assertEqual(git.call_args.args[0],['git','--no-replace-objects','-C',str(ROOT),
            'cat-file','-e',fixture.COMMIT+'^{commit}'])


if __name__ == "__main__":
    unittest.main(verbosity=2)
