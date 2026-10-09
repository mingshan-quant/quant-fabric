# Fixed BTC/1h FT2026.8 export candidate

Status: **PARTIAL_EXPORT_BOUND_IMPLEMENTED_NOT_ADOPTED**. This is author preparation for independent review, not source acceptance, a task allocation, a D-budget admission, or a new economic result.

## Delivered

- `candidate/fixed_export.py`: one fixed strategy/input binding and an explicit original export-call hook. No production/Worker/Cloud-cost source was changed.
- The original installed FT2026.8 public source was obtained through read-only `cloud-hub-01:443`; six files / 109037 bytes are frozen under `sources/engine`. Windows installed-byte equivalence remains unobserved.
- `python3 -I -B test_fixed_export.py`: **15/15 passed**. Original serializer/export function bodies were executed against explicit local JSON/Feather shims, not a backtest or a native codec qualification. See `TEST_RESULT.json` and `TEST_OUTPUT.txt`.
- `RESULT.json`, `FIXED_INPUT_FACTS.json` and `MANIFEST.json` contain program-computed identities/arithmetic. The first unsuccessful source-fetch attempt is retained.

## Proven Bound, Not Whole-Task Permission

The fixed export boundary allows one archive (32 MiB), its metadata (1 MiB), latest pointer (4096 B), and two attempt/result receipts (4096 B each). Total file logical cap: **34,615,296 B**. Archive central-directory bytes are included. At a hypothetical 4096-byte allocation unit, the sum of rounded file data is also 34,615,296 B; this is not an observed volume value or a whole-NTFS allocation guarantee. Actual directory/MFT allocation, filesystem policy, old risk and other task writes remain outside this subtotal.

The archive permits only the original selected stats/config/strategy/market/wallet members (at most five), with a 32 MiB per-member buffer cap. Signals, extra strategies and an unselected parameter sidecar are rejected. The original function body, numerical statistics and serializer are retained; 1001 trades remain 1001 and are not converted into cashflow acceptance. Historical 242 trades are not used as a future maximum. The 120-bar preview is not the full input: fixed OHLCV/mark each have 9984 rows and funding has 1248.

Writes are create-only, attempt-local, and never remove an old failure. A retained intent prevents automatic replay after a partial write or restart. An injected 13-byte failed archive remains preserved. An in-memory serialization/cap failure does **not** preserve a complete economic result; its receipt explicitly says `complete_result_preserved=false`, with no refund or automatic rerun. No source is truncated into a purported valid result.

This cap does not bound RAM, runtime, complete Worker logs, control/evidence JSON, all cache/temp paths, or the whole task. Original `orjson.dumps` and Arrow can allocate before a sink write. The original 2,000,000,000 B business-day persistent/allocated net-growth rule and existing HELD state are unchanged; no new boolean releases them.

## Exact Interface Decision For Main

Source evidence: original Worker `_prepare_deterministic_validator_metadata` (W:5915-5928) supplies only offline metadata environment fields; `sources/worker/qf_freqtrade_offline_launcher.py:10` installs those and then calls `runpy.run_module`. It has no task/claim/reservation input. Therefore this candidate does **not** pretend its hook is already connected.

The candidate callable is `FixedExport(task, manifest_raw, expected_input_sha256, export_root, strategy_file)`, followed by `install(backtesting_module, storage_module, boundary)` before the original `Backtesting.start()` call. `install` verifies five engine source pins and that the original callsite is unchanged. It does not execute the engine or supply authority.

The smallest parent integration decision is how the already-authorized parent passes its verified canonical input digest, the selected manifest/task identity, existing owned run directory and materialized strategy path to that child, after its original claim and D RESERVED/STARTED checks. The future actual task ID must come from that parent; the tested task ID is explicitly a fixture. Do not add a task-controlled `enabled=true`, infer permission from these receipts, or accept arbitrary paths. This carrier and actual launcher import binding are **not implemented** here; request Main's interface choice before changing either original source. Default existing structured backtests are untouched.

Before adopting that one-task hook, inspect the resolved task config (not the full machine) for `logfile`/custom `log_config`, and bind its exact selected paths/config bytes. The current hook checks export-time config and cannot prevent earlier logging or temp writes. Actual allocation unit and the remaining known Worker producers in `PRODUCER_BOUNDARIES.md` must be accounted for by the original D consumer, without inventing a global writer platform.

Only this directory was written. No Provider/model call, economic rerun, new task/grant, Windows dispatch, production write or source publication occurred. Read-only SSH was limited to public installed source/version evidence.
