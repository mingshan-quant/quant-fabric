"""Money-path test check for CI (roadmap item 16).

Runs every test module that imports `executor` or `runtime`, or loads them by
module name or file path (importlib), and fails when a test fails that is not on
the frozen list of known failures, or when pytest does not finish normally. The workflow reads this
script and the list from the PR's base, so a PR cannot add its own new failure to
the list. Fixing a known failure only prints a notice; remove it from the list in
the same or a later PR.

List format, one per line: `<test id><TAB><owner>`; `#` starts a comment.
"""
import argparse
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

IMPORTS_MONEY_PATH = re.compile(
    r"^\s*(?:from|import)\s+(?:executor|runtime)\b"  # import executor..., from runtime... import
    r"""|["'](?:[^"'\n]*/)?(?:executor|runtime)(?:[/.][A-Za-z_]|["'])""",  # "executor.x", "executor/x.py", "runtime"
    re.M)
# pytest exit codes 0 (all passed) and 1 (some failed) mean the run finished; anything
# else (interrupted, internal error, usage error, nothing collected) means it did not.
FINISHED = {0, 1}


def money_path_tests(root):
    return sorted(str(p.relative_to(root)) for p in (root / "tests").glob("test_*.py")
                  if IMPORTS_MONEY_PATH.search(p.read_text(encoding="utf-8", errors="replace")))


def failed_ids(junit_xml):
    failed = set()
    for case in ET.parse(junit_xml).getroot().iter("testcase"):
        if case.find("failure") is not None or case.find("error") is not None:
            failed.add(f"{case.get('classname', '')}::{case.get('name', '')}")
    return failed


def known_ids(path):
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return {line.split("\t")[0] for line in lines if line.strip() and not line.startswith("#")}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".")
    parser.add_argument("--known", required=True, help="frozen known-failure list (read from the base branch)")
    parser.add_argument("--junit", default="money-path-junit.xml")
    parser.add_argument("--write-known", metavar="OWNER",
                        help="write the current failures to --known with this owner, then exit 0")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    tests = money_path_tests(root)
    run = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--continue-on-collection-errors",
                    "-o", "junit_family=xunit2", f"--junitxml={args.junit}", *tests], cwd=root, check=False)
    if run.returncode not in FINISHED:
        print(f"::error::pytest did not finish (exit {run.returncode}); money-path tests were not all run")
        return 1
    failed = failed_ids(root / args.junit)
    if args.write_known:
        Path(args.known).write_text("".join(f"{t}\t{args.write_known}\n" for t in sorted(failed)), encoding="utf-8")
        print(f"wrote {len(failed)} known failures to {args.known}")
        return 0
    known = known_ids(args.known)
    new, fixed = sorted(failed - known), sorted(known - failed)
    print(f"money-path tests: {len(tests)} modules, {len(failed)} failing, {len(known)} known, "
          f"{len(new)} new, {len(fixed)} known now passing or gone")
    for test in fixed:
        print(f"notice: known failure no longer fails, remove it from the list: {test}")
    for test in new:
        print(f"::error::new money-path test failure: {test}")
    return 1 if new else 0


if __name__ == "__main__":
    sys.exit(main())
