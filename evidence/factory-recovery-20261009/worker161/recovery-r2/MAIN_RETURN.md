# Exact008 pool-convergence r2: minimal revision

Status: BUILDER_CANDIDATE_FOR_AMPERE_REVIEW. No SSH, bootstrap, task, claim,
model, repo or production write was performed. The previous baseline-dependent
candidate is preserved in superseded-baseline-dependent-v1, not active.

## Removed false prerequisite

CANONICAL_BASELINE_ABSENCE.json is no longer required. There is no invented
task_id index/current projection interface, no complete/claim_found/result_found
declaration for Main to manufacture, and no new historical tasks/results scan.

Original four first-attempt files stay unchanged and hash-bound. The explicit
12:53:40 BJT /04:53:40 UTC response was exit2, dry_run=true, ingested/skipped=[],
canonical_transaction=null, with exactly
worker_pool_dispatch_deferred:desired_runtime_identity_mismatch.
The old wrapper's UNKNOWN remains original history; this reconciliation reads
the actual returned manifest. Timeout/missing return, changed input, business
effect, multiple or different errors cannot use this recovery.

Main's later12:54:55 BJT pool capture shows161 source/package/generation aligned
and durable blockers empty. No original first-pool raw snapshot was supplied;
none is reconstructed. Each invocation also evaluates the current pinned pure
poolgate, records actual source hashes/generated_at/updated_at/timestamp and
requires fresh idle161 with the original generation.

## Incremental evidence only

canonical_delta reads only outbox commits(first ceiling6662,current ceiling]:
max2000 commits,8192 rows,2MiB per row,8MiB total; SQLite mode=ro/query_only and
5-second progress_handler. Length is checked before fetching row bytes.
Any008 reference, including escaped JSON, malformed row, missing table, timeout
or exhausted bound stops. No full-history LIKE scan or automatic bound widening.

The result explicitly says historical tasks/results were not scanned and global
orphan-result absence is NOT proven. This is incremental noncompetition evidence,
not a prerequisite pretending to prove all historical absence.

## Original CLI dependency and counterexample

Original CLI fullpin:
da3a3e243ea74582085cdfa0052455d6a268715cb8f902d348cc0f514a60bb65

Its _ingest_tasks_locked checks latest task projection and emits task_id_seen in
skipped for an existing task. Original accepted() requires no errors/skips,
exactly008, and for ingest a canonical commit plus matching post-write confirmation.
R2 uses those exact functions and original bootstrap command. Skip/old-task
detection or UNKNOWN stops for read-only reconciliation, never redispatch.

Correction: the function name does not prove a universal admission lock.
research_program_controller.admission_guard yields without flock for
worker_system_observability. Kernel BEGIN IMMEDIATE serializes command IDs, not
a universal task_id uniqueness key. The separate API pending-task/claim lock
does not make every admission writer atomic.

test_cli_dependency.py extracts actual functions into inert fixtures. It proves
the maintenance lock bypass and a counterexample: two OTHER writers reading the
same stale projection with different normalization timestamps can submit two
different command IDs for one task ID. Failed post-write confirmation detects
but does not undo such submissions. This is an offline source-level
counterexample, NOT an observed production duplicate.

The applicable narrower protocol is Main's sole008 issuance, the existing SAME
invocation008.lock shared by old and r2 callers, no old ingest artifacts,
exclusive r2 intent/result creation, and no other Agent issuing008.
Ampere must explicitly decide this actual exclusive write scope for ingest.
Do not claim arbitrary-writer safety. Pure no-effect dryrun need not wait for
a global CLI repair. qualified_modes=[dryrun] leaves ingest disabled.

## Files and review

- recovery008_r2.py: one dryrun recovery; optional separately qualified one ingest
  through original bootstrap/CLI, not an alternate ledger writer.
- collect008_recovery_r2.py: independent r2 intent/result/output bindings with
  original pre-read16-file/4MiB report budget and raw diagnostics preserved.
- FIXED_INPUTS.json: first four file hashes and actual later pool hash.
- TEST_RESULTS.json and TEST_OUTPUT.txt: updated offline evidence.
- test_cli_dependency.py: inert actual-source lock/dedup counterexample.
- REVISION_DELTA.json: retained preimage and actual-source identities.

Keep run-relative worker161-repo-delivery/dryrun008-recovery-r2 beside frozen
worker161-candidate. Do not clear/rename old intents, overwrite failed results,
change input/task/claim, or reissue003-007. No new resource or fee permission.

Ampere supplies actual recovery-review.json:
    verdict: QUALIFIED_EXACT008_POOL_CONVERGENCE_R2
    reviewer_thread_id: actual independent reviewer, not builder
    blocking_findings: []
    research_authorized: false
    paid_authorized: false
    qualified_modes: [dryrun] OR [dryrun, ingest], actual accepted scope only
    max_dryrun_attempts: 1
    max_ingest_attempts: 1
    runner_sha256, collector_sha256, fixed_inputs_sha256: exact full hashes

No other prerequisite file is added. Original scope/owner/bootstrap/CLI fullpins,
package/008 reviews and budgets remain unchanged. Builder has issued no review,
Hermes signature or Registry acceptance.

## Main after independent qualification

Use original Hub Python with -B in the fixed r2 directory:
    recovery008_r2.py --review-sha256 ACTUAL_REVIEW_SHA

Only a confirmed r2 dryrun and independently qualified ingest mode permit:
    recovery008_r2.py --review-sha256 SAME_SHA --ingest

This still calls original bootstrap/CLI, rechecks current gate/generation/delta,
and validates successful r2 stdout/intent/result. It does not replace old failure.
Any skip, duplicate, failure or UNKNOWN stops; no automatic r3 exists.

After ingest:
    collect008_recovery_r2.py --intent-sha256 ACTUAL_R2_INGEST_INTENT_SHA

--reconcile-unknown is read-only, never dispatch authority. Main owns actual
execution; Ampere owns independent scope acceptance. No008 execution, native
success, economic result or Google/Obsidian publication is claimed.
