"""Money-path test check for CI (roadmap item 16).

Runs every test module that reaches `executor` or `runtime` (directly, through a
local helper module, or by module name or file path for importlib), once on the
PR's base and once on the PR, with this script taken from the base. The check
fails when the PR has a failure the base does not: same test, same phase (collect,
setup, call, teardown) and same exception type, or a money-path test module that
ran no test on the PR. It also fails when pytest does not finish. A PR cannot
exempt its own failure: there is no list it can edit.

  python money_path_ci.py --root BASE_TREE --out base.json
  python money_path_ci.py --root . --out head.json --against base.json
"""
import argparse
import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

MONEY = {"executor", "runtime"}
# "executor.x", "runtime/hub.py", or the bare package name as a path part
# ("ROOT / 'runtime' / 'hub.py'"), as importlib callers name them.
MONEY_STRING = re.compile(r"(?:executor|runtime)(?:[./][\w./]*)?")
# pytest exit codes 0 (all passed) and 1 (some failed) mean the run finished; anything
# else (interrupted, internal error, usage error, nothing collected) means it did not.
FINISHED = {0, 1}


def _module_file(root, name):
    base = root.joinpath(*name.split("."))
    for path in (base.with_suffix(".py"), base / "__init__.py"):
        if path.is_file():
            return path
    return None


def _imports(root, path):
    """Module names a file imports; a money-path module named in a string counts too."""
    tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"), str(path))
    package = list(path.relative_to(root).parent.parts)
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            parts = package[:len(package) - node.level + 1] if node.level else []
            module = ".".join(parts + ([node.module] if node.module else []))
            if module:
                names.add(module)
                names.update(f"{module}.{alias.name}" for alias in node.names)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and MONEY_STRING.fullmatch(node.value):
            names.add(node.value)
    return names


def reaches_money_path(root, path):
    """True when the file, or a local module it imports at any depth, reaches the money path."""
    seen, todo = set(), [path]
    while todo:
        current = todo.pop()
        if current in seen:
            continue
        seen.add(current)
        for name in _imports(root, current):
            if re.split(r"[./]", name)[0] in MONEY:
                return True
            local = _module_file(root, name)
            if local is not None:
                todo.append(local)
    return False


def _is_test_file(root, path):
    """tests/**/test_*.py, so tests moved into subfolders (#1175) still run; files under a
    *fixtures folder are data that other tests read, not tests."""
    parts = path.relative_to(root / "tests").parts[:-1]
    return not any(p.startswith((".", "__")) or p.endswith("fixtures") for p in parts)


def money_path_tests(root):
    root = Path(root)
    return sorted(str(p.relative_to(root)) for p in (root / "tests").rglob("test_*.py")
                  if _is_test_file(root, p) and reaches_money_path(root, p))


# Loaded into the pytest subprocess with `-p money_path_ci`: one JSON line per
# failed phase (with its exception type) and per test body that ran.
_events = None


def pytest_configure(config):
    # Read the path once, before any test runs: tests may clear os.environ, and a
    # lookup at report time then fails inside this hook instead of recording the test.
    global _events
    _events = os.environ["MONEY_PATH_CI_EVENTS"]
    lane = os.environ.pop("MONEY_PATH_SHARD", None)
    if lane is not None:
        config.pluginmanager.register(_Shard(int(lane)))


# Both jobs collect the complete, ordered suite. Keep module/class fixtures on
# one worker and preserve the same assignment for unchanged paths on both sides.
def _lane(module):
    import hashlib
    # Keep the long catalogue and packaging cases on opposite workers.
    if module == "tests/test_r55_node_research_config.py":
        return 0
    if module in {
        "tests/test_configured_finite_research.py", "tests/test_expression_b_input_version.py",
        "tests/test_expression_b_research_pair.py", "tests/test_expression_f8_native.py",
        "tests/test_expression_funding_plan_contract.py", "tests/test_fine_analysis_writer.py",
        "tests/test_r187_registered_probe_transition.py",
    }:
        return 0  # Keep the observed research import/setup dependencies together.
    return hashlib.sha256(module.encode()).digest()[0] % 2


class _Shard:
    def __init__(self, index):
        self.index = index
        self.nodes = None
        self.phases = []
        self.deselected = 0

    def pytest_deselected(self, items):
        self.deselected += len(items)

    def pytest_collection_modifyitems(self, items):
        if self.nodes is not None:
            raise ValueError("duplicate collection")
        self.nodes = [item.nodeid for item in items]
        items[:] = [item for item in items if _lane(item.nodeid.split("::")[0]) == self.index]

    def pytest_runtest_logreport(self, report):
        # The original makereport hook still records all failed subtests.
        phase = ("subtest" if type(report).__name__ in ("SubtestReport", "SubTestReport")
                 else report.when)
        self.phases.append([report.nodeid, phase, report.outcome, round(report.duration * 1000)])

    def pytest_sessionfinish(self, session, exitstatus):
        with Path(_events).with_suffix(".coverage").open("x", encoding="utf-8") as f:
            json.dump([self.nodes, self.phases, self.deselected, int(exitstatus)], f)


