"""Independent fault injection for the money-path comparison (#1194, #1334 V3 section 2).

The comparator under review (W4's shadow guard) records pytest events through its own plugin.
This module does not share that code: it runs plain pytest, reads only --collect-only output
and JUnit XML, and sorts every test identity into one of the classes the handoff asks for.
CASES inject each class on two small trees, so any implementation can be checked against the
same inputs and the same expected classes.
"""
from collections import Counter
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

CLASSES = ("same_old_failure", "changed_cause", "base_only_collection_failure", "new_failure",
           "missing", "duplicate", "skipped", "not_run", "fixed")
MODULE = "tests/test_money.py"
HELPER = "tests/money_helper.py"


def signature(text):
    """Exception type and message of the last error line, without paths, temp names or numbers."""
    lines = [line[1:].strip() for line in (text or "").splitlines() if line.startswith("E ")]
    last = next((line for line in reversed(lines) if re.match(r"[A-Za-z_][\w.]*(Error|Exception|Exit)\b", line)),
                lines[-1] if lines else "")
    last = re.sub(r"(/[^\s'\"]+)+/", "<path>/", last)
    last = re.sub(r"\bline \d+\b", "line <n>", last)
    return re.sub(r"0x[0-9a-f]+", "<addr>", last)


def _pytest(root, *args):
    return subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q",
                           "--rootdir", str(root), *args], cwd=root, capture_output=True, text=True)


def observe(root):
    """Collected node IDs, per-identity results and collection errors from one tree."""
    root = Path(root)
    listed = _pytest(root, "--collect-only", "--continue-on-collection-errors", "tests")
    collected = [line for line in listed.stdout.splitlines() if "::" in line and not line.startswith(" ")]
    with tempfile.TemporaryDirectory() as tmp:
        xml = Path(tmp) / "junit.xml"
        _pytest(root, "--continue-on-collection-errors", "--junitxml", str(xml), "tests")
        cases = ET.parse(xml).getroot().iter("testcase") if xml.is_file() else ()
        results, collection = [], {}
        for case in cases:
            if not case.get("name"):       # pytest.exit leaves an empty placeholder case
                continue
            bad = next((c for c in case if c.tag in ("failure", "error")), None)
            skip = case.find("skipped")
            if bad is not None and bad.get("message", "").startswith("collection failure"):
                collection[_module_of(case.get("name"))] = signature(bad.text)
                continue
            outcome = "failed" if bad is not None else "skipped" if skip is not None else "passed"
            sig = signature(bad.text) if bad is not None else ""
            results.append((case.get("classname") + "::" + case.get("name"), outcome, sig))
    return {"collected": collected, "results": results, "collection_errors": collection}


def _module_of(identity):
    """tests.test_money::test_ok and the collection case tests.test_money both name tests/test_money.py."""
    return identity.split("::")[0].replace(".", "/") + ".py"


def classify(base, head):
    """Map each test identity to one class; identities that pass on both sides are omitted."""
    out = {}
    for side in (base, head):
        counts = Counter(name for name, _, _ in side["results"])
        for name, count in counts.items():
            if count > 1:
                out[name] = "duplicate"
    b = {name: (outcome, sig) for name, outcome, sig in base["results"]}
    h = {name: (outcome, sig) for name, outcome, sig in head["results"]}
    for path, sig in base["collection_errors"].items():
        if path not in head["collection_errors"]:
            for name in h:
                if _module_of(name) == path and name not in out:
                    out[name] = "base_only_collection_failure"
        elif head["collection_errors"][path] == sig:
            out[path] = "same_old_failure"
        else:
            out[path] = "changed_cause"
    for path in head["collection_errors"].keys() - base["collection_errors"].keys():
        out[path] = "new_failure"
    # Collected on head but without a result: not run. Gone from head entirely: missing.
    expected = {node.replace(".py::", "::", 1).replace("/", ".") for node in head["collected"]}
    for name in sorted(expected - h.keys()):
        out.setdefault(name, "not_run")
    for name in b.keys() - h.keys() - expected:
        if _module_of(name) not in head["collection_errors"] and name not in out:
            out[name] = "missing"
    for name, (outcome, sig) in h.items():
        if name in out:
            continue
        old = b.get(name)
        if outcome == "failed":
            if old is None or old[0] != "failed":
                out[name] = "new_failure"
            else:
                out[name] = "same_old_failure" if old[1] == sig else "changed_cause"
        elif outcome == "skipped" and (old is None or old[0] != "skipped"):
            out[name] = "skipped"
        elif outcome == "passed" and old is not None and old[0] == "failed":
            out[name] = "fixed"
    return out


OK = "def test_ok():\n    assert True\n"
HELPER_OK = "VALUE = 1\n"


def tree(files):
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name)
    for name, text in {HELPER: HELPER_OK, **files}.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    (root / "tests" / "conftest.py").write_text(
        "import sys, pathlib\nsys.path.insert(0, str(pathlib.Path(__file__).parent))\n", encoding="utf-8")
    return tmp


def raise_(kind, message):
    return f"def test_money():\n    raise {kind}({message!r})\n"


# name -> (base files, head files, {identity: expected class})
CASES = {
    "same_old_failure": (
        {MODULE: OK + raise_("ValueError", "fee source missing")},
        {MODULE: OK + raise_("ValueError", "fee source missing")},
        {"tests.test_money::test_money": "same_old_failure"}),
    "changed_cause_same_type": (
        {MODULE: OK + raise_("ValueError", "fee source missing")},
        {MODULE: OK + raise_("ValueError", "stake above cap")},
        {"tests.test_money::test_money": "changed_cause"}),
    "collection_cause_changes": (
        {MODULE: "import datasieve_absent\n" + OK},
        {MODULE: "import money_helper\n" + OK, HELPER: "VALUE = (\n"},
        {MODULE: "changed_cause"}),
    "collection_same_cause": (
        {MODULE: "import datasieve_absent\n" + OK},
        {MODULE: "import datasieve_absent\n" + OK + "def test_more():\n    pass\n"},
        {MODULE: "same_old_failure"}),
    "base_only_collection_failure": (
        {MODULE: "import datasieve_absent\n" + OK},
        {MODULE: OK + raise_("RuntimeError", "unseen on base")},
        {"tests.test_money::test_ok": "base_only_collection_failure",
         "tests.test_money::test_money": "base_only_collection_failure"}),
    "new_failure": (
        {MODULE: OK},
        {MODULE: OK.replace("assert True", "assert False")},
        {"tests.test_money::test_ok": "new_failure"}),
    "missing": (
        {MODULE: OK + "def test_money():\n    pass\n"},
        {MODULE: OK},
        {"tests.test_money::test_money": "missing"}),
    "skipped": (
        {MODULE: OK},
        {MODULE: "import pytest\n@pytest.mark.skip(reason='later')\n" + OK},
        {"tests.test_money::test_ok": "skipped"}),
    "not_run": (
        {MODULE: OK + "def test_money():\n    pass\n"},
        {MODULE: "import pytest\ndef test_ok():\n    pytest.exit('stop')\ndef test_money():\n    pass\n"},
        {"tests.test_money::test_ok": "not_run", "tests.test_money::test_money": "not_run"}),
    "fixed": (
        {MODULE: OK + raise_("ValueError", "fee source missing")},
        {MODULE: OK + "def test_money():\n    pass\n"},
        {"tests.test_money::test_money": "fixed"}),
}
