import json
import subprocess
import sys
import unittest

from tools.reshape import task_metrics as metrics

A = "2026-01-01T00:00Z"
B = "2026-01-01T01:00Z"
C = "2026-01-01T02:00Z"
D = "2026-01-01T03:00Z"
E = "2026-01-01T04:00Z"
JST = "2026-01-01T10:00+09:00"
TASK = dict(task_id="a", entered_at=B, status="completed", human_intervention=False)
DATA = dict(window=[B, D], coverage=[A, E], receipts=[TASK],
            tasks_complete=True, downtime=[])


def rate(*rows):
    return metrics.report(dict(DATA, receipts=list(rows)))["unattended_rate"]


class TaskMetricsTest(unittest.TestCase):
    def test_empty_and_boundaries(self):
        self.assertEqual(rate(), "UNKNOWN")
        self.assertEqual(rate(dict(TASK, entered_at=D)), "UNKNOWN")
        self.assertEqual(rate(TASK, dict(TASK, task_id="b", entered_at=A)), 1)
        self.assertEqual(rate(dict(TASK, status="failed")), 0)

    def test_checkpoint_replay(self):
        first = [TASK, dict(TASK, task_id="b", human_intervention=True)]
        rest = [dict(TASK, task_id="c", status="unfinished"),
                dict(TASK, task_id="d", status="failed")]
        replay = first + rest + [dict(TASK, entered_at=JST)] + rest
        self.assertEqual(rate(*replay), 0.25)
        self.assertEqual(rate(*reversed(replay)), 0.25)

    def test_missing_or_conflicting_evidence(self):
        for key in TASK:
            row = TASK.copy()
            del row[key]
            self.assertEqual(rate(TASK, row), "UNKNOWN")
        for row in (dict(TASK, entered_at=D), dict(TASK, status="failed"),
                    dict(TASK, human_intervention=True)):
            self.assertEqual(rate(TASK, row), "UNKNOWN")
        for change in (dict(status="other"), dict(human_intervention=0),
                       dict(entered_at=B[:-1]), dict(task_id=" ")):
            self.assertEqual(rate(dict(TASK, **change)), "UNKNOWN")
        for key in ("tasks_complete", "receipts"):
            data = DATA.copy()
            del data[key]
            self.assertEqual(metrics.report(data)["unattended_rate"], "UNKNOWN")

    def test_coverage(self):
        for span in (None, [C, D], [A, C], [A, E[:-1]]):
            result = metrics.report(dict(DATA, coverage=span))
            self.assertEqual(result, dict(unattended_rate="UNKNOWN", downtime_hours="UNKNOWN"))

    def test_union(self):
        mid = "2026-01-01T01:30Z"
        rows = [[C, E], [A, mid], [JST, mid], [D, E], [A, B]]
        for spans, hours in (([], 0), (rows * 2, 1.5), (rows + [[mid, D]], 2)):
            result = metrics.report(dict(DATA, downtime=spans))
            self.assertEqual(result["downtime_hours"], hours)

    def test_bad_intervals(self):
        for spans in (None, [[B]], [[C, B]], [[A, B[:-1]]]):
            result = metrics.report(dict(DATA, downtime=spans))
            self.assertEqual(result, dict(unattended_rate=1, downtime_hours="UNKNOWN"))

    def test_cli(self):
        output = subprocess.check_output(
            [sys.executable, "-B", metrics.__file__], input=json.dumps(DATA), text=True
        )
        self.assertEqual(json.loads(output), dict(unattended_rate=1, downtime_hours=0))
