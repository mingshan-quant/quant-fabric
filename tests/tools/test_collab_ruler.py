"""#1408 ruler: seat parsing and baton accounting on synthetic originals."""
import importlib.util, json, sys, tempfile, unittest
from datetime import timedelta
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "AGENTS.md").is_file())
spec = importlib.util.spec_from_file_location("collab_ruler", ROOT / "tools" / "collab" / "collab_ruler.py")
R = importlib.util.module_from_spec(spec); spec.loader.exec_module(R)


def comment(i, minute, body, thread=1, login="owner"):
    return {"id": i, "created_at": f"2026-12-15T10:{minute:02d}:00Z", "body": body,
            "user": {"login": login}, "issue_url": f"https://api.github.com/repos/o/r/issues/{thread}"}


class CollabRulerTest(unittest.TestCase):
    def run_measure(self, comments):
        R.CUT = R.t("2026-12-15T12:00:00Z"); R.START = R.CUT - timedelta(days=1)
        with tempfile.TemporaryDirectory() as d:
            for name, data in (("comments.json", comments), ("pulls.json", []), ("issues.json", []), ("runs.json", [])):
                Path(d, name).write_text(json.dumps(data), encoding="utf-8")
            return R.measure(d)

    def test_seats_come_from_first_line_and_bots(self):
        self.assertEqual(R.seat_of(comment(1, 0, "Main（Codex 会话 x）｜接")), "Main")
        self.assertEqual(R.seat_of(comment(2, 0, "GO `abc1234`｜GPT 主聊天（OpenAI）｜仅复核")), "GPT主聊天")
        self.assertEqual(R.seat_of(comment(3, 0, "anything", login="chatgpt-codex-connector[bot]")), "Codex连接器")
        self.assertEqual(R.seat_of(comment(4, 0, "随手一句")), "未识别")

    def test_answered_unanswered_and_reping(self):
        out = self.run_measure([
            comment(1, 0, "Claude 主聊天｜请 Main 合入"),
            comment(2, 10, "Claude 主聊天｜再请 Main 合入"),
            comment(3, 30, "Main（Codex）｜已合"),
            comment(4, 40, "Claude 主聊天｜请 Hermes 读回", thread=2),
        ])
        h = out["handoffs"]
        self.assertEqual((h["answered_in_thread"], h["never_answered_in_thread"], h["reping_before_answer"]), (1, 1, 1))
        self.assertEqual(h["answer_h_p50"], 0.5)  # measured from the first ask, not the re-ping


if __name__ == "__main__":
    unittest.main()
