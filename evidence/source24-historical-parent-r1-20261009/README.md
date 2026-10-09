# Explicit historical parent context candidate r1

This is a candidate for the existing Source24 supply owner, not a selector,
scheduler, accepted policy, allocation, publication or economic result. The
original task/branch are retained. Frozen fee R3 and old research001/002 are untouched.

The exact engineering baseline is supply `35cb0f5302953a29e460760649c70c3ffc0445a7a9b8f523ff7b59f6bb98dbbe`,
found in the original transport-qualified-r1 candidate, not the stale runtime.
Only `candidate/research_development_supply.py` is a proposed implementation
replacement. Files under tests/deps are unchanged, isolated test dependencies;
they are not additions to the accepted 24-source production closure.

New policy opt-in: `historical_parent_selection: {path,sha256[,bytes]}`. Presence
with a malformed value rejects. The descriptor format is in INPUT_CONTRACT.md.
The existing `policy_from_registry` live policy/resource verification and
`transport_admission` remain ahead of request construction. No future signature
is required to construct or review this candidate/descriptor.

`selected_compact_context` reuses the existing compact context and canonical
controller. It selects only the explicitly named consumed trial, authenticates
the claim/evidence association using the existing controller and kernel rows,
checks lineage/count/source references, and rechecks bytes after callbacks.
The active/latest predecessor stays the registry CAS owner. Latest reviewed
settlement and failed proposal lessons remain in `latest_predecessor_feedback`;
the chosen exposed parent and its development costs remain separately visible.
Material parent source/class/candidate/cost/ancestor lineage must match the actual
historical task. The source task's ancestor lineage is not its semantic lineage.
The selected relation is MECHANISM_IMPROVEMENT; it confers no OOS/positive claim.

The observer and admission callsites validate this context before the real
request builder. No-opt-in contexts and synthetic requests match the old path.
The actual packaged proposal interface -> model_request -> material projection
builder/transport guards were exercised without dispatch. The synthetic 48 OHLCV
and 48 feature rows were retained, including timestamp reconstruction for the
existing lossless grid. The 27000 UTF-8 / 30000 argv UTF-16 limits are unchanged.

## Known publication seam, held before dispatch

Existing publication source `eaa6369a7e4eb303d0b7b8acfce76f94f77520382c1f8d7b819c0362ff37fbcf`
loads `request.predecessor_program` for BOTH economic-parent reads and registry
CAS. In this legitimate case latest successor10-run02 has no throttle12 trial.
The test reproduces `supply_parent_trial_missing_or_ambiguous` in that real
publisher. Changing the predecessor to history would break active-owner CAS.

This r1 therefore rejects a historical request with a positive economic cap
BEFORE build_request or paid dispatch. Zero-economic proposal construction remains
supported under the existing finite-policy rules. A reviewed publication
successor must separate those two parent reads, while all CAS reads stay latest.
It is an additional affected source outside the original three Source24
replacement files; its scope authorization was requested and is not assumed.
No marker or synthetic receipt bypasses this held seam. This package is useful
context/request implementation, not a complete publication/dispatch qualification.

## Verification and real dependencies

From this directory: `python -I -B tests/test_historical_parent.py`.
21 tests passed on Cloud CPython3.12.14, with controller/review explicit doubles.
No real Hub SQLite, source originals, signature, Provider, Worker or model session
was accessed. Earlier fixture failures are retained under test-results. These
tests are not proof of the real throttle12 result or claim; Main's reported
readonly 242-trade result must be rebound from its actual kernel originals.

Main must supply the actual descriptor refs/task_id/claim_id/kernel sequences,
new policy and affected source pins, actual parent-derived material/projection,
and applicable Hermes independent acceptance/Root/Registry/resource. The accepted
transport manifest 0d375862478f4dc9768245045f55fac2c0f6885cf614f3882cfbd8a26aee8a8f
and registry6061a9d30084f55edaa6ca864f62378b710b403eae328d344fd9a3b3c65b6873
do not accept this new selection, replacement hash or publication seam.
Old policy/scope equality and old request replay are not modified or claimed
verified. Actual old001 replay: NOT_RUN; real new-policy admission: NOT_RUN.

Rules: local repository SOP2.16 is historical; actually read SOP2.19
52295B/dddd8c78958e8fc13a6aaaac093fb6818c855b40dc91cabce44d9c0c3c0506b9.
Requested routing gpt-6.1-sol/high; actual model routing NOT_EXPOSED.
Git custody, tests and this candidate do not constitute independent acceptance.
