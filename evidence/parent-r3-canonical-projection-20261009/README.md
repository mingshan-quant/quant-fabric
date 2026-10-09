# R3 actual canonical projection counterexample

Observed 2026-10-09 21:05:47 Asia/Shanghai (13:05:47 UTC). Main integration
did not modify the original Cloud implementation, canonical records or claim.

- R3's 14 tests passed on the actual Hub venv. Its historical selection then
  failed `historical_parent:canonical_claim` after 15.17 seconds.
- The installed read-only `canonical_program_rows` returns two legitimate
  projections for task `economic-loop-btc-turnover-20260919-throttle12-001`,
  claim `82c743fe37c544e791debb76343c3309`, commit 3969: `claimed` and `running`.
  Later commits retain the same claim: 3970 renewal, 3973 completion and 3975
  terminal release. The descriptor's 3969 identity is not erroneous.
- Evidence 3972 is unique, VERIFIED and runtime-identity matched. The
  `len(claims)==1` check at R3 lines 655-662 mistakes the two projections for
  an ambiguous claim. A revision must authenticate the actual claim event
  and reject contradictory custody, not silently accept arbitrary duplicates.
- No new model request, grant, research, deployment or acceptance occurred.
  Original failed R3 and earlier probe-path failure remain recorded. The
  diagnostic's initial venv alias was absent from the sandbox; resolving the
  existing installation outside the sandbox fixed only that diagnostic path.

The full small diagnostic preserves key names but excludes lease tokens,
source request bodies, account secrets and databases. Original Cloud owns the
affected implementation repair. Main owns the subsequent onsite verification.
