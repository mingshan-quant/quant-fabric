"""Independent injection corpus for the money-path comparison (#1194): one case per class."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _money_path_injection as M  # noqa: E402


@pytest.mark.parametrize("name", sorted(M.CASES))
def test_each_injected_case_gets_its_class(name):
    base_files, head_files, expected = M.CASES[name]
    base, head = M.tree(base_files), M.tree(head_files)
    try:
        got = M.classify(M.observe(base.name), M.observe(head.name))
    finally:
        base.cleanup()
        head.cleanup()
    assert got == expected


def test_corpus_covers_every_class_but_duplicate():
    seen = {cls for _, _, expected in M.CASES.values() for cls in expected.values()}
    assert seen == set(M.CLASSES) - {"duplicate"}


def test_a_repeated_identity_is_reported_as_duplicate():
    one = ("tests.test_money::test_ok", "passed", "")
    base = {"collected": ["tests/test_money.py::test_ok"], "results": [one], "collection_errors": {}}
    head = dict(base, results=[one, one])
    assert M.classify(base, head) == {"tests.test_money::test_ok": "duplicate"}


def test_exception_type_alone_cannot_tell_a_changed_cause():
    # Keying a failure by outcome and exception type, as a typename-only comparator does,
    # calls these two the same old failure; the signature keeps the message.
    old = "E   ValueError: fee source missing\n"
    new = "E   ValueError: stake above cap\n"
    assert old.split(":")[0] == new.split(":")[0]
    assert M.signature(old) != M.signature(new)


def test_signature_ignores_paths_line_numbers_and_addresses():
    a = "E   SyntaxError: '(' was never closed (/tmp/abc/tests/x.py, line 3) at 0x7f00aa\n"
    b = "E   SyntaxError: '(' was never closed (/home/u/repo/tests/x.py, line 9) at 0x7f11bb\n"
    assert M.signature(a) == M.signature(b)
    assert M.signature(a).startswith("SyntaxError")
