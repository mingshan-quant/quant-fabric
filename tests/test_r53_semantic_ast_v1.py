"""No strategy execution: exact legacy identity fixtures and fail-closed syntax."""
import ast
import copy
import hashlib
import json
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
