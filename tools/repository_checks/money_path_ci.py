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


def run(root, events):
    tests = money_path_tests(root)
    events.write_text("")
    env = dict(os.environ, MONEY_PATH_CI_EVENTS=str(events),
               PYTHONPATH=os.pathsep.join([str(Path(__file__).resolve().parent), os.environ.get("PYTHONPATH", "")]))
    code = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "money_path_ci",
                           "--continue-on-collection-errors", *tests], cwd=root, env=env, check=False).returncode
    rows = [json.loads(line) for line in events.read_text(encoding="utf-8").splitlines()]
    ran = {r[0] for r in rows if r[1] == "ran"}
    failures = sorted({tuple(r) for r in rows if r[1] != "ran"})
    return code, tests, [list(f) for f in failures] + [[t, "not_run", ""] for t in tests if t not in ran]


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
    args = parser.parse_args(argv)
    out = Path(args.out).resolve()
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
