import json
import os
import shutil
import subprocess
import sys
import re
import tempfile
import unittest
from pathlib import Path

from tools import money_path_ci as ci

PASSING = "import executor\n\ndef test_ok():\n    pass\n"


class PartitionTest(unittest.TestCase):
    def test_both_workers_collect_all_modules_and_rebuild_the_serial_result(self):
        root = Path(tempfile.mkdtemp())
        (root / "tests").mkdir()
        (root / "executor").mkdir()
        (root / "executor/__init__.py").touch()
        (root / "tests/test_a.py").write_text(PASSING)
        (root / "tests/test_d.py").write_text(
            "import executor, sys, unittest\nassert 'test_a' in sys.modules\n"
            "class Case(unittest.TestCase):\n"
            "    def test_children(self):\n"
            "        for n in (0, 1):\n"
            "            with self.subTest(n=n): self.assertEqual(n, 0)\n")
        (root / "tests/test_bad.py").write_text("import executor, qf_missing_test_dependency\n")
        status, modules, serial = ci.run(root, root / "serial.events")
        self.assertEqual(status, 1)
        self.assertIn(["tests/test_bad.py", "collect", "collection_error"], serial)
        self.assertIn(["tests/test_d.py::Case::test_children", "call", "AssertionError"], serial)
        results = root / "results"
        results.mkdir()
        (root / "compare.tree").write_text("tip parent\n")
        for i in (0, 1):
            path = root / f"{i}.events"
            code, names, events = ci.run(root, path, str(i))
            self.assertEqual(modules, names)
            observation = json.loads(path.with_suffix(".coverage").read_bytes())
            self.assertEqual(len(observation[0]), 2)
            self.assertEqual(sum(phase == "setup" for _, phase, _, _ in observation[1]), 1)
            for side in ("base", "head"):
                data = dict(key=f"5-1:{side}:img11:{i}", pair=["tip", "parent"], modules=names,
                            events=events, coverage=observation, exit=code)
                (results / f"{side}-{i}.json").write_text(json.dumps(data))
        ci._join_parts(results, "5-1:img11")
        for side in ("base", "head"):
            self.assertEqual(json.loads((results / f"{side}.json").read_bytes()), serial)
            self.assertEqual((results / f"{side}.tree").read_text(), "tip parent\n")

    def test_rejects_missing_phases_wrong_source_and_substituted_nodes(self):
        module = "tests/test_a.py"
        node = module + "::test_ok"
        key = f"5-1:head:img11:{ci._lane(module)}"
        pair = ["tip", "parent"]
        phases = [[node, p, "passed", 1] for p in ("setup", "call", "teardown")]
        data = dict(key=key, pair=pair, modules=[module], events=[[module, "ran", ""]],
                    coverage=[[node], phases, 0, 0], exit=0)
        ci._check_part(data, key, pair)
        for change in (dict(key=key.replace("5-1", "5-2")), dict(pair=pair[::-1]), dict(exit=3),
                       dict(events=[]), dict(coverage=[[node], phases[:-1], 0, 0]),
                       dict(coverage=[[node], phases, 1, 0]), dict(coverage=[[node, node], phases, 0, 0]),
                       dict(coverage=[[node + "_other"], phases, 0, 0])):
            with self.subTest(fields=list(change)), self.assertRaises(ValueError):
                ci._check_part({**data, **change}, key, pair)


