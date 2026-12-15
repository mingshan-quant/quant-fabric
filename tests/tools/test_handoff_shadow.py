"""Counterexamples for offline #1408. No external API, clock or permissions."""
from copy import deepcopy
from itertools import product
from pathlib import Path
import runpy
import unittest


ROOT = Path(__file__).resolve().parents[2]
MOD = runpy.run_path(str(ROOT / "tools/loop/handoff_shadow.py"))
project = MOD["project"]
report = MOD["report"]
match = MOD["match"]


def post(key, second, body):
    stamp = f"2026-12-15T14:44:{second:02d}Z"
    return dict(id=key, created_at=stamp, updated_at=stamp, body=body)


def fixture():
    tasks = []
    for key, skill in (("a", "general"), ("b", "rare")):
        binding = dict(base="b1", head="h1", input="i", epoch="4",
                       consumer="test", object=key, rule="r1")
        tasks.append(dict(id=key, phase="review", author_family="openai", author="builder",
                          ready_at=2, owner=None, urgent=False, status="ready",
                          prior_effect="absent", binding=binding, current=binding.copy(),
                          skill=skill, preferred="s1", allowed=["s1", "s2"]))
    seats = [dict(id=s, family="anthropic", independent=True, blind_for=["a", "b"],
                  skills=skills, valid_until=20, idle=True)
             for s, skills in (("s1", ["general", "rare"]), ("s2", ["general"]))]
    return dict(tasks=tasks, seats=seats, expected=["a", "b"], now=5, complete=True)


class ProjectionTests(unittest.TestCase):
    def test_source_order_duplicate_and_missing_last(self):
        one = post(1, 1, "**Cloud Claude claude/x " + "a" * 40)
        two = post(2, 2, "Main｜[one](#issuecomment-1)")
        three = post(3, 3, "Cloud Claude claude/y " + "b" * 40)
        rows = project([one, two, three])
        self.assertEqual(rows, project([three, one, two, three]))
        result = report(rows)
        self.assertEqual(result["strict"]["observed"]["links"], {1: (2, 1)})
        self.assertEqual(result["strict"]["model"]["four"]["pending"], [3])
        with self.assertRaises(ValueError):
            report(rows[:-1], result["sha256"])
        with self.assertRaises(ValueError):
            project([three, dict(three, body="revised")])
        with self.assertRaises(ValueError):
            report(rows + [rows[-1]])

    def test_no_ambiguous_receipt(self):
        for links in ([True], [1, 1], [3]):
            with self.assertRaises(ValueError):
                report([[1, 2, "b", []], [2, 5, "m", links]])
        first = post(1, 2, "claude/x " + "a" * 40)
        with self.assertRaises(ValueError):
            project([first, dict(first, body="claude/y " + "b" * 40)])
        same = report(project([first, post(2, 2, "Main #issuecomment-1")]))
        self.assertEqual(same["strict"]["observed"]["links"], {})

    def test_empty_does_not_prove_success(self):
        r = report([])
        self.assertFalse(r["promote"])
        self.assertIsNone(r["strict"]["observed"]["lag"]["median_s"])

    def test_edit_after_cutoff_and_empty_to_ready_boundary(self):
        with self.assertRaises(ValueError):
            project([dict(post(1, 1, "text"), updated_at="2026-12-15T14:45:00Z")])
        signals = [[1, 2, "b", []], [2, 3, "m", []], [3, 4, "b", []]]
        result = report(signals)["strict"]["model"]["four"]
        self.assertEqual((result["durable_edge"], result["pending"]), (2, [3]))
        signals[1][2], signals[2][2] = "b", "m"
        result = report(signals)["strict"]["model"]["four"]
        self.assertEqual((result["durable_edge"], result["pending"]), (1, []))

    def test_capacity_does_not_merge_evidence(self):
        rows = [[i, i, "b", []] for i in range(1, 6)] + [[6, 20, "m", [3]]]
        r = report(rows)["strict"]
        self.assertEqual(r["observed"]["lag"]["n"], 1)
        self.assertEqual(r["model"]["four"]["pending"], [5])
        self.assertEqual(r["model"]["four"]["wait"]["n"], 4)
        self.assertEqual(r["model"]["all"]["batches"], 1)
        self.assertEqual(r["model"]["all"]["durable_edge"], 1)

    def test_no_filtering_short_hash_from_broad(self):
        data = [post(1, 1, "claude/a 1234567"), post(2, 2, "Main｜#issuecomment-1")]
        r = report(project(data))
        self.assertEqual(r["strict"]["observed"]["signals"], 0)
        self.assertEqual(r["broad"]["observed"]["lag"]["n"], 1)


