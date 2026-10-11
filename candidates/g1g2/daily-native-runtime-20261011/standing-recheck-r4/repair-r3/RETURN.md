# Standing Recheck Repair R3: Return to Main

Status: AUTHOR_TESTED_CANDIDATE / NOT_INDEPENDENTLY_ACCEPTED / NOT_DEPLOYED.

## Fixed Identity

- Candidate: candidate/reporting_snapshot.py, 85019B, SHA256 4e919fb084ae3d1c410a02c45121c0f0f33ed6cc584674c1725a542fba1da130.
- Frozen R2 base: 84832B, SHA256 f57a019277b7bf34aaf64c4e02a277ddcaf3e0687b2ec3e33d7424f54d36ed56. R2 NO_GO and its two real failures remain preserved.
- Actual result: tests/RESULT.json, SHA256 4b15adfc56b0e68dd985fc097bbc40643bc319477d2ba1cb5f1496b8f9d67173.
- Console: tests/TEST_OUTPUT.txt. Baseline failure reproduction: tests/R2_BASELINE_REPRO_OUTPUT.txt. Exact delta: candidate/repair-from-r2.patch.

## Minimal Support Boundary

Only three lines are added to _standing_hook: a comment and an explicit rejection of nonempty main.type_params with SUPPLY_MAIN_TYPE_PARAMS_UNSUPPORTED. This occurs before bytecode compilation. Generic main, whether a generator or not, is outside the supported entry form and returns UNKNOWN in direct and bootstrap modes. No recursive compiler-wrapper scan, interpreter, new dependency or weakened predicate.

The exact source observer has SHA256 f6576697b47c1ad76480c9e6875c63e1836b3748d0db91180c8e7dd79788ddd8, ordinary def main() at line 5240, and zero type parameters. Its fresh-input sandbox result remains CONFIGURED_DAEMON_ACTIVE with execution_receipt=false. A plain main containing a nested generic generator still passes; the new restriction applies to the entry's own type parameters.

## Actual Tests

From this directory: python3 -B tests/verify.py

Python 3.13.3: 84 passed, 0 failures/errors/skips/expected failures, 8.664864 seconds, exit 0. The prior 75 cases are reused unchanged, plus Bacon's three unchanged compiler-delta cases and six support-boundary cases. The two author test files from R2 are byte-identical; reviewer classes are extracted without assertion edits. Only their fixture output location is redirected under R3 tests; reviewer scripts' top-level actions are not run.

First, the frozen R2 candidate was rerun against the original compiler-delta class: the wrapper-shape case passed and the two direct/bootstrap UNKNOWN assertions failed again with CONFIGURED_DAEMON_ACTIVE. R3 passes the same assertions with UNKNOWN / SUPPLY_MAIN_TYPE_PARAMS_UNSUPPORTED. This is an author replay, not a new Bacon acceptance. Additional cases verify nongenerator generic rejection, no bytecode compilation for unsupported main, ordinary/nested entry compatibility and the exact three-line-only delta.

Stale/disabled supply remains UNKNOWN / STALE_OR_DISABLED; consumer_execution_proven and economic_acceptance remain false. Original path/hash/scope/size/daemon checks and five-file success read set are unchanged. Producer imports/execution, live-file reads, real subprocess and network are prohibited by the test harness. Native probe and target-runtime execution are NOT_RUN; local passing tests do not establish native Python 3.14.7 compatibility or production adoption.

## Frozen Custody and Handoff

Only repair-r3/candidate, repair-r3/tests and this RETURN were written. Parent source is reused, not copied as a new bundle. RESULT.json preserves before/after identities of R1/R2, source, reviewer top-level artifacts, both Main publication assemblies and native-probe scripts; all unchanged. Neither source nor reviewer failures were rewritten.

Main remains the only publisher; Bacon remains the independent reviewer. Existing R1/R2 publication specs and probes are not R3 evidence and were not edited or executed. No Hub, cron, shell, closure_upgrade, Cloud D, Worker, budget, historic report, delivery, model or trading action. Next receiver: Main for this fixed SHA's scoped Bacon review and, only after the applicable acceptance, the original publication path.