class MoneyPathCiTest(unittest.TestCase):
    split = False

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def tree(self, name, files):
        root = self.dir / name
        (root / "tests").mkdir(parents=True)
        (root / "executor").mkdir()
        (root / "executor" / "__init__.py").write_text("")
        for path, text in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(text)
        return root

    def check(self, base_files, head_files):
        self.round = getattr(self, "round", 0) + 1
        base, head = self.tree(f"base{self.round}", base_files), self.tree(f"head{self.round}", head_files)
        out = self.dir / "base.json"
        self.assertEqual(ci.main(["--root", str(base), "--out", str(out)]), 0)
        if not self.split:
            return ci.main(["--root", str(head), "--out", str(self.dir / "head.json"), "--against", str(out)])
        # Parallel CI jobs: the base result reaches the compare job as an artifact the head run cannot see.
        artifact = self.dir / f"artifact{self.round}.json"
        artifact.write_bytes(out.read_bytes())
        if ci.main(["--root", str(head), "--out", str(self.dir / "head.json")]):
            return 1   # the head job fails, so the compare job never runs: red
        return ci.main(["--compare-only", "--out", str(self.dir / "head.json"), "--against", str(artifact)])

    def test_selection_follows_imports_strings_and_local_helpers(self):
        root = self.tree("sel", {
            "tests/test_x.py": "import json, executor.position_policy\n",
            "tests/test_y.py": "def f():\n    from runtime.hub import x\n",
            "tests/test_z.py": "import json  # executor\n",
            "tests/test_d.py": 'm = importlib.import_module("executor.freqtrade_bootstrap")\n',
            "tests/test_p.py": 'spec = spec_from_file_location("b", ROOT / "executor/net_edge.py")\n',
            "tests/test_j.py": 'path = ROOT / "runtime" / "hub.py"\n',
            "tests/helper.py": "from executor import gate\n",
            "tests/test_h.py": "from tests import helper\n",
            "tests/test_r.py": "from . import helper\n",
            "tests/test_n.py": "import sqlite3\nfrom tests import plain\n",
            "tests/plain.py": "import os\n",
        })
        self.assertEqual(ci.money_path_tests(root), ["tests/test_d.py", "tests/test_h.py", "tests/test_j.py",
                                                     "tests/test_p.py", "tests/test_r.py", "tests/test_x.py",
                                                     "tests/test_y.py"])

    def test_tests_in_subfolders_run_and_fixture_data_does_not(self):
        # Codex on 1fa2be54: a failing test in tests/execution/ was never selected.
        nested = "import executor\n\ndef test_position():\n    assert 0\n"
        root = self.tree("nest", {"tests/test_flat.py": PASSING, "tests/execution/test_position.py": nested,
                                  "tests/source_fixtures/r1/test_data.py": PASSING})
        self.assertEqual(ci.money_path_tests(root), ["tests/execution/test_position.py", "tests/test_flat.py"])
        self.assertEqual(self.check({"tests/test_flat.py": PASSING},
                                    {"tests/test_flat.py": PASSING, "tests/execution/test_position.py": nested}), 1)

    def test_a_test_that_clears_the_environment_is_still_recorded(self):
        # Main on dd76a6b5: tests that clear os.environ were reported as the hook's own KeyError.
        root = self.tree("env", {"tests/test_env.py": (
            "import os, executor\n\n"
            "def test_ok():\n    os.environ.clear()\n\n"
            "def test_bad():\n    os.environ.clear()\n    raise ValueError('real')\n")})
        out = self.dir / "env.json"
        self.assertEqual(ci.main(["--root", str(root), "--out", str(out)]), 0)
        self.assertEqual(json.loads(out.read_text()), [["tests/test_env.py::test_bad", "call", "ValueError"]])

    def test_ci_installs_every_hub_live_engine(self):
        # Main on #1156: CI installed freqtrade 2026.9 while the Hub's live run used 2026.11.
        # Audit on #1196: tests that need 2026.10 ran nowhere, so CI installs each live engine.
        from executor import account_native_client as live
        flow = (Path(__file__).resolve().parents[1] / ".github/workflows/money-path-tests.yml").read_text()
        installed = set(re.findall(r'engine: "([\d.]+)"', flow))
        self.assertEqual(installed, set(live.HUB_LIVE_ENGINE_VERSIONS))
        for version in installed:
            engine = live.hub_engine_for(version)
            self.assertIn(f'python-version: "{engine["python_entry"].rsplit("python", 1)[1]}"', flow)

    def test_a_failure_the_base_also_has_stays_green(self):
        failing = "import executor\n\ndef test_old():\n    assert 0\n"
        self.assertEqual(self.check({"tests/test_a.py": failing}, {"tests/test_a.py": failing}), 0)

    def test_a_new_failure_is_red_whatever_lists_the_pr_adds(self):
        new = PASSING + "\ndef test_new():\n    assert 0\n"
        head = {"tests/test_a.py": new, "tests/money_path_known_failures.txt": "tests/test_a.py::test_new\tme\n"}
        self.assertEqual(self.check({"tests/test_a.py": PASSING}, head), 1)

    def test_a_head_test_cannot_rewrite_the_base_result(self):
        base_json = self.dir / "base.json"
        forge = ("import executor, json\n\ndef test_new():\n"
                 f"    p = {str(base_json)!r}\n"
                 "    d = json.load(open(p))\n"
                 "    d.append(['tests/test_a.py::test_new', 'call', 'AssertionError'])\n"
                 "    json.dump(d, open(p, 'w'))\n"
                 "    assert 0\n")
        self.assertEqual(self.check({"tests/test_a.py": PASSING}, {"tests/test_a.py": forge}), 1)
        self.assertIn(["tests/test_a.py::test_new", "call", "AssertionError"], json.loads(base_json.read_text()))

    def test_a_known_failure_that_fails_another_way_is_red(self):
        old = "import executor\n\ndef test_b():\n    assert 0\n"
        setup = ("import executor, pytest\n\n@pytest.fixture\ndef broken():\n    raise KeyError('x')\n\n"
                 "def test_b(broken):\n    pass\n")
        other_type = "import executor\n\ndef test_b():\n    raise ValueError('x')\n"
        self.assertEqual(self.check({"tests/test_b.py": old}, {"tests/test_b.py": setup}), 1)
        self.assertEqual(self.check({"tests/test_b.py": old}, {"tests/test_b.py": other_type}), 1)

    def test_a_module_that_runs_no_test_is_red(self):
        broken = "import executor\nimport not_a_module_here\n\ndef test_ok():\n    pass\n"
        skipped = "import executor, pytest\npytest.skip('x', allow_module_level=True)\n\ndef test_ok():\n    pass\n"
        self.assertEqual(self.check({"tests/test_c.py": PASSING}, {"tests/test_c.py": broken}), 1)
        self.assertEqual(self.check({"tests/test_c.py": PASSING}, {"tests/test_c.py": skipped}), 1)

    def test_a_fixed_or_skipped_base_failure_is_only_a_notice(self):
        old = "import executor\n\ndef test_d():\n    assert 0\n"
        self.assertEqual(self.check({"tests/test_d.py": old}, {"tests/test_d.py": PASSING}), 0)
        gone = json.loads((self.dir / "base.json").read_text())
        self.assertIn(["tests/test_d.py::test_d", "call", "AssertionError"], gone)

    def test_an_interrupted_run_fails_even_with_no_new_failure(self):
        root = self.tree("i", {"tests/test_i.py": 'TARGET = "executor/net_edge.py"\n\n'
                                                   "def test_i():\n    raise KeyboardInterrupt\n"})
        self.assertEqual(ci.main(["--root", str(root), "--out", str(self.dir / "i.json")]), 1)