def _check_part(data, key, pair):
    if data["key"] != key or data["pair"] != pair:
        raise ValueError("wrong run, attempt, side, variant, shard or commit pair")
    nodes, phases, deselected, status = data["coverage"]
    modules = data["modules"]
    if (type(deselected) is not int or deselected != 0 or type(status) is not int or type(data["exit"]) is not int
            or status not in FINISHED or status != data["exit"]
            or not nodes or len(set(nodes)) != len(nodes) or not modules or sorted(set(modules)) != modules):
        raise ValueError("incomplete or duplicate collection")
    selected = set(modules)
    part = int(key.rsplit(":", 1)[1])
    expected = [n for n in nodes if _lane(n.split("::")[0]) == part]
    if not all(n.split("::")[0] in selected for n in nodes):
        raise ValueError("unselected module")
    actual = [n for n, when, _, _ in phases if when == "setup"]
    if actual != expected:
        raise ValueError("missing, extra or reordered test")
    steps = {}
    for n, when, outcome, ms in phases:
        if outcome not in ("passed", "failed", "skipped") or type(ms) is not int or ms < 0:
            raise ValueError("invalid phase")
        steps.setdefault(n, []).append((when, outcome))
    if list(steps) != expected:
        raise ValueError("unknown node")
    from collections import Counter
    calls, errors = Counter(), Counter()
    for node, records in steps.items():
        children = sum(phase == "subtest" for phase, _ in records)
        calls[node.split("::")[0]] += children
        records = [(k, v) for k, v in records if k != "subtest"]
        if not records:
            raise ValueError("subtest without parent")
        want = ["setup", "teardown"]
        if records[0][1] == "passed":
            want.insert(1, "call")
            calls[node.split("::")[0]] += 1
        if [phase for phase, _ in records] != want:
            raise ValueError("missing or duplicated phase")
        for phase, outcome in steps[node]:
            if outcome == "failed":
                errors[node, "call" if phase == "subtest" else phase] += 1
    for node, phase, exc in data["events"]:
        if phase == "ran" and node in selected and _lane(node) == part and exc == "":
            calls[node] -= 1
            continue
        if phase == "collect" and exc == "collection_error":
            continue
        if phase not in ("setup", "call", "teardown") or node not in steps or not exc:
            raise ValueError("invalid failure event")
        errors[node, phase] -= 1
    if any(calls.values()) or any(errors.values()):
        raise ValueError("inconsistent original pytest events")
    return nodes, steps


