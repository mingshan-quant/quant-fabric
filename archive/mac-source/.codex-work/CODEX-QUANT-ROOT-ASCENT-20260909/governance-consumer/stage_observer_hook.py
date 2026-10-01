#!/usr/bin/env python3
"""Generate a minimal Main-owned observer patch against the read-only baseline."""
import ast
import difflib
from pathlib import Path

from research_governance_consumer import atomic, sha

ANCHOR = """            program_candidate = observer_candidate()
            if program_candidate:
"""
REPLACEMENT = """            program_candidate = observer_candidate()
            try:
                from governance_observer_receiver import receive_for_observer
                governance_intake = receive_for_observer(
                    Path('/opt/quant-fabric'), program_candidate=program_candidate)
                if governance_intake.get('changed'):
                    record_bridge_event(
                        'governance_review_received',
                        'Existing observer consumed a hash-bound review; proposals remain nonadmitted.',
                        governance_intake=governance_intake)
            except Exception as review_exc:
                record_bridge_event(
                    'governance_review_receive_failed_closed',
                    'No proposal changes task authority; frozen program selection and admission stay unchanged.',
                    error_type=type(review_exc).__name__)
            if program_candidate:
"""


def transform(source):
    if source.count(ANCHOR) != 1:
        raise ValueError("observer_anchor_changed_require_rebase")
    result = source.replace(ANCHOR, REPLACEMENT)
    ast.parse(result)
    return result


def main():
    here = Path(__file__).resolve().parent
    baseline = here / "owner-source/observer_candidate_bridge.py"
    before = baseline.read_text()
    after = transform(before)
    patch = "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
        fromfile="a/10_scripts/observer_candidate_bridge.py", tofile="b/10_scripts/observer_candidate_bridge.py"))
    target = here / "observer_candidate_bridge.py.patch"
    target.write_text(patch)
    atomic(here / "observer-hook-manifest.json", {
        "base_sha256": sha(baseline), "patch_sha256": sha(target),
        "scope": "STAGED_ONLY_MAIN_APPLIES_AND_REPINS_FINAL_CONTROLLER",
        "hook_owner": "observer_candidate_bridge", "task_writer_changed": False})
    print(target)


if __name__ == "__main__":
    main()
