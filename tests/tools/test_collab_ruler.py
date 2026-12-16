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


    # #1409/7740225875: a body edited inside the window is provable only from its edit time; an ask, a
    # signature or a GO added at 14:10 must not be back-dated to 14:00. Unedited controls still count.
    def at(self, i, created, body, updated=None, thread=1):
        return dict(comment(i, 0, body, thread=thread), created_at=created, updated_at=updated or created)

    def test_ask_added_by_edit_is_not_backfilled(self):
        cut = "2026-12-15T14:45:00Z"
        ask = self.at(1, "2026-12-15T14:00:00Z", "Claude 主聊天｜收到。请 Main 复核", "2026-12-15T14:10:00Z")
        other = self.at(2, "2026-12-15T14:05:00Z", "Main（Codex）｜另一件事")
        h = self.run_measure([ask, other], cut=cut)["handoffs"]
        self.assertEqual(h["answered_in_thread"], 0)
        self.assertIsNone(h["answer_h_p50"])
        self.assertIsNone(h["answered_within_1h_share"])
        self.assertEqual((h["timing_unknown"], h["never_answered_in_thread"], h["distinct_asks"]), (1, 0, 1))
        # control: the same ask unedited at 14:00 and a 14:05 reply is still answered in 0.08 h
        h = self.run_measure([self.at(1, "2026-12-15T14:00:00Z", "Claude 主聊天｜收到。请 Main 复核"), other], cut=cut)["handoffs"]
        self.assertEqual((h["answered_in_thread"], h["answer_h_p50"], h["answered_within_1h_share"]), (1, 0.08, 1.0))

    def test_reply_signed_by_edit_has_no_definite_latency(self):
        cut = "2026-12-15T14:45:00Z"
        ask = self.at(1, "2026-12-15T14:00:00Z", "Claude 主聊天｜请 Main 复核")
        reply = self.at(2, "2026-12-15T14:05:00Z", "Main（Codex）｜已复核", "2026-12-15T14:20:00Z")
        h = self.run_measure([ask, reply], cut=cut)["handoffs"]
        self.assertEqual((h["answered_in_thread"], h["timing_unknown"]), (0, 1))
        self.assertIsNone(h["answer_h_p50"])

    def test_go_added_by_edit_is_not_counted_before_merge(self):
        cut = "2026-12-15T14:45:00Z"
        pr = {"number": 7, "created_at": "2026-12-15T13:00:00Z", "merged_at": "2026-12-15T14:05:00Z",
              "closed_at": "2026-12-15T14:05:00Z", "state": "closed"}
        body = "GO `" + "a" * 40 + "`｜GPT 主聊天｜通过"
        out = self.run_measure([self.at(1, "2026-12-15T14:00:00Z", body, "2026-12-15T14:10:00Z", thread=7)], [pr], cut=cut)["prs"]
        self.assertIsNone(out["last_go_to_merge_h_p50"])
        self.assertIsNone(out["open_to_first_verdict_h_p50"])
        self.assertEqual((out["last_go_timing_unknown"], out["first_verdict_timing_unknown"]), (1, 1))
        # control: an unedited 14:00 GO before the 14:05 merge is still 0.08 h
        out = self.run_measure([self.at(1, "2026-12-15T14:00:00Z", body, thread=7)], [pr], cut=cut)["prs"]
        self.assertEqual((out["last_go_to_merge_h_p50"], out["last_go_timing_unknown"]), (0.08, 0))


    # #1409/7757553449 follow-up: an edited body may have stood anywhere in [created, last edit].
    def test_reping_does_not_absorb_an_edited_earlier_ask(self):
        cut = "2026-12-15T14:45:00Z"
        reply = self.at(3, "2026-12-15T14:15:00Z", "Main（Codex）｜已复核")
        again = self.at(2, "2026-12-15T14:05:00Z", "Claude 主聊天｜请 Main 复核")
        first = self.at(1, "2026-12-15T14:00:00Z", "Claude 主聊天｜请 Main 复核", "2026-12-15T14:10:00Z")
        h = self.run_measure([first, again, reply], cut=cut)["handoffs"]
        self.assertEqual((h["answered_in_thread"], h["timing_unknown"]), (0, 1))  # 0.25 h or 0.17 h
        self.assertIsNone(h["answer_h_p50"])
        # control: an ordinary unedited re-ping is still measured from the first ask
        plain = self.at(1, "2026-12-15T14:00:00Z", "Claude 主聊天｜请 Main 复核")
        h = self.run_measure([plain, again, reply], cut=cut)["handoffs"]
        self.assertEqual((h["answered_in_thread"], h["reping_before_answer"], h["answer_h_p50"], h["timing_unknown"]), (1, 1, 0.25, 0))

    def test_edited_go_spanning_merge_leaves_last_go_unknown(self):
        cut = "2026-12-15T14:45:00Z"
        pr = {"number": 7, "created_at": "2026-12-15T13:00:00Z", "merged_at": "2026-12-15T14:05:00Z",
              "closed_at": "2026-12-15T14:05:00Z", "state": "closed"}
        body = "GO `" + "a" * 40 + "`｜GPT 主聊天｜通过"
        edited = self.at(1, "2026-12-15T14:00:00Z", body, "2026-12-15T14:10:00Z", thread=7)
        plain = self.at(2, "2026-12-15T14:03:00Z", body, thread=7)
        out = self.run_measure([edited, plain], [pr], cut=cut)["prs"]
        self.assertIsNone(out["last_go_to_merge_h_p50"])  # the edited one may have read GO at 14:04
        self.assertEqual(out["last_go_timing_unknown"], 1)
        # control: without the edited comment the unedited 14:03 GO is the last GO, 0.03 h
        out = self.run_measure([plain], [pr], cut=cut)["prs"]
        self.assertEqual((out["last_go_to_merge_h_p50"], out["last_go_timing_unknown"]), (0.03, 0))


if __name__ == "__main__":
    unittest.main()
