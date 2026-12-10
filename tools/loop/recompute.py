"""Recompute (docs/CONTINUOUS_LOOP.md step 3a), run from main's copy of tools/loop.

list  <tree>                 print the tests to run: PR-changed tests plus money-path tests
summarize <base.xml> <head.xml> <base-sha> <head-sha> <tests-file> [<new-tests-file>]   print the JSON artifact

Tests the PR adds or changes are copied into the base tree, so the base run shows
whether each one fails on the old code (new_tests_at_base).

Prevents: a reviewer judging from an artifact that hides which tests failed at base
versus head, or that silently ran nothing.
"""
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

# Same selection as tools/money_path_ci.py (#1156): test modules that import or load executor/runtime.
MONEY = re.compile(r"^\s*(?:from|import)\s+(?:executor|runtime)\b"
                   r"""|["'](?:[^"'\n]*/)?(?:executor|runtime)(?:[/.][A-Za-z_]|["'])""", re.M)


def money_tests(tree):
    root = Path(tree)
    return sorted(str(p.relative_to(root)) for p in (root / 'tests').glob('test_*.py')
                  if MONEY.search(p.read_text(encoding='utf-8', errors='replace')))


def results(xml):
    out = {'failed': set(), 'passed': 0, 'ran': False, 'cases': set()}
    try:
        root = ET.parse(xml).getroot()
    except (OSError, ET.ParseError):
        return out
    out['ran'] = True
    for case in root.iter('testcase'):
        key = f"{case.get('classname', '')}::{case.get('name', '')}"
        out['cases'].add(key)
        if case.find('failure') is not None or case.find('error') is not None:
            out['failed'].add(key)
        elif case.find('skipped') is None:
            out['passed'] += 1
    return out


def main(argv):
    if argv[0] == 'list':
        print(' '.join(money_tests(argv[1])))
        return 0
    if argv[0] == 'summarize':
        base, head = results(argv[1]), results(argv[2])
        tests = Path(argv[5]).read_text().split()
        added = Path(argv[6]).read_text().split() if len(argv) > 6 else []

        def at_base(path):
            # A collection error (old code lacks the module) is reported under the module name.
            module = path[:-3].replace('/', '.')
            mine = [k for k in base['cases'] if module in k]
            if not mine:
                return 'not_run'
            return 'fails_at_base' if any(k in base['failed'] for k in mine) else 'passes_at_base'
        print(json.dumps({
            'base': argv[3], 'head': argv[4], 'tests': tests,
            'base_ran': base['ran'], 'head_ran': head['ran'],
            'base_passed': base['passed'], 'head_passed': head['passed'],
            'new_failures_at_head': sorted(head['failed'] - base['failed']),
            'fixed_at_head': sorted(base['failed'] - head['failed']),
            'failing_on_both': len(base['failed'] & head['failed']),
            # A changed test that passes on the old code proves nothing about the fix.
            'new_tests_at_base': {t: at_base(t) for t in added},
        }, ensure_ascii=False, indent=1))
        return 0
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
