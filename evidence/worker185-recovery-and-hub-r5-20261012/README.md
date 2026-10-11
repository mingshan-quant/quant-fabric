# Worker185 Recovery and Hub R5 Actual Evidence

Business time: Asia/Shanghai, 2026-10-12. Original UTC is retained in each receipt.

## Actual Outcome

- The original 04:36 dryrun failed at `durable_not_converged_idle` before its DB and business intent. A public-source traceback reconstruction exactly matches the original 1532-byte stderr SHA. The old UNKNOWN record remains unchanged.
- One independently reviewed, same-task dryrun recovery completed at 05:38. Its original result is `RETURNED_CONFIRMED`, with no commit. This recovery creates no new ingestion or research authority.
- The unused original engineering ticket then ingested `qf-r10r2-claimed-preflight185-v7-20261012-001` at canonical commit 7561. Worker185 naturally claimed it at 05:43:23, renewed its lease, and returned at 05:43:47. Result commit 7565 is **failed**, with verified producer identity and matching lease fence. Failure: `TERMINAL / UNMAPPED / AttributeError`. Engine and admission remained false. Terminal release is recorded at 7566/7567.
- Hub R3, R4 and R5 actual failures are preserved separately. R5's single read failed at `CANONICAL_LEDGER / STREAM_SCAN_TIME_BOUND`; no complete terminal snapshot, API deployment or resource grant is asserted.

## Ownership and Next Action

Main retains onsite integration. Original Cloud task `01a0fea2-92db-7268-a6ac-326d6661102f` received the R5 actual counterexample and owns the Hub/API reader repair. Original Worker185 implementation owner received the native terminal exception for bounded source diagnosis; no duplicate task, new Worker package or reinstall has been authorized by these receipts. Independent review is separate from implementation.

Cloud fixed Hub R5 at `d3ea5e937a2ca105a0ee9ac44eb77b5d4bd0b352` and API R5 at `b257a0e47590a98755ca35fc3ef11db9c621a36e`. The latter's 148 files were received exactly, reusing 82 pinned originals. Its production adoption remains pending.

## Evidence and Limits

`CUSTODY.json` indexes exact source identities. `actual-ingest/CANONICAL_CAPTURE_2.json` contains the bounded task/claim/result projection. Original private result bytes remain on Hub at its indexed path; credentials, raw DBs and actual stderr are not exported. Reconstructable public trace files are hash-referenced rather than duplicated. The classifier source and original reconstruction identities are retained.

Formal Freqtrade remains 2026.8; 2026.9 is still a candidate. New economic results and new grants in this stage are both zero. The engineering observation is not a market result, full-D qualification, unattended research proof or profitability evidence. Google01 and Obsidian coverage require their own readback receipts; this Git save does not prove them.
