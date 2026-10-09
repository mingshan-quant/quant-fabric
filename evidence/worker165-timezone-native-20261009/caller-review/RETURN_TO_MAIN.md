# Worker165 R3 Exact Task Query Independent Review

Verdict: QUALIFIED_EXACT_WORKER165_D_READONLY_ONCE. No blocking findings in this SQL delta.

## Fixed Identity

- Candidate: `worker165-d-once-bound-r3`; MANIFEST SHA256 `a7271220bde73075819b734b708d3ee7ce1a8bfcd668dd0d4e059a756c4ba4a3`, all 31 files / 243704 bytes verified before snapshot and again before sealing.
- Caller SHA256 `8b1069e06ab9eed2a5d6b1f23327c101a366b93d8852acfada7745c8fb16d42c`.
- Only `existing_task` differs from the previously qualified bound caller. AST outside that function and the five other runtime material files are unchanged. Previous source, owner, generation, publisher, full caller 20 tests and binding 5 tests are reused, not rerun.
- This directory's `REVIEW.json` is the new technical receipt for these six runtime files. It is not a Hermes/Registry signature or a resource/research/Provider grant.

## Reviewed Semantics

1. `d_once.py:154` uses exactly Main's measured parameterized SQL and parameters: canonical `/opt/quant-fabric/14_ledgers/tasks.jsonl`, exact top-level `$.task_id`. No LIMIT, new index, timeout extension/reset, state/type filter, projected filter or commit-range filter.
2. An exact canonical task row blocks regardless of pending/running/failed/completed status, conflicting task type, or whether projection has occurred. `fetchone()` is after exact SQL matching: it cannot hide a later exact match behind substring collisions. Other-ledger same-ID references are not direct task creation and are not promoted to a new prerequisite. This does not certify orphan references as healthy.
3. The original ingester snapshot `sources/safe_task_ingestion.py:241` reads only TASKS into `latest_status_by_id`; `:1295` holds `admission_guard`, `:1312` skips an exact previously seen ID, and `:1345` submits TASKS records through the original canonical consumer. R3 keeps an additional canonical-outbox check that includes committed/unprojected tasks. It does not replace the original locked ingestion gate or claim a transaction across precheck and ingestion.
4. Nested IDs, different path/case, prefix/suffix, non-string IDs, NUL/zero-width suffixes do not match. Escaped JSON string values resolving to the exact ID do match. A malformed authoritative row or unavailable JSON function raises before intent/CLI; interruption likewise does not become a false absence. Matching already means refuse, not a full historical integrity certificate.
5. `d_once.py:176-189` still checks current snapshot and canonical state before creating intent. `:147`, `:167`, `:193` and `:247` preserve previous-attempt refusal, same-review dryrun binding, second snapshot and original invocation lock. No retry policy or original task identity changed.

## Evidence and Tests

- Independently executed 6 frozen author SQL tests + 3 independent tests = 9 PASS, zero failures/errors. See `TEST_RESULTS.json`, `TEST_OUTPUT.txt`, `test_sql_independent.py`. All SQL databases are in-memory or local isolated fixtures. Audit guard recorded no network/subprocess/production-access/outside-write attempts.
- Main's actual Hub receipt is preserved byte-for-byte: `D165_EXACT_TASK_DOMAIN_ACTUAL.json`, SHA256 `5369844a30434ec5e13556f1a6f728d8bda6cde45c2f9408052fc5906b8cab73`. At ceiling 6843, original 5-second bound, measured 0.08194014098262414 seconds, zero matched rows/payload bytes. This is not zero scanned rows, an index lookup, a cold-read result, a future performance guarantee or a new reviewer-run Hub query.
- R2's `D165_TASK_DOMAIN_ACTUAL.json`, SHA256 `7013e7cacb86bed3f1b7c424442819eb145fc115a70737b5a968980dae369679`, remains historical: 5496 rows / 38174142 bytes / 4.966806484007975 seconds under 5 seconds. R2 receives no performance closure.
- Original pre-intent interruption remains preserved in `D165_DRYRUN_PRE_INTENT_FAILURE.json`, SHA256 `7cb66886afdf0a626adcb7c283b7b8b4ac25506aaf39b10efa7fd460eed122ab`. No attempt artifact is removed or reset by this review.

## Exact Next Action

Main may stage the exact R3 six runtime files plus this genuine REVIEW at the original `worker165-d-once` Hub path, preserving `invocation.lock` and all prior artifacts. First confirm no new intent/output/task appeared since the preserved failure; the unchanged runtime guards must still pass fresh165 identity/generation, idle/durable and original CLI gates. Then use a fresh same-review dryrun before the separately authorized unique ingest. No BASE/task rename, automatic replay, increased watchdog or DB index change is authorized.

Actual Windows D execution, present live idle and a covered 06:00/2GB window are not asserted and are not prerequisites for this code-only qualification. The failed164D001 remains failed and is never redispatched. Review activity: zero Provider, network, production reads/writes, real CLI/Worker calls; candidate files unchanged.
