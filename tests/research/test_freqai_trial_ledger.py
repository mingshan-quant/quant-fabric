"""FreqAI journal trial counter: every attempt and failure, not only the last state (#1315 W7)."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "tools" / "freqai_trial_ledger.py").is_file())
sys.path.insert(0, str(_ROOT / "tools"))
import freqai_trial_ledger as L  # noqa: E402

DAY = "2026-12-11"


def at(hour, day=11):
    return "2026-12-%02dT%02d:00:00Z" % (day, hour)


class Journal:
    """Rows shaped exactly as freqai_research.append_trial writes them."""

    def __init__(self):
        self.lines, self.last = [], {}

    def add(self, name, result, *, cls=None, parent="auto", tamper=None):
        body = dict(classification=cls or ("FREQAI_EXPERIMENT_CORRECTION" if name in self.last
                                           else "FREQAI_EXPERIMENT"),
                    experiment_id=name, result=result)
        if parent == "auto":
            parent = self.last.get(name)
        if parent is not None:
            body["correction_of"] = parent
        body["record_id"] = L._digest(body)
        if tamper:
            tamper(body)
        self.last[name] = body["record_id"]
        self.lines.append(json.dumps(body, sort_keys=True, separators=(",", ":")).encode() + b"\n")
        return body

    def chain(self, name, *steps, **spec):
        for state, stamp_key, stamp in steps:
            result = dict(state=state)
            if stamp_key:
                result[stamp_key] = stamp
            if state == "READY":
                result.update(spec)
            self.add(name, result)

    def run(self, day=DAY):
        raw = b"".join(self.lines)
        return L.ledger(raw, hashlib.sha256(raw).hexdigest(), day)


JOINT_FAIL = (("READY", "registeredUTC", at(1)), ("RUNNING", "startedUTC", at(2)),
              ("FAILED", "completedUTC", at(3)), ("DECIDED", "atUTC", at(4)))
OFFLINE_OK = (("READY", None, None), ("RUNNING", "started_at", at(5)),
              ("RESULT", "completed_at", at(6)), ("DECIDED", "decided_at", at(7)))


class Counts(unittest.TestCase):
    def test_failure_followed_by_decision_still_counts(self):
        j = Journal()
        j.chain("joint", *JOINT_FAIL, question_key="k")
        out = j.run()
        self.assertEqual(out["window"], dict(registrations=1, attempts=1, failures=1, results=0, decisions=1))
        self.assertEqual(out["failure_view"], dict(last_state_failed=0, any_attempt_failed=1, failed_then_decided=1))
        self.assertEqual(out["window_by_backend"]["JOINT_ONCE"]["FAILED"], 1)
        self.assertEqual(out["status"], "COUNTED")

    def test_backends_open_attempts_other_rows_and_undated(self):
        j = Journal()
        j.chain("ok", *OFFLINE_OK, kind="OFFLINE_EVALUATE_BATCH_V1", spec=dict(backend="NATIVE_RULE_BACKTEST"))
        j.chain("open", ("READY", None, None), ("RUNNING", "started_at", at(8)),
                kind="OFFLINE_EVALUATE_BATCH_V1", spec=dict(backend="NATIVE_FREQAI_BACKTEST"))
        j.lines.append(b'{"classification":"RESEARCH_PACKAGE","x":1}\n')
        out = j.run()
        self.assertEqual(out["window"], dict(registrations=0, attempts=2, failures=0, results=1, decisions=1))
        self.assertEqual(out["undated"]["READY"], 2)
        self.assertEqual(out["all_time"]["READY"], 2)
        self.assertEqual(sorted(out["window_by_backend"]), ["NATIVE_FREQAI_BACKTEST", "NATIVE_RULE_BACKTEST"])
        self.assertEqual(out["other_classifications"], {"RESEARCH_PACKAGE": 1})
        self.assertEqual(out["experiments"], 2)

    def test_day_is_utc_of_each_event(self):
        j = Journal()
        j.chain("joint", ("READY", "registeredUTC", "2026-12-11T08:59:59+09:00"),
                ("RUNNING", "startedUTC", "2026-12-11T09:00:00+09:00"),
                ("FAILED", "completedUTC", at(0, day=12)), ("DECIDED", "atUTC", at(1, day=12)))
        self.assertEqual(j.run()["window"], dict(registrations=0, attempts=1, failures=0, results=0, decisions=0))
        self.assertEqual(j.run("2026-12-12")["window"]["failures"], 1)

    def test_naive_or_bad_stamp_is_undated_not_dropped(self):
        j = Journal()
        j.chain("joint", ("READY", "registeredUTC", "2026-12-11T01:00:00"), ("RUNNING", "startedUTC", "soon"))
        out = j.run()
        self.assertEqual((out["undated"]["READY"], out["undated"]["RUNNING"]), (1, 1))
        self.assertEqual(out["window"]["attempts"], 0)


class Breaks(unittest.TestCase):
    def broken(self, j):
        out = j.run()
        self.assertEqual(out["status"], "UNKNOWN")
        return out

    def test_tampered_record_stops_the_chain(self):
        j = Journal()
        j.chain("joint", *JOINT_FAIL[:2])
        j.add("joint", dict(state="FAILED", completedUTC=at(3)),
              tamper=lambda b: b["result"].__setitem__("state", "RESULT"))
        j.add("joint", dict(state="DECIDED", atUTC=at(4)))
        out = self.broken(j)
        self.assertEqual(out["unknown_chains"], [dict(experiment_id="joint", line=3, reason="record_id",
                                                      counted_before_break=2, rows_after_break=1)])
        self.assertEqual(out["window"]["decisions"], 0)

    def test_wrong_parent_classification_and_order(self):
        j = Journal()
        j.chain("a", ("READY", None, None))
        j.add("a", dict(state="RUNNING", started_at=at(1)), parent="0" * 64)
        j.chain("b", ("READY", None, None))
        j.add("b", dict(state="RUNNING", started_at=at(1)), cls="FREQAI_EXPERIMENT")
        j.chain("c", ("READY", None, None))
        j.add("c", dict(state="RESULT", completed_at=at(1)))
        j.chain("d", *OFFLINE_OK)
        j.add("d", dict(state="RUNNING", started_at=at(9)))
        j.add("e", dict(state="RUNNING", started_at=at(1)))
        out = self.broken(j)
        self.assertEqual({u["experiment_id"]: u["reason"] for u in out["unknown_chains"]},
                         dict(a="parent", b="classification", c="transition:READY->RESULT",
                              d="transition:DECIDED->RUNNING", e="transition:None->RUNNING"))

    def test_unparsable_rows_are_listed(self):
        j = Journal()
        j.chain("ok", *OFFLINE_OK)
        j.lines += [b'{"a":NaN}\n', b'{"a":1,"a":2}\n', b'[1]\n', b'{"classification":"FREQAI_EXPERIMENT"}\n']
        out = self.broken(j)
        self.assertEqual([r["line"] for r in out["unparsed_rows"]], [5, 6, 7, 8])
        self.assertEqual(out["window"]["decisions"], 1)

    def test_input_identity(self):
        j = Journal()
        j.chain("ok", *OFFLINE_OK)
        raw = b"".join(j.lines)
        with self.assertRaisesRegex(ValueError, "sha256"):
            L.ledger(raw, "0" * 64, DAY)
        with self.assertRaisesRegex(ValueError, "partial_tail"):
            L.ledger(raw[:-1], hashlib.sha256(raw[:-1]).hexdigest(), DAY)
        with self.assertRaises(ValueError):
            L.ledger(raw, hashlib.sha256(raw).hexdigest(), "12/11")


def _real_writer():
    for rel in (("producer", "core/producer"), ("qf/research",)):
        if all((_ROOT / d).is_dir() for d in rel) and (_ROOT / rel[0] / "freqai_research.py").is_file():
            sys.path[:0] = [str(_ROOT / d) for d in rel]
            import freqai_research
            return freqai_research
    raise FileNotFoundError("freqai_research.py")


class RealWriter(unittest.TestCase):
    def test_journal_written_by_append_trial(self):
        F = _real_writer()
        with tempfile.TemporaryDirectory() as root:
            rid = F.append_trial(root, "joint", dict(state="READY", question_key="k", registeredUTC=at(1)))["record_id"]
            for value in (dict(state="RUNNING", startedUTC=at(2)), dict(state="FAILED", completedUTC=at(3)),
                          dict(state="DECIDED", atUTC=at(4), parent_result=None)):
                rid = F.append_trial(root, "joint", value, correction_of=rid)["record_id"]
            raw = (Path(root) / "records/qfthin_research.jsonl").read_bytes()
        out = L.ledger(raw, hashlib.sha256(raw).hexdigest(), DAY)
        self.assertEqual(out["status"], "COUNTED")
        self.assertEqual(out["failure_view"], dict(last_state_failed=0, any_attempt_failed=1, failed_then_decided=1))


if __name__ == "__main__":
    unittest.main()
