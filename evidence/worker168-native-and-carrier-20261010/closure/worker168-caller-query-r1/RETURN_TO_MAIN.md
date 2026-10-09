# Worker168 canonical task read-path candidate

**Ready for Poincare's narrow independent review; no new caller qualification is issued by this author.** `candidate/` contains the original six files with only `d_once.py:existing_task` changed. `TASK`, input, generation, ROOT/BASE, rights, original CLI, claim/fresh-idle gates, invocation lock, intent/result handling and collector are unchanged. No Hub/production write, deployment, task issue, signature or Provider call occurred here.

## Read-path change

- Use the original `common.database()` read-only transaction and preceding `ceiling()` read. They establish one SQLite snapshot. This function neither commits nor reconnects between pages.
- Force the existing unique `(commit_seq, ordinal)` index. First metadata page has **no WHERE/floor predicate**; later pages use strict tuple `>` and `ORDER BY commit_seq, ordinal LIMIT 128`. Negative/old keys, ordinal siblings, every status and both projected/unprojected records remain included.
- Fetch only `commit_seq, ordinal, ledger_path` in metadata pages. For exact canonical tasks-ledger keys, a bounded `VALUES` table `CROSS JOIN`s unique-index point reads. Only those payloads enter `json_extract`; CASE also guards the ledger comparison. There is no JSONL replacement, broad LIKE, new index, schema write or OFFSET scan.
- Every index/metadata/payload read retains a 5-second VM deadline and a post-read deadline check. The read has an additional **30-second total budget / 128-page maximum**. Interrupted, malformed canonical JSON, invalid key/index, incomplete coverage or deadline exhaustion raises an error. A full final budget page is never converted into `existing=false`.
- `False` means every row in that snapshot was covered; `True` may return early on an exact top-level task match. On exit the connection is fail-closed for further statements, and the unchanged `invoke()` immediately closes it. No floor/status/projection cut is used.

The original five-second connection watchdog remains unchanged in its pinned source. This function explicitly replaces that one query's execution watchdog with bounded per-segment deadlines under a finite total budget; it is not a claim that the whole operation is still restricted to five seconds.

## Actual source / measurements

The pinned original `safe_task_ingestion.py` (`da3a3e24...`) has `latest_status_by_id():241` reading `tasks.jsonl`, under `admission_guard:1293`, and `task_id_seen:1310`. It provides no exact canonical task index here. Its transaction idempotency identity at 1340 includes source/payload/record hashes, so it is not a substitute for finding the same task ID in unprojected canonical history.

`FAILURE_PRESERVED.json` records Main's original AND-query interruption and subsequent CASE-only 5.0946-second interruption, after floor/before intent. These remain failures. Forced-index CASE later returned false in 4.512453897 seconds according to Main, but this alone is not treated as a durable performance guarantee.

Main's actual receipt `worker168-query-live-20261009T221857Z.json` is copied verbatim into `history/MAIN_READONLY_OBSERVATION.json`: candidate `c5452e290d20e7249cd5087871ee6b0f80f2a90aea69ff73b1b988ecbbd40c79`, UTC `2026-10-09T22:18:52.772287+00:00`, snapshot ceiling 6946, `existing=false`, **4.757174742000643 seconds**, read-only, no dispatch. This is one observation of that snapshot, not a current dispatch permit or a cold-cache/constant-time guarantee. Main performed the Hub measurement; this author did not connect.

## Verification and next action

13 local tests cover exact task semantics, all statuses/projection states, negative/gapped keys and multi-page ordinals, unrelated 3 MB malformed payloads never reaching JSON evaluation, malformed canonical JSON failure, unique-key query plan, fixed WAL snapshot under concurrent append, page exhaustion, deadlines/interruption, original pre-intent failure propagation and AST/unchanged-file identity. These are local SQLite fixtures, not a repeat Hub measurement.

`existing_task_replacement.py` is the exact extractable function. `QUERY_DELTA.patch` and `SOURCE_REFERENCES.json` provide the minimal delta and six file identities. `history/` retains the old caller/review/manifest/staging provenance; the old review is **not** placed in `candidate/` and cannot qualify the new hash. Main can apply the same-location caller/review CAS after Poincare's independent result, preserving old files and invocation.lock and confirming no intent under the original lock. No new task, namespace or retry is proposed. Any future interrupted read still blocks before intent.