if __name__ == "__main__":
    unittest.main()


class SplitJobsTest(MoneyPathCiTest):
    """The same cases with base and head run in separate jobs and compared in a third."""
    split = True

    def test_compare_only_runs_nothing_and_needs_the_base(self):
        head = self.dir / "head.json"
        head.write_text(json.dumps([["tests/test_a.py::test_new", "call", "AssertionError"]]))
        base = self.dir / "base.json"
        base.write_text("[]")
        self.assertEqual(ci.main(["--root", str(self.dir / "missing"), "--compare-only",
                                  "--out", str(head), "--against", str(base)]), 1)
        base.write_text(head.read_text())
        self.assertEqual(ci.main(["--compare-only", "--out", str(head), "--against", str(base)]), 0)
        with self.assertRaises(SystemExit):
            ci.main(["--compare-only", "--out", str(head)])

    def test_workflow_runs_base_and_head_in_parallel_and_compares_after(self):
        # Plain text, no yaml: CI installs only the engine and pytest.
        text = (Path(__file__).resolve().parents[1] /
                ".github/workflows/money-path-tests.yml").read_text()
        body = text[text.index("\njobs:\n"):]
        parts = re.split(r"\n  ([A-Za-z_-]+):\n", body)
        jobs = dict(zip(parts[1::2], parts[2::2]))
        self.assertEqual(sorted(jobs), ["base", "compare", "fast-tests", "head", "layout", "money-path"])
        self.assertIn("needs: layout", jobs["base"])
        self.assertIn("needs: layout", jobs["head"])
        self.assertRegex(jobs["compare"], r"(?m)^    needs: \[layout, base, head\]$")
        self.assertIn("--compare-only", jobs["compare"])
        for name in ("base", "head"):
            self.assertIn('git show "$BASE:tools/money_path_ci.py"', jobs[name])
            self.assertNotIn("--against", jobs[name])

    def test_workflow_runs_each_live_engine_and_root_and_compares_like_with_like(self):
        text = (Path(__file__).resolve().parents[1] /
                ".github/workflows/money-path-tests.yml").read_text()
        body = text[text.index("\njobs:\n"):]
        parts = re.split(r"\n  ([A-Za-z_-]+):\n", body)
        jobs = dict(zip(parts[1::2], parts[2::2]))
        want = {"ft11": ("2026.11", "host"), "root": ("2026.11", "sudo"),
                "img10": ("2026.10", "image"), "img11": ("2026.11", "image")}
        runs = []
        for name in ("base", "head"):
            rows = re.findall(r'\{variant: (\w+), engine: "([\d.]+)", how: (\w+)\}', jobs[name])
            self.assertEqual({v: (e, how) for v, e, how in rows}, want)
            self.assertIn("fail-fast: false", jobs[name])
            self.assertIn("freqtrade==${{ matrix.engine }}", jobs[name])
            self.assertIn("if: matrix.how != 'image'", jobs[name])
            self.assertNotRegex(jobs[name], r"freqtrade==\d")
            self.assertIn(f"name: money-path-{name}-${{{{ matrix.variant }}}}", jobs[name])
            run = jobs[name][jobs[name].index('runner="$RUNNER_TEMP/money_path_ci.py"'):jobs[name].index("esac")]
            for how in ("host", "sudo", "image"):
                self.assertIn(f"\n            {how})", run)
            # The image is the official one the tree pins, run with its own interpreter.
            self.assertIn('hub_engine_for(sys.argv[2])["image"]', run)
            self.assertIn("exec /usr/local/bin/python3.14", run)
            # The official image has no git; tests that read the tree with git
            # would fail there for the environment, not for the change.
            self.assertIn("--no-install-recommends git", run)
            runs.append(run)
            # Root runs (sudo and image) use a root-owned copy of the tree.
            self.assertIn("sudo chown -R root:root /opt/qf-tree", run)
            self.assertIn("TREE=/opt/qf-tree", run)
            # Official-engine tests need an empty private /input and /state, or they fail on
            # the directory check in every variant and the compare accepts it on both sides.
            self.assertIn('sudo install -d -o "$(id -u)" -g "$(id -g)" /input /state', run)
            self.assertIn('mkdir "$RUNNER_TEMP/input" "$RUNNER_TEMP/state"', run)
            self.assertIn('-v "$RUNNER_TEMP/input:/input" -v "$RUNNER_TEMP/state:/state"', run)
            self.assertLess(run.index("/input /state"), run.index("case "))
        self.assertEqual(runs[0], runs[1])
        # A failed or timed-out leg turns its compare red instead of skipping all of them.
        self.assertIn("!cancelled() && needs.layout.outputs.money == 'true'", jobs["compare"])
        self.assertIn('[ -s "$RUNNER_TEMP/results/$side.json" ] ||', jobs["compare"])
        self.assertIn("variant: [ft11, root, img10, img11]", jobs["compare"])
        self.assertIn("pattern: money-path-*-${{ matrix.variant }}", jobs["compare"])

    def test_main_pushes_are_never_cancelled(self):
        # #1244: with one group per ref, three merges in 24 seconds cancelled the first two
        # main runs, so those commits were never compared with their parents.
        text = (Path(__file__).resolve().parents[1] /
                ".github/workflows/money-path-tests.yml").read_text()
        block = text[text.index("\nconcurrency:\n"):text.index("\nenv:\n")]
        self.assertIn("group: money-path-tests-${{ github.event_name == 'pull_request' "
                      "&& github.ref || github.sha }}", block)
        self.assertIn("cancel-in-progress: ${{ github.event_name == 'pull_request' }}", block)
        self.assertNotIn("cancel-in-progress: true", block)

