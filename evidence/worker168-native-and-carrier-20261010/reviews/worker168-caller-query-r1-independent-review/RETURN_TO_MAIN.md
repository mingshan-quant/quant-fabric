# Limited GO: Worker168 Query And Pre-Intent CAS Delta

Final verdict: `QUALIFIED_EXACT_WORKER168_D_READONLY_ONCE`; no unresolved blocking finding.
Actual consumer receipt: `../worker168-caller-query-r1/REVIEW.json`.
Receipt SHA256: `6a4f8c9344130fa916d4e564224b206f8b5563c5353a83a59174d78b23ef1678`.

## Exact Scope And Pins

- Candidate manifest: `c858b524fc5cd983f70a418d1d72fa9a49b9e396e49e487b778af9cb30fdeb0a`.
- Candidate caller: `c5452e290d20e7249cd5087871ee6b0f80f2a90aea69ff73b1b988ecbbd40c79`.
- Accepted Main stager: `b146cdce2e25945e98779c1094808b766ea86871c5f3b1a14b8767868b82f320`.
- Prior bound receipt `9a2092d9...` and all original local caller files remain unchanged. Only `existing_task` differs in the candidate; the other five files and task/generation/lock/intent/claim/freshness paths are unchanged.
- Original consumer schema and Main's actual seven-row pre-network construction accept the new receipt. The old receipt correctly rejects the new caller hash.

## Results And Closed Finding

Author query tests replayed 13/13; independent query tests 7/7; repaired stager tests 7/7; consumer checks 3/3. Only author temporary fixture placement was redirected into this independent directory. No candidate test or source was changed.

The initial stager tests had 4 passes and one genuine P2 failure: missing backup/intent directory persistence barriers before first replacement. `STAGER_EXAMINED.py`, `PRE_FREEZE_STAGE_OUTPUT.txt`, `PRE_FREEZE_STAGE_EVENTS.json`, `STAGER_FINDING_P2.md` and `INTERIM_DECISION.json` preserve that state. Main repaired the source; `stager-recheck-r1/` records the passing retest, including fsync failure before any replacement and the final result-directory barrier. The final decision and receipt supersede the interim HOLD, not its evidence.

Fixed-snapshot full-history traversal, key ordering, boundary duplicates, malformed canonical JSON, page exhaustion, aggregate deadline and pre-intent exception propagation were verified locally. Each segmented query has a 5-second VM/post-read deadline; the operation has a 30-second total and 128 metadata pages of 128 rows. This is explicitly not a claim that the entire traversal remains capped at five seconds, or that SQLite VM interruption preempts every OS I/O wait. Incomplete/late/error reads do not become absence.

Main's pinned readonly observation at snapshot 6946 returned false in 4.757174742s on this exact caller. It proves that one query observation only, not current absence, future timing, deployment, dryrun success or task execution. Reviewer performed no Hub measurement.

## Main May Proceed

Use the exact accepted stager for same-directory, same-task CAS under the original nonblocking invocation lock. All eight dryrun/ingest attempt files must remain absent and all seven old hashes must match. Preimages and migration intent are durable before replacement; partial replacement fails receipt qualification; an incomplete migration is reconciliation-only, not automatic retry or rollback.

Subsequent separately authorized original dryrun/ingest must pass the unchanged live pins, identity, Owner/scope, original lease/fresh-idle gates and no-prior/UNKNOWN protections. No future diagnostic result was required for this source review. No Worker package review was repeated. This is not research/Provider permission, Windows write qualification, Registry/Hermes signing or a grant. No network, deployment or task dispatch occurred here.
