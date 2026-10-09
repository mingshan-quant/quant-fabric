# Exact008 R2 Independent Incremental Review

Verdict: QUALIFIED_EXACT008_POOL_CONVERGENCE_R2. Qualified modes: one dryrun, then at most one ingest only after the same-generation successful bound dryrun. No blocking findings within Main's explicitly exclusive008 issuance scope.

This closes the simplified successor review and supersedes the pending-baseline status in MINIMUM_SCOPE.md. Worker161's frozen package and existing technical qualifications remain unchanged; they were not requalified as native success.

## Fixed Identity

- Builder manifest: `d7ba8fe4f7444f899209a0d71f6a4a03908b1360a865a306259e3688a0637f69`.
- Runner: `2418b140236054835a30b0ae6dd3b667dc2c49eca4b2619ae3d071be577a693b`.
- Collector: `491daa0bc6d0b9e638fa9a8428c7c762dd85f162211264d980498abfca5a3dae`.
- Fixed inputs: `c9160b6440d00941d9b1c5ede7fbb2616e7293f76fd3bf2efbc4fdd738f8704d`.
- Original dryrun intent/result/stdout/stderr and later pool evidence are independently copied and hashed in PREDECESSOR_READBACK.json. Original outer UNKNOWN is preserved, not reclassified in place.

## Necessary and Sufficient Scope

The sole accepted predecessor is the exact returned12:53:40 dryrun: explicit dry_run=true, no ingested/skipped/confirmations, null canonical transaction, return2 and sole desired_runtime_identity_mismatch. The later12:54:55 evidence supports pool convergence, without reconstructing the missing earlier pool snapshot. At invocation, exact package/input/review and four original bootstrap pins are checked again, then the current pinned pure gate and fresh idle161/original generation must pass.

Both original and r2 hold invocation008.lock. Original ingest artifacts forbid recovery; new exclusive r2 intent/result/stdout/stderr names prevent retry and preserve the first failure. A successful dryrun wire response is re-read and hash-bound before ingest. Ingest uses the original bootstrap/CLI and original acceptance/confirmation checks. Skip, rejection, timeout, interruption, missing commit or other UNKNOWN authorize only read-only reconciliation and never another dispatch.

The runner checks only outbox commits after first floor6662, with existing bounds:2000 commits,8192 rows,2MiB per row,8MiB total and5s SQLite progress deadline. JSON-decoded escaped008 references also reject. This is interval noncompetition evidence, not all-history task/claim/result absence. No baseline.boolean, nonexistent index,55.7MB projection scan or629MB results scan is required.

Main explicitly confirmed that it is the only008 issuer, Cloud is receipt-only/no Windows dispatch, other agents have no Hub task authority and Dots only coordinates/reads. Qualification is limited to that responsibility boundary. The CLI reads the task projection and skips known IDs, but its research admission_guard does not lock observability tasks. The preserved other-writer/stale-projection counterexample therefore remains valid outside this scope. No global task_id atomicity is claimed or newly implemented.

## Independent Tests

Thirteen affected-flow tests passed under an offline audit, using the actual pinned poolgate code, real local SQLite/lock/files and fake transport. The complete dryrun -> ingest -> collector fixture succeeds without any baseline receipt, retains original failed files, produces a bound r2 capture and does not mutate its ledger during collection. Negative cases cover current pool refusal, post-floor registration/claim, generation drift, shared-lock contention, old input, original ingest presence, repeat r2, interrupted/timeout transport, dryrun actual commit, dryrun intent/stdout tampering and skipped ingestion. No socket/subprocess/native execution occurred; audit denial list is empty. Builder26 tests are separately retained and not counted as independent tests.

The earlier13-case runner2261626b test and synthetic baseline are retained under pre-simplification and are not the final qualification. The first local fixture run failed because its copied old review still named the production root; fixing that fixture root/hash binding did not modify candidate logic or bypass validate_review.

No live008 call, SSH, publication, provider/model invocation or production write by this reviewer. Financial authority, Hermes/Registry signatures, resource grants and actual native success remain absent. Main must still observe current live gates and collect the actual inner result separately.
