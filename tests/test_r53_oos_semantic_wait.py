"""Real old-manifest/callsite regressions; synthetic local data, no execution."""
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
import importlib.util
import json
import sys
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("cost_chain_fixture", HERE / "test_r41_cost_application_chain.py")
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
S, C, H, I, Loop = fixture.S, fixture.C, fixture.H, fixture.I, fixture.Loop
# Exact historical source from the already reviewed 1927 base. Not a new pin.
OLD_HISTORY_SHA = "997d6d1e0e5c0c20f313478822c31140cfdda9e7f3ffd75e84d37531f7cc2c09"


@contextmanager
def old_history_loaded():
    real = S.file_hash
    target = Path(H.__file__).resolve()
    with patch.object(S, "file_hash", side_effect=lambda p: OLD_HISTORY_SHA if Path(p).resolve() == target else real(p)):
        yield


class OOSSemanticWait(unittest.TestCase):
    def setUp(self):
        self.f = fixture.Chain("runTest")
        self.addCleanup(self.f.doCleanups)
        with old_history_loaded():
            self.f.setUp()
        self.root = self.f.root
        self.original = {p: p.read_bytes() for p in self.root.rglob("*")
                         if p.is_file() and ("history" in p.parts or p in self.f.original_bytes)}

    def test_unsupported_or_missing_oos_history_waits_without_false_identity(self):
        for source in ("class Old:\n def f(self):\n  if True: return 1\n", "class Old:\n label = '旧策略'\n", None):
            with self.subTest(source=source):
                path = self.root / "strategies/qfthin_oldoos.py"
                if source is None:
                    if path.exists(): path.unlink()
                else: path.write_text(source, encoding="utf-8")
                before = (self.root / "state/continuation.json").read_bytes()
                attempted = {("OldOOS", "OOS", self.f.rules["ranges"]["out_of_sample_reserved"])}
                with patch.object(S, "catalogue", return_value=([], self.f.rules, {})), \
                     patch.object(S, "legacy_attempts", return_value=attempted), \
                     patch.object(S, "keep_validation_options", side_effect=AssertionError("unknown history cannot be treated as empty")), \
                     patch.object(I, "current", return_value=None), \
                     patch.object(fixture.HR, "replenish_locked", return_value=[]):
                    self.assertEqual(S.replenish(self.root, include_continuing=False, identity={}), [])
                state = S.load(self.root / "state/continuation.json")
                self.assertEqual(state["oos_semantic_wait"]["source"], "UNKNOWN")
                self.assertEqual(state["action"], "WAIT_OOS_SEMANTIC_EVIDENCE")
                self.assertEqual(state["supply"]["jobs"], json.loads(before)["supply"]["jobs"])
                self.assertEqual(state["historical_research"], self.f.old_history)
                if source is not None: self.assertEqual(path.read_text(encoding="utf-8"), source)


if __name__ == "__main__": unittest.main(verbosity=2)
