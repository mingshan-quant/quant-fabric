#!/usr/bin/env python3

import importlib.util
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "working" / "scripts" / "evidence_index_bnb_min_backtest_absorber.py"
SPEC = importlib.util.spec_from_file_location("bnb_absorber", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


class BnbAbsorberIdempotencyTest(unittest.TestCase):
    def test_superseded_base_key_cannot_emit_the_same_repair_again(self):
        structured = {"profit_total_abs": 1.0, "profit_factor": 1.2, "total_trades": 5}
        self.assertTrue(MODULE.needs_classification_repair(
            "base", {"base"}, set(), set(), True, structured, 20
        ))
        self.assertFalse(MODULE.needs_classification_repair(
            "base", {"base"}, set(), {"base"}, True, structured, 20
        ))


if __name__ == "__main__":
    unittest.main()
