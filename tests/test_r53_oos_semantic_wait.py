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
                self.assertEqual(state["action"], "IDLE_FROZEN_RANGE_EXHAUSTED")
                self.assertEqual(state["oos_semantic_wait"]["state"], "WAIT_OOS_SEMANTIC_EVIDENCE")
                self.assertEqual(state["supply"]["jobs"], json.loads(before)["supply"]["jobs"])
                self.assertEqual(state["historical_research"], self.f.old_history)
                if source is not None: self.assertEqual(path.read_text(encoding="utf-8"), source)

    def test_real_loop_oos_wait_keeps_new_utc_input_channel_open(self):
        path = self.root / "strategies/qfthin_oldoos.py"
        path.write_text("class Old:\n def f(self):\n  if True: return 1\n", encoding="utf-8")
        # Complete the original fixed three-market identity fixture; the cost
        # chain alone only needed ETH. These are synthetic local bytes.
        data = Path(self.f.cfg["datadir"])/"futures"
        for name in S.DATA_NAMES:
            if not (data/name).exists():
                S.exclusive(data/name, b"[[1,1]]\n")
        before = S.load(self.root / "state/continuation.json")
        artifacts = {p: p.read_bytes() for p in self.root.rglob("*")
                     if p.is_file() and ("history" in p.parts or "items" in p.parts or "strategies" in p.parts or "data" in p.parts)}
        attempted = {("OldOOS", "OOS", self.f.rules["ranges"]["out_of_sample_reserved"])}
        published = {"state": "PUBLISHED", "input_version": "b"*64}
        with patch.object(S, "catalogue", return_value=([], self.f.rules, {})), \
             patch.object(S, "legacy_attempts", return_value=attempted), \
             patch.object(S, "keep_validation_options", side_effect=AssertionError("unknown is not empty")), \
             patch.object(I, "current", return_value=None), \
             patch.object(I, "advance", return_value=published) as advance, \
             patch.object(fixture.HR, "replenish_locked", return_value=[]), \
             patch.object(Loop, "cost_source_present", return_value=False):
            # Cost's separate known old-source failure belongs to slice2. This
            # exercises the real loop/replenish input scheduling edge only.
            outcome = Loop.iteration(self.root, guard=lambda _: {"ok": True},
                                     run=lambda *_: self.fail("unknown OOS cannot run"))
        self.assertEqual(outcome, "WAIT_FROZEN_RANGE")
        advance.assert_called_once_with(self.root, Loop.PY)
        state = S.load(self.root / "state/continuation.json")
        self.assertEqual(state["input_update_observation"], published)
        self.assertEqual(state["oos_semantic_wait"]["state"], "WAIT_OOS_SEMANTIC_EVIDENCE")
        self.assertEqual(state["oos_semantic_wait"]["source"], "UNKNOWN")
        self.assertEqual(state["action"], "IDLE_FROZEN_RANGE_EXHAUSTED")
        self.assertEqual(state["supply"]["jobs"], before["supply"]["jobs"])
        self.assertEqual(state["historical_research"], before["historical_research"])
        self.assertEqual({p: p.read_bytes() for p in artifacts}, artifacts)
        self.assertFalse(list((self.root / "packages").glob("*")))
        self.assertFalse(list((self.root / "outbox").iterdir()))


if __name__ == "__main__": unittest.main(verbosity=2)