class MatchTests(unittest.TestCase):
    def test_no_rekey_around_old_owner(self):
        s = fixture()
        for field in ("epoch", "head", "input"):
            s["tasks"][1] = dict(deepcopy(s["tasks"][0]), id="b")
            s["tasks"][0]["owner"] = "still_busy"
            s["tasks"][1]["owner"] = None
            s["tasks"][1]["binding"][field] = "v2"
            s["tasks"][1]["current"][field] = "v2"
            with self.assertRaises(ValueError):
                match(s)

    def test_author_must_be_identified(self):
        s = fixture()
        s["tasks"][0]["author"] = ["s1"]
        with self.assertRaises(ValueError):
            match(s)

    def test_capacity_counterexample(self):
        r = match(fixture())
        self.assertEqual(r["fixed"], {"a": "s1"})
        self.assertEqual(r["greedy"], {"a": "s1"})
        self.assertEqual(r["pool"], {"a": "s2", "b": "s1"})
        self.assertFalse(r["promote"])

    def test_no_stealing_or_repeating_uncertain_effects(self):
        for patch in (dict(owner="running", lease_expired=True), dict(status="in_progress"),
                      dict(prior_effect="unknown"), dict(prior_effect="done"),
                      dict(phase="write"), dict(phase="deploy"), dict(allowed=[]),
                      dict(author_family="unknown"), dict(ready_at=20)):
            s = fixture()
            s["tasks"][0].update(patch)
            self.assertNotIn("a", match(s)["pool"], patch)

    def test_change_head_base_input_or_writer(self):
        for field in fixture()["tasks"][0]["current"]:
            s = fixture()
            s["tasks"][0]["current"][field] = "changed"
            self.assertEqual(match(s)["eligibility"]["a"], "stale", field)

    def test_no_blind_or_eligible_seat(self):
        for patch in (dict(family="openai"), dict(blind_for=[]), dict(valid_until=5),
                      dict(independent=False), dict(idle=False), dict(skills=[])):
            s = fixture()
            s["seats"][0].update(patch)
            self.assertNotIn("b", match(s)["pool"], patch)

    def test_missing_task_duplicate_and_unknown_manifest(self):
        for expected in (["a"], ["a", "b", "c"], ["a", "a", "b"]):
            with self.assertRaises(ValueError):
                match(dict(fixture(), expected=expected))
        with self.assertRaises(ValueError):
            match(dict(fixture(), complete=False))

    def test_urgent_then_oldest(self):
        s = fixture()
        s["seats"][1]["idle"] = False
        s["tasks"][1]["ready_at"] = 1
        self.assertEqual(match(s)["pool"], {"b": "s1"})
        s["tasks"][0]["urgent"] = True
        self.assertEqual(match(s)["pool"], {"a": "s1"})

    def test_all_three_by_three_graphs_against_independent_oracle(self):
        s = fixture()
        s["tasks"].append(dict(deepcopy(s["tasks"][0]), id="c"))
        s["tasks"][2]["binding"]["object"] = "c"
        s["tasks"][2]["current"]["object"] = "c"
        s["expected"].append("c")
        s["seats"].append(dict(deepcopy(s["seats"][0]), id="s3"))
        for seat in s["seats"]:
            seat.update(blind_for=["a", "b", "c"], skills=["general", "rare"])
        for bits in product((0, 1), repeat=9):
            for i, task in enumerate(s["tasks"]):
                task["allowed"] = [f"s{j+1}" for j in range(3) if bits[i*3+j]]
            def feasible(mapping):
                used = [n for n in mapping if n]
                return len(used) == len(set(used)) and all(
                    not n or bits[3*i+n-1] for i, n in enumerate(mapping))
            oracle = max((sum(bool(n) for n in m), tuple(bool(n) for n in m))
                         for m in product(range(4), repeat=3) if feasible(m))
            proposed = match(s)["pool"]
            self.assertEqual(len(set(proposed.values())), len(proposed))
            self.assertTrue(all(proposed[t["id"]] in t["allowed"] for t in s["tasks"]
                                if t["id"] in proposed))
            self.assertEqual((len(proposed), tuple(k in proposed for k in "abc")), oracle)
