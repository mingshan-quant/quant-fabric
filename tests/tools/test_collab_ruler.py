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
    def run_measure(self, comments, pulls=(), cut="2026-12-15T12:00:00Z", runs=()):
        R.CUT = R.t(cut); R.START = R.CUT - timedelta(days=1)
        with tempfile.TemporaryDirectory() as d:
            for name, data in (("comments.json", comments), ("pulls.json", list(pulls)), ("issues.json", []), ("runs.json", list(runs))):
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

    # #1409/7739225838 counterexample 2: a seat named inside the message must not take the signature.
    def test_named_seat_in_text_does_not_override_signature(self):
        c = comment(5, 0, "Claude 主聊天｜请 GPT 深审核对")
        self.assertEqual(R.seat_of(c), "Claude主聊天")
        h = self.run_measure([c])["handoffs"]
        self.assertEqual((h["distinct_asks"], h["never_answered_in_thread"], h["answered_within_1h_share"]), (1, 1, 0.0))
        self.assertEqual(R.seat_of(comment(6, 0, "随手提到 Main 与 GPT 深审，没有署名段")), "未识别")

    # #1409/7739225838 counterexample 1: every column is cut at CUT; later states never leak backwards.
    def test_columns_are_truncated_at_cut(self):
        cut = "2026-12-15T14:45:00Z"
        def pr(n, created, merged=None, closed=None, state="open"):
            return {"number": n, "created_at": created, "merged_at": merged, "closed_at": closed, "state": state}
        pulls = [pr(1401, "2026-12-15T12:45:00Z", "2026-12-15T14:47:58Z", "2026-12-15T14:47:58Z", "closed"),
                 pr(1409, "2026-12-15T14:52:24Z"), pr(1410, "2026-12-15T15:00:00Z")]
        go = {"id": 9, "created_at": "2026-12-15T14:44:00Z", "body": "GO `abc1234`｜GPT 主聊天｜复核",
              "user": {"login": "owner"}, "issue_url": "https://api.github.com/repos/o/r/issues/1401"}
        out = self.run_measure([go], pulls, cut=cut)["prs"]
        self.assertEqual(out["merged_in_window"], 0)
        self.assertIsNone(out["last_go_to_merge_h_p50"])
        self.assertEqual(out["open_at_cut"], 1)
        self.assertGreaterEqual(out["open_age_h_max"], 0)
        # a PR created exactly at CUT is outside the window, and adding later data changes nothing
        later = pulls + [pr(1411, cut)]
        late_comment = dict(go, id=10, created_at="2026-12-15T15:30:00Z")
        self.assertEqual(self.run_measure([go, late_comment], later, cut=cut)["prs"], out)

    # #1409/7739730231 case 1: a body edited at or after CUT is unknown as of CUT and is never used.
    def test_body_edited_at_or_after_cut_is_not_used(self):
        cut = "2026-12-15T14:45:00Z"
        for edited_at in (cut, "2026-12-15T14:50:00Z"):
            ask = dict(comment(1, 0, "Claude 主聊天｜请 Main 复核"), created_at="2026-12-15T14:00:00Z", updated_at=edited_at)
            other = dict(comment(2, 0, "Main（Codex）｜另一件事"), created_at="2026-12-15T14:05:00Z", updated_at="2026-12-15T14:05:00Z")
            out = self.run_measure([ask, other], cut=cut)
            self.assertEqual(out["handoffs"]["distinct_asks"], 0)
            self.assertIsNone(out["handoffs"]["answer_h_p50"])
            self.assertEqual(out["comments_body_unknown_at_cut"], 1)
            self.assertEqual(out["volume_by_seat"].get("正文未知"), 1)

    # #1409/7739730231 case 2: a run counts as finished only when completed with a conclusion before CUT.
    def test_in_progress_run_is_not_finished(self):
        run = {"created_at": "2026-12-15T11:00:00Z", "run_started_at": "2026-12-15T11:01:00Z",
               "updated_at": "2026-12-15T11:02:00Z", "status": "in_progress", "conclusion": None,
               "head_sha": "a" * 40, "name": "ci", "event": "pull_request"}
        ci = self.run_measure([], runs=[run])["ci"]
        self.assertEqual((ci["by_conclusion_finished"], ci["wall_minutes_sum_finished"], ci["pending_or_unknown_at_cut"]), ({}, 0, 1))
        self.assertIsNone(ci["cancelled_share"])

    # #1409/7739730231 case 3: a label that is not a known label stops the signature search.
    def test_addressee_after_unknown_label_does_not_sign(self):
        c = comment(7, 0, "交接｜请 GPT 深审核对")
        self.assertEqual(R.seat_of(c), "未识别")
        self.assertEqual(R.seat_of(comment(8, 0, "NO-GO `abc1234`｜GPT 主聊天｜复核")), "GPT主聊天")
        self.assertEqual(R.seat_of(comment(9, 0, "交叉期，不是施工令｜Claude 主聊天（Anthropic）｜x")), "Claude主聊天")


if __name__ == "__main__":
    unittest.main()
