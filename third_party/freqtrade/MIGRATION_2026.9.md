# Freqtrade 2026.9 isolated candidate

This is the original Source24 Cloud task's bounded vendor migration on `codex/source24-loader-offline-20261003`. Mac owns Hub/Worker installation and integration; Dots coordinates applicable independent review/governance. No production installation, Worker claim, trading, research admission or accepted resource is inferred from this package.

Official `releases/latest` and the release page were freshly read on 2026-10-07: stable tag `2026.9`, not draft/prerelease, published 2026-09-29T17:06:05Z. Its exact commit is `1f394eaebc2f46a83d26971388628707802f8602`. Historical project upstream was `2026.8` / `9f10e357a93c1dcf10c2a2b367659214d89c073e`. Source: <https://github.com/freqtrade/freqtrade/releases/tag/2026.9>. `upstream.json` fixes both identities, source hashes and test fixture Git blobs. It does not declare a new installed production path.

## Patch review

| Existing project behavior | New upstream comparison | Candidate |
| --- | --- | --- |
| Validate normalized order ID/symbol/side/status and finite quantities against persisted intent; nondecreasing fills, conserved remaining, full closed fill and zero rejected fill | No equivalent guard; startup still hands exchange observations to update_trade_state | Original validator unchanged, including Decimal tolerance and stoploss side exception |
| Refuse live startup when reconciliation is skipped, order is orphaned, or exchange/quantity observation is unresolved | Startup reconciliation unchanged; InvalidOrderException still synthesizes canceled status for an old order | Original reconciliation function unchanged; no inferred cancellation/recreation; update uses the validated response |
| Keep reconciliation pending on partial progress or failure; suppress cancellation during cleanup while pending | Cleanup now also checks Trade.session before cancel/check operations | Project pending guard nested inside the new upstream session guard; both protections retained |

Original patch applies to its old commit, but fails on 2026.9: new `LiquidationDistance` and cleanup layout changed its anchors. This failure is retained in `tests/original-patch-check-new.txt`. The regenerated patch applies exactly to the fixed new bot source. Tests reverse only the validator/import, reconciliation replacement and pending cleanup guard and require the rest of the upstream AST to be identical. The validator and reconciliation AST are identical to the original patched version. No other upstream behavior is edited.

Both `requirements.txt` and `pyproject.toml` are copied byte-for-byte from the fixed new upstream, not manually merged. Dependencies now include pandas3.0.6, ccxt4.5.84, SQLAlchemy2.0.54, TA-Lib0.8.0 and cloudpickle3.1.2. Dependency installation/ABI compatibility is not proven by these files or the tests.

## Isolated behavior evidence

From this directory run:

```text
python -B -m unittest discover -s tests -p test_startup_reconciliation.py -v
```

17 selected tests passed on Cloud Python3.12.14, with no whole-package Freqtrade import/constructor or dependency installation. Tests apply the patch to hash-bound upstream source and execute selected original function bodies. ORM, exchange, RPC and environmental boundaries are explicit synthetic doubles. Python socket.connect is blocked; no model/Provider/Worker/live database operation is used. These are candidate behavior tests, not live exchange acceptance.

Cases cover valid open/full fill/partial cancellation/expiry/rejection and stoploss routing; missing/mismatched identities/status/quantities, NaN/Infinity, shrinking/overfilled quantities and tolerance boundaries; disabled/orphan reconciliation; unknown old orders and sanitized failure; partial progress and DB update failure; empty inventory and dry-run; retained no-session cleanup; real update_trade_state consuming the validated response without refetch. Actual upstream worker.run/_worker/exit, start_trading and main.main function bodies demonstrate unresolved startup reaches CLI exit2, no running throttle or cancellation. Negative controls show unpatched 2026.9 still skips disabled reconciliation and infers cancellation for an unknown old order.

The first 16-test run had one test error: its AST reversal selected the unrelated cleanup EMC Boolean guard. The test locator was corrected and an explicit upstream counterexample added; no candidate change was needed. Both output files remain. `verification.json` also records a local metadata-script SyntaxError before execution, subsequently corrected. No failure is overwritten.

## Actual integration and compatibility dependencies

Mac reports isolated installation of the fixed new commit, without changing production pointers. Cloud has not validated that environment. Installation must use the exact commit and this project patch; the current Worker132 installer follows mutable stable and can fall back to develop, so it cannot prove this candidate identity. Mac retains installer/runtime write ownership.

`runtime/worker/qf_native_execution_contract.py:88` requires `runtime_version == contract['freqtrade_version'] == '2026.8'`. This frozen contract is intentionally unchanged. A 2026.9 execution under that contract must fail rather than changing the old version field or asserting compatibility. Any new research contract needs explicit versioned construction/validation and applicable independent governance; this package does not create one.

The existing material producer and strategy_frontend use an independent 2026.8 venv. Their actually loaded interpreter, dependencies, patched source and full-material/time-semantics relationships require cross-version qualification before repointing. The previous 2026.8 time-semantics conclusion remains tied to its fixed source, with its actual three-file installed-source binding still unreceived. The upgrade neither completes that binding nor retroactively changes old evidence. New informative merge/decorator/timeframe sources must be bound to actual 2026.9 loading before adopting an equivalent conclusion.

Real Hub/Worker package import/constructor, actual Python3.11 dependency ABI, SQLite/SQLAlchemy state migration, normalized CCXT observations, restart/rollback, running OS protections and current applicable acceptance/resources remain onsite dependencies. Preserve the old installed source/venv and database before-images through the original onsite recovery procedure; this note performs none of those operations and does not authorize a live replay.

SDK R7 refusals stay stopped; expired special fee permission is not renewed; financial HELD and historical fees UNKNOWN remain. 001 remains unchanged, 002 unreleased. Research successor12 inventory/expiry is not maintenance resource proof. Worker native maintenance claim/lease was not established by Cloud. No merge, deploy, queue change, signing or paid call occurred.