def _execute_part(root, out, key):
    run_id, side, variant, number = key.split(":")
    if side not in ("base", "head") or number not in ("0", "1"):
        raise ValueError("bad shard")
    pair = out.with_name(side + ".tree").read_text().split()
    tested, base = pair
    if subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip() != (
            base if side == "base" else tested):
        raise ValueError("checked out the wrong tree")
    code, modules, rows = run(root, out.with_suffix(".events"), number)
    if code not in FINISHED:
        raise ValueError(f"pytest interrupted (exit {code})")
    data = dict(key=key, pair=pair, modules=modules, events=rows, exit=code,
                coverage=json.loads(out.with_suffix(".coverage").read_bytes()))
    nodes, ran = _check_part(data, key, pair)
    print(f"{variant}/{side}/{number}: {len(modules)} modules, {len(nodes)} collected, {len(ran)} assigned")
    with out.open("x", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"))


def _join_parts(folder, key):
    run_id, variant = key.split(":")
    tree = (folder.parent / "compare.tree").read_bytes()
    pair = tree.decode().split()
    files = {f"{side}-{i}.json" for side in ("base", "head") for i in (0, 1)}
    if len(pair) != 2 or {p.name for p in folder.iterdir()} != files:
        raise ValueError("missing or extra shard")
    from collections import Counter
    covered, skipped = {}, {}
    for side in ("base", "head"):
        plan, events, times, finished = None, [], {}, set()
        skipped[side] = Counter()
        for i in (0, 1):
            data = json.loads((folder / f"{side}-{i}.json").read_bytes())
            nodes, steps = _check_part(data, f"{run_id}:{side}:{variant}:{i}", pair)
            current = data["modules"], nodes, sorted(r for r in data["events"] if r[1] == "collect")
            if plan is not None and current != plan:
                raise ValueError("inconsistent module, node or collection-error list")
            plan = current
            if finished.intersection(steps):
                raise ValueError("duplicate execution")
            finished.update(steps)
            events.extend(data["events"])
            for node, phase, outcome, ms in data["coverage"][1]:
                if phase != "subtest":
                    times[node] = times.get(node, 0) + ms
                if outcome == "skipped":
                    skipped[side][node, phase] += 1
        if finished != set(nodes):
            raise ValueError("incomplete shard union")
        covered[side] = finished
        print(f"{side} slowest nodes (ms):", sorted(times.items(), key=lambda row: -row[1])[:15])
        (folder / f"{side}.json").write_text(json.dumps(_failures(plan[0], events), indent=0) + "\n")
        (folder / f"{side}.tree").write_bytes(tree)
    changed = {(n, p) for n, p in skipped["head"] - skipped["base"] if n in covered["base"]}
    if changed:
        raise ValueError(f"new skips on existing tests: {sorted(changed)[:5]}")
    missing = covered["base"] - covered["head"]
    if missing:
        raise ValueError(f"missing {len(missing)} base tests: {sorted(missing)[:5]}")


def _record(row):
    with open(_events, "a", encoding="utf-8") as events:
        events.write(json.dumps(row) + "\n")


def pytest_collectreport(report):
    if report.failed:
        _record([report.nodeid, "collect", "collection_error"])


def pytest_runtest_makereport(item, call):
    from _pytest.outcomes import Skipped, XFailed
    if call.when == "call":
        _record([item.nodeid.split("::")[0], "ran", ""])
    if call.excinfo is not None and not call.excinfo.errisinstance((Skipped, XFailed)):
        _record([item.nodeid, call.when, call.excinfo.typename])


def run(root, events, lane=None):
    tests = money_path_tests(root)
    events.write_text("")
    env = dict(os.environ, MONEY_PATH_CI_EVENTS=str(events),
               PYTHONPATH=os.pathsep.join([str(Path(__file__).resolve().parent), os.environ.get("PYTHONPATH", "")]))
    env.pop("MONEY_PATH_SHARD", None)
    if lane is not None:
        env["MONEY_PATH_SHARD"] = lane
    code = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "money_path_ci",
                           "--continue-on-collection-errors", *tests], cwd=root, env=env, check=False).returncode
    rows = [json.loads(line) for line in events.read_text(encoding="utf-8").splitlines()]
    return code, tests, rows if lane is not None else _failures(tests, rows)


def _failures(tests, rows):
    ran = {r[0] for r in rows if r[1] == "ran"}
    failures = sorted({tuple(r) for r in rows if r[1] != "ran"})
    return [list(f) for f in failures] + [[t, "not_run", ""] for t in tests if t not in ran]


def compare(base, head):
    base, head = {tuple(x) for x in base}, {tuple(x) for x in head}
    return sorted(head - base), sorted(base - head)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".")
    parser.add_argument("--out", required=True, help="write this tree's failures here (JSON)")
    parser.add_argument("--against", help="the base tree's --out; fail on any failure the base does not have")
    parser.add_argument("--compare-only", action="store_true",
                        help="run nothing: --out is this tree's result from a finished run (a parallel CI job)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--part", help="run/attempt:side:variant:shard")
    mode.add_argument("--join", help="run/attempt:variant")
    args = parser.parse_args(argv)
    out = Path(args.out).resolve()
    if args.part or args.join:
        if args.against or args.compare_only:
            parser.error("separate execution, assembly and comparison")
        if args.part:
            _execute_part(Path(args.root).resolve(), out, args.part)
        else:
            _join_parts(out, args.join)
        return 0
    if args.compare_only:
        if not args.against:
            parser.error("--compare-only needs --against")
        return _report(json.loads(Path(args.against).read_text(encoding="utf-8")),
                       json.loads(out.read_text(encoding="utf-8")))
    # Read the base result before this tree's tests run: they share the filesystem.
    base = args.against and json.loads(Path(args.against).read_text(encoding="utf-8"))
    code, tests, failures = run(Path(args.root).resolve(), out.with_suffix(".events"))
    out.write_text(json.dumps(failures, indent=0) + "\n", encoding="utf-8")
    if code not in FINISHED:
        print(f"::error::pytest did not finish (exit {code}); money-path tests were not all run")
        return 1
    print(f"money-path tests: {len(tests)} modules, {len(failures)} failures or modules that ran no test")
    if not args.against:
        return 0
    return _report(base, failures)


def _report(base, failures):
    new, gone = compare(base, failures)
    for item in gone:
        print("notice: base failure not seen here (fixed, skipped or removed): " + " ".join(item))
    for item in new:
        print("::error::new money-path failure: " + " ".join(item))
    print(f"{len(new)} new, {len(gone)} base failures not seen here")
    return 1 if new else 0


if __name__ == "__main__":
    sys.exit(main())