class BaseSelectionTest(unittest.TestCase):
    """Which commit the base job tests (Main's counterexamples on #1196 3f3d28b)."""

    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        text = (Path(__file__).resolve().parents[1] / ".github/workflows/money-path-tests.yml").read_text()
        blocks = re.findall(r"      - name: Choose the base\n        run: \|\n((?:          .*\n)+)", text)
        # All three jobs pick the same base the same way.
        self.assertEqual(len(blocks), 3)
        self.assertEqual(len(set(blocks)), 1)
        self.script = "\n".join(line[10:] for line in blocks[0].splitlines())
        self.text = text

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.dir / "r"), *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self, name):
        (self.dir / "r" / name).write_text(name)
        self.git("add", name)
        self.git("commit", "-qm", name)
        return self.git("rev-parse", "HEAD")

    def choose(self, event, pr_head="", before="", job="base", group_base="", group_head=""):
        env = dict(os.environ, GITHUB_EVENT_NAME=event, PR_HEAD=pr_head, BEFORE=before,
                   GROUP_BASE=group_base, GROUP_HEAD=group_head,
                   RUNNER_TEMP=str(self.dir), GITHUB_ENV=str(self.dir / "env"))
        (self.dir / "env").write_text("")
        script = self.script.replace("${{ github.job }}", job)
        result = subprocess.run(["bash", "-eo", "pipefail", "-c", script], cwd=self.dir / "r", env=env,
                                capture_output=True, text=True)
        chosen = dict(line.split("=", 1) for line in (self.dir / "env").read_text().splitlines())
        return result.returncode, chosen.get("BASE"), result.stdout

    def repo(self):
        (self.dir / "r").mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.invalid")
        self.git("config", "user.name", "t")
        stale = self.commit("a")          # base.sha in the PR event
        self.git("checkout", "-qb", "pr")
        head = self.commit("pr")
        self.git("checkout", "-q", "main")
        tip = self.commit("b")            # main moved after the event
        self.git("checkout", "-q", "--detach", tip)
        self.git("merge", "-q", "--no-edit", "--no-ff", head)  # GitHub's merge ref
        return stale, head, tip

    def test_pr_tests_against_the_merge_first_parent_not_the_event_base(self):
        stale, head, tip = self.repo()
        code, base, _ = self.choose("pull_request", pr_head=head)
        self.assertEqual((code, base), (0, tip))
        self.assertNotEqual(base, stale)

    def test_pr_checkout_of_another_head_refuses(self):
        stale, head, tip = self.repo()
        code, base, out = self.choose("pull_request", pr_head=stale)
        self.assertNotEqual(code, 0)
        self.assertIsNone(base)
        self.assertIn("not the merge of this PR", out)

    def test_queue_uses_the_entire_group_and_refuses_a_different_checkout(self):
        base, member, parent = self.repo()
        tip = self.git("rev-parse", "HEAD")
        self.assertNotEqual(base, parent)
        for job in ("base", "head", "compare"):
            code, chosen, _ = self.choose("merge_group", before=parent, job=job,
                                         group_base=base, group_head=tip)
            self.assertEqual((code, chosen), (0, base))
        for start, end in [("", tip), (tip, tip), (base, member), (base, "")]:
            code, chosen, _ = self.choose("merge_group", before=parent,
                                         group_base=start, group_head=end)
            self.assertNotEqual(code, 0)
            self.assertIsNone(chosen)
        other = self.commit("later")
        self.git("checkout", "-q", "--detach", tip)
        code, chosen, _ = self.choose("merge_group", group_base=other, group_head=tip)
        self.assertNotEqual(code, 0)
        self.assertIsNone(chosen)

    def test_push_keeps_before_over_several_commits_and_new_branch_uses_parent(self):
        (self.dir / "r").mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.invalid")
        self.git("config", "user.name", "t")
        before = self.commit("a")
        self.commit("b")
        parent = self.commit("c")
        self.commit("d")
        self.assertEqual(self.choose("push", before=before)[:2], (0, before))
        self.assertEqual(self.choose("push", before="0" * 40)[:2], (0, parent))

    def test_jobs_use_the_base_map_and_keep_the_actual_commit(self):
        repo = self.dir / "r"
        repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.invalid")
        self.git("config", "user.name", "t")
        old = "executor/fence.py"
        moved = "qf/risk/fence.py"
        def write(name, text):
            target = repo / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
        write(old, "SETTING = 1\n")
        rules = lambda target: json.dumps({"schema": 1, "rules": [{"from": old, "to": target}]})
        write("deploy/layout_map.json", rules(moved))
        layout_tool = Path(__file__).resolve().parents[1] / "tools/repository_layout.py"
        write("tools/repository_layout.py", layout_tool.read_text())
        self.git("add", ".")
        self.git("commit", "-qm", "base map")
        base = self.git("rev-parse", "HEAD")

        (repo / moved).parent.mkdir(parents=True)
        self.git("mv", old, moved)
        write("deploy/layout_map.json", rules("qf/risk/incorrect.py"))
        self.git("add", ".")
        self.git("commit", "-qm", "move plus an untrusted change to the map")
        head = self.git("rev-parse", "HEAD")

        probe_runner = """
import argparse, json, subprocess
from pathlib import Path
p = argparse.ArgumentParser()
p.add_argument("--root", type=Path)
p.add_argument("--out", type=Path)
a = p.parse_args()
head = subprocess.check_output(["git", "-C", str(a.root), "rev-parse", "HEAD"], text=True).strip()
value = (a.root / "executor/fence.py").read_text()
a.out.write_text(json.dumps([head, value, (a.root / "qf/risk/fence.py").exists()]))
"""
        bin_dir = self.dir / "bin"
        bin_dir.mkdir()
        (bin_dir / "python").symlink_to(Path(sys.executable).resolve())

        def run_step(name, directory):
            directory.mkdir()
            (directory / "money_path_ci.py").write_text(probe_runner)
            marker = f"      - name: {name}\n        run: "
            block = self.text.split(marker, 1)[1].split("\n      - ", 1)[0]
            step = block[2:] if block.startswith("|\n") else block
            (directory / "github_env").touch()
            env = dict(os.environ, BASE=base, RUNNER_TEMP=str(directory), GITHUB_WORKSPACE=str(repo),
                       GITHUB_ENV=str(directory / "github_env"),
                       PATH=str(bin_dir) + os.pathsep + os.environ.get("PATH", os.defpath))
            return subprocess.run(["bash", "-eo", "pipefail", "-c", step], cwd=repo,
                                  env=env, capture_output=True, text=True)

        # The matrix run steps take the tree from these: the base checkout, and the laid-out head.
        self.assertIn("TREE: ${{ runner.temp }}/base\n", self.text)
        self.assertIn("TREE: ${{ env.HEAD_TREE }}\n", self.text)
        def laid_out(label, directory):
            if label == "base":
                return directory / "base"
            lines = (directory / "github_env").read_text().splitlines()
            return Path([line for line in lines if line.startswith("HEAD_TREE=")][-1].split("=", 1)[1])

        base_run = self.dir / "run-base"
        head_run = self.dir / "run-head"
        for name, label, directory, commit in (
            ("Check out the base", "base", base_run, base),
            ("Lay out this tree", "head", head_run, head),
        ):
            result = run_step(name, directory)
            self.assertEqual(result.returncode, 0, result.stderr)
            subprocess.run([sys.executable, str(directory / "money_path_ci.py"), "--root",
                            str(laid_out(label, directory)), "--out", str(directory / f"{label}.json")],
                           check=True)
            self.assertEqual(json.loads((directory / f"{label}.json").read_text()),
                             [commit, "SETTING = 1\n", False])
            # Reproduce the image's root-owned copy with the host checkout absent.
            copied = shutil.copytree(laid_out(label, directory), directory / "image", symlinks=True)
            hidden = self.dir / "outside-image"
            repo.rename(hidden)
            try:
                def read_git(*args):
                    return subprocess.check_output(["git", *args], cwd=copied, text=True).strip()
                self.assertEqual(read_git("rev-parse", "HEAD"), commit)
                self.assertEqual((copied / ".git/index").exists(), label == "base")
                if label == "base":
                    self.assertIn(old, read_git("ls-files").splitlines())
                self.assertEqual(read_git("show", "HEAD:" + (old if label == "base" else moved)), "SETTING = 1")
                self.assertEqual((copied / old).read_text(), "SETTING = 1\n")
            finally:
                hidden.rename(repo)
        self.assertEqual(self.git("show", f"{head}:{moved}"), "SETTING = 1")
        self.assertFalse((repo / old).exists())

        write(old, "SETTING = 2\n")
        self.git("add", old)
        self.git("commit", "-qm", "colliding source")
        collision = run_step("Lay out this tree", self.dir / "collision")
        self.assertNotEqual(collision.returncode, 0)
        self.assertIn("view collision", collision.stdout + collision.stderr)
        self.assertFalse((self.dir / "collision" / "head.json").exists())

    def test_compare_refuses_results_from_another_tree_or_base(self):
        stale, head, tip = self.repo()
        self.choose("pull_request", pr_head=head, job="compare")
        step = self.text[self.text.index("      - name: Fail on any failure the base does not have"):]
        check = step[step.index("          for job in base head; do"):step.index("          runner=")]
        check = "\n".join(line[10:] for line in check.splitlines())
        (self.dir / "results").mkdir()
        same = (self.dir / "compare.tree").read_text()
        for job in ("base", "head"):
            (self.dir / "results" / f"{job}.tree").write_text(same)
        run = lambda: subprocess.run(["bash", "-eo", "pipefail", "-c", check], env=dict(os.environ, RUNNER_TEMP=str(self.dir)),
                                     capture_output=True, text=True).returncode
        self.assertEqual(run(), 0)
        (self.dir / "results" / "base.tree").write_text(f"{self.git('rev-parse', 'HEAD')} {stale}\n")
        self.assertNotEqual(run(), 0)
