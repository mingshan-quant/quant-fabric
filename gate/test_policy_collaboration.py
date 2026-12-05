"""Comparisons for ordinary changes and protected test preservation."""
import unittest
from policy import choose_tests, review_reasons

P = {"version": 2, "suites": ["tests/test_base.py"], "test_roots": ["tests", "gate"],
     "passive": ["README.md"], "protected": ["executor/**", "gate/**", "GOALS.md"]}

def why(old, new, changed):
    return review_reasons(P, old, new, changed,
                          base_modes=dict.fromkeys(old, 0o444), head_modes=dict.fromkeys(new, 0o444))

class CollaborationPolicy(unittest.TestCase):
    def test_ordinary_code_and_new_test_are_not_automatically_mandatory_review(self):
        old = {"research/calc.py": b"def score(x): return x\n"}
        new = {**old, "research/calc.py": b"def score(x): return x + 1\n",
               "tests/test_calc.py": b"def test_score(): assert True\n"}
        self.assertEqual(why(old, new, set(new)), [])

    def test_sensitive_and_transitive_dependencies_remain_reviewed(self):
        old = {"executor/live.py": b"from research.logic import score\n",
               "research/logic.py": b"def score(): return 1\n"}
        new = {**old, "research/logic.py": b"def score(): return 2\n"}
        self.assertTrue(any("dependencies" in reason for reason in why(old, new, {"research/logic.py"})))

    def test_existing_test_removal_or_change_is_not_passed_off_as_append(self):
        path = "tests/test_calc.py"
        old = {path: b"import unittest\nclass TestA(unittest.TestCase):\n    def test_a(self):\n        self.assertTrue(True)\n"}
        for raw in (b"import unittest\nclass TestA(unittest.TestCase):\n    def test_a(self):\n        pass\n", None):
            new = {} if raw is None else {path: raw}
            self.assertTrue(why(old, new, {path}))
        new = {path: old[path] + b"\nclass TestB(unittest.TestCase):\n    def test_b(self):\n        self.assertEqual(1, 1)\n"}
        self.assertEqual(why(old, new, {path}), [])
        new = {path: old[path] + b"\nclass TestA(unittest.TestCase):\n    def test_a(self): pass\n"}
        self.assertTrue(why(old, new, {path}))

    def test_imported_module_associates_real_transitive_test(self):
        old = {"tests/test_base.py": b"def test_base(): pass\n",
               "tests/test_use.py": b"from research.adapter import run\n",
               "research/adapter.py": b"from research.maths import value\n",
               "research/maths.py": b"def value(): return 1\n"}
        new = {**old, "research/maths.py": b"def value(): return 2\n"}
        base, candidate = choose_tests(P, old, new, {"research/maths.py"})
        self.assertIn("tests/test_use.py", base)
        self.assertEqual(base, candidate)

    def test_more_than_forty_suites_are_not_rejected(self):
        old = {"tests/test_base.py": b"def test_base(): pass\n"}
        new = {**old, **{f"tests/test_new_{n}.py": b"def test_x(): pass\n" for n in range(45)}}
        base, candidate = choose_tests(P, old, new, set(new) - set(old))
        self.assertEqual(len(base), 1)
        self.assertEqual(len(candidate), 46)

if __name__ == "__main__":
    unittest.main()
