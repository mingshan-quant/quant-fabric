import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from runtime.hub import owner_attention_gate as gate


AT = "2026-11-18T10:00:00+00:00"


class OwnerAttentionScope(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.ledger = root / "delivery.jsonl"
        paths = patch.multiple(gate, LOCK=root / "lock", STATE=root / "state.json", LEDGER=self.ledger)
        paths.start()
        self.addCleanup(paths.stop)
        clock = patch.object(gate, "now_iso", return_value=AT)
        clock.start()
        self.addCleanup(clock.stop)

    def test_worker_error_delivers_once_without_declaring_owner_action(self):
        text = f"AUTONOMY_READ_ONLY_ALERT generated_at={AT} runtime_condition=IDENTITY_MISMATCH"
        self.assertTrue(gate.should_deliver("worker", text, "autonomy"))
        self.assertFalse(gate.should_deliver("worker", text, "autonomy"))
        rows = [json.loads(line) for line in self.ledger.read_text().splitlines()]
        self.assertEqual([(r["severity"], r["action"], r["owner_action_required"]) for r in rows],
                         [("ERROR", "DELIVER", False), ("ERROR", "SUPPRESS", False)])

    def test_legacy_human_recovery_label_does_not_assign_to_owner(self):
        text = (f"AUTONOMY_READ_ONLY_ALERT generated_at={AT} "
                "runtime_condition=HUMAN_RECOVERY_REQUIRED mode=BLOCKED_EXTERNAL")
        decision = {}
        self.assertTrue(gate.should_deliver("worker", text, "autonomy", decision=decision))
        self.assertIs(decision["owner_action_required"], False)
        self.assertIn("需工程接收者核对", gate.owner_message(text, "autonomy"))
        self.assertNotIn("请处理", gate.owner_message(text, "autonomy"))


if __name__ == "__main__":
    unittest.main()
