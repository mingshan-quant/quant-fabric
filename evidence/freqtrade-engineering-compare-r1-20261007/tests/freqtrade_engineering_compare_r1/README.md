# Engineering micro comparison, r1

This candidate compares fixed synthetic strategy vectors and twelve LocalTrade
calculation cases in separately bound 2026.8 and 2026.9 installations. It never
starts FreqtradeBot, an exchange object, a backtest CLI or a database-backed
Trade. The funding reprocessing probe executes one hash-bound original AST
fragment, not a complete update_trade or startup reconciliation.

## Controlled Worker integration ABI

```python
from runtime.worker.qf_freqtrade_engineering_compare import run_comparison
receipt = run_comparison(
    runtime_records, workspace_root,
    run_name="qf-ft-engineering-<unique-id>", timeout_seconds=90,
)
```

For the existing handler adapter, `run_comparison_request(request,
runtime_records, workspace_root)` accepts exactly schema
`qf_freqtrade_engineering_micro_request_v1`, input_id
`synthetic-hourly-96-cost-v1`, run_name and timeout_seconds. The request cannot
choose Python, source root, argv, strategy, cost or audit records. Records and
workspace are handler-owned arguments. The function does not register a task
type. Worker currently has no arbitrary_script type; using this candidate
requires a legitimate controlled operation integration, not script fallback.

`runtime_records` is a list of exactly two trusted installation audit records
selected internally by the existing Worker handler. Each record has exactly
`version`, `python`, `python_sha256`, `source_root`, `sys_prefix`. Versions are
2026.8 and 2026.9; paths are absolute; the binary SHA256, resolved venv prefix,
three installed core sources and final loaded dependency versions/origins are
checked. The venv invocation path is preserved: resolving its binary does not
replace the venv entry in argv.

The handler must obtain these records from its qualified installation binding,
not from task JSON or a requested executable. A self-declared matching binary
hash is not executable admission or a resource grant. This candidate adds no
allowed Worker verb, registration, queue, installation, command selector or
production qualification. Actual Windows interpreter/source/prefix/dependency
records are still required; Windows 2026.9 was not installed at this checkpoint.
SYSTEM PATH lacking Git does not affect this API: it verifies fixed installed
files, not a mutable branch or Git executable.

There is no parent CLI. The only CLI is the fixed internal child ABI:
`<bound-venv-python> -B -I <module> --child <new-slot/capsule.json>`.
The parent supplies this argv, a fresh synthetic home, cleaned environment and
a shared 1–120 second deadline. The child refuses network/nested-process Python
audit events, private configuration reads and writes outside its new slot.
These Python checks do not prove native-code or OS confinement. The existing
caller must independently provide no network/exchange access, private roots
inaccessible, and read-only installation/project roots plus the new writable
evidence directory. This is not a replacement for the Mac's OS qualification.

## Fixed input, output and limits

- 96 synthetic hourly candles starting 2000-01-01 UTC. No research original,
  task ticket, old001 data, API metadata or authoritative market snapshot is used.
- One owned fixed strategy; direct indicator/entry/exit methods only. Strategy
  signals are not entries executed by Backtesting or exchange orders.
- Long/short, leverage 1/3, funding -0.25/0/+0.25, base amount 1, fee 0.001 per
  price-notional leg. Independent Decimal diagnostics apply signed funding once.
  Native absolute and ratio results are retained without real-return claims.
- Installed profiles pin official commits 9f10e357a93c1dcf10c2a2b367659214d89c073e
  and 1f394eaebc2f46a83d26971388628707802f8602. Dependency pins are explicit;
  an unobserved Windows profile must not be made compatible by weakening them.
- `cache=none` means no Freqtrade persistent backtest cache is consulted. OS
  page cache is UNKNOWN. This micro implementation has no backtest cache loader.
- Each child persists result.json, stdout.txt and stderr.txt. Parent receipt.json
  records PRECHECK/PREPARED/RUNNING/PID before collection, result hashes/sizes,
  measured wall/CPU/strategy/calculator times, OS process peak if available,
  and new-run-directory bytes/file count. Missing Windows peak remains null.
- Output limits are 65536 bytes per raw stream and 131072 bytes per report;
  post-exit checks catch fast oversized output. New directory postconditions
  reject symlinks, over 64 files or over 8MiB. External OS storage limits remain
  a caller qualification, not a proven hard disk quota here.
- Exit0 plus incomplete/wrong result, source drift or cost mismatch yields HELD
  before a second runtime. Timeout preserves evidence and does not retry.
  Unconfirmed termination yields UNKNOWN with PID and blocks the next slot.
  Existing run directories are never overwritten or automatically deleted.

COMPLETE_ENGINEERING_ONLY describes only this limited comparison. Neither
vectors_equal nor synthetic_cases_equal constitutes full backtest, daily
capacity, financial acceptance, Hermes signing, research admission or production
adoption. The synthetic test doubles do not establish installed performance.

## Cloud verification and follow-on

`python -B tests/freqtrade_engineering_compare_r1/test_compare.py`:
The selected tests run on Cloud Python 3.12.14; exact counts/times/native chunks
are recorded in cloud-test-result.json. Parent launcher tests
use explicit doubles; the standard-library audit probe starts one isolated
local Python process, no Freqtrade or provider. Cloud has no Freqtrade or
SQLAlchemy installation. No actual 2026.8/2026.9 comparison has run here.

The existing offline launcher was inspected but requires an authoritative
exchange metadata snapshot. Synthetic metadata must not impersonate it.
See BACKTEST_CORE_FOLLOW_ON.md for the real core successor entry and its
remaining fixture/qualification requirements. Live startup risks R1/R2 remain
held as previously recorded; this candidate does not repair or qualify them.

Same original Source24 Cloud task/branch; no new card, claim, budget, model call,
Worker dispatch, production write or request002. Financial status remains HELD;
historical fee UNKNOWN is not converted to zero.
