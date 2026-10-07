# Explicit 2026.9 native-facts contract candidate

This change writes only `runtime/worker/qf_native_execution_contract.py` and this new directed test/evidence directory. `local_worker_client.py`, `qf_freqtrade_staged_upgrade.py`, the Hub copy and original Freqtrade patch are untouched. The original Cloud engineering context continues; no native governance card, claim, lease or resource is created or inferred.

The old `check_execution(...)` entry keeps its original public signature and strict 2026.8 version requirement. Its complete output is compared with the fixed original for a synthetic valid trade and 15 altered/unsupported cases plus four runtime-version cases. The legacy cashflow implementation and contract remain byte-for-byte unchanged. The old entry still rejects 2026.9 even if a new profile is inserted in params.

The new `check_execution_v2(...)` is explicitly opt-in. It requires an exact `execution_contract` dictionary:

```json
{
  "schema": "qf_native_execution_contract_v2",
  "freqtrade_version": "2026.9",
  "source_commit": "1f394eaebc2f46a83d26971388628707802f8602",
  "freqtradebot_sha256": "74b5acdce9e60e94b00161c17d73813fb38b94b157c0caf4a03fb7cb86ca8294"
}
```

`runtime_version` and `runtime_identity` must be acquired by the existing bound runtime audit, separately from task/config declarations. runtime_identity must contain matching freqtrade_version, source_commit and freqtradebot_sha256. Missing identity is UNKNOWN; drift and contradictory native version are MISMATCH. The task's separately constructed cashflow request must explicitly name 2026.9, rather than reinterpreting an unchanged 2026.8 request. This pure checker compares provided facts; it does not authenticate their acquisition, archive custody, task or installed generation. No future acceptance/signature is a construction requirement.

Strategy bytes, metadata/run_id, dimensions, seconds versus milliseconds, requested windows/settings/balance, trades and summary checks retain their existing logic. Actual 2026.9 upstream exports do not populate a native version as a substitute for runtime audit. The exact upstream generate_backtest_stats body is exercised with synthetic statistics/data boundaries to verify metadata seconds and its absence of a runtime-version fallback; a full upstream package/backtest is not executed.

The fixed old/new optimize_reports.py, bt_fileutils.py, backtest_caching.py and upstream test_optimize_reports.py are byte-identical. Their original source and original export test were read; the upstream integration test suite was not run. In trade_model.py, update_trade now avoids overwriting an existing order.funding_fee when a filled order is reprocessed. The new source also adds delete_custom_data. Equal field layouts are not a proof of equal cashflow or same-price execution.

Consequently the new entry NEVER invokes the 2026.8 cashflow calculator, even when an old contract is supplied. It returns a distinct `qf_native_cashflow_not_qualified_v1` diagnostic: status UNKNOWN, complete=false, valid=false, totals=null, observed/declared counts=null and no emitted evidence. This does not mean fees=0 or no trades occurred. `cashflow_qualification=NOT_QUALIFIED_FOR_2026.9`, fee observation remains UNRECONCILED and formal_acceptance=false. A legacy VALID cashflow summary is rejected; matching a held diagnostic is consistency only. Full cashflow support requires a separately qualified versioned cashflow consumer, outside this current single-file write scope. It is not silently implemented by changing a version string.

Run only these new directed tests:

```text
python -B -m unittest discover -s tests/freqtrade_native_contract_v2 -p test_contract_v2.py -v
```

14 tests passed in 0.084s on Cloud Python3.12.14. Fixtures are explicitly synthetic, not actual market/Worker export or acceptance. Imports are selected stdlib-only contract modules, with the fixed unchanged cashflow module; no Freqtrade constructor, model, network, Worker, production database or economic execution. Source fixtures are individually hash-bound in SOURCE_INDEX.json. No old suite was rerun.

## Inputs still requiring actual onsite comparison

Mac reports isolated frontend strategies, Feather timestamp/missing-column rejection and old-SQLite/new-write/old-readback checks with production pointers still old; this Cloud task has not independently consumed their raw results. Worker comparison needs the actual losslessly decoded export/metadata, same archive strategy bytes/hash, requested params under a distinct new schema, bound runtime audit version/commit/actual patched bot hash, and original execution time envelope. No actual Worker backtest archive/result was supplied to this Cloud write scope. Do not fabricate equal profits, fees or prices from synthetic tests.

Mac keeps caller/staged-upgrade wiring and actual environment ownership. Dots retains applicable independent review and original governance acceptance. The pure checker does not qualify the original order patch for live use. Mac relayed independent Lagrange counterexamples against frozen 2b6bd68: (R1) pre-reconciliation startup failure with Trade.session may still reach cancel_all_open_orders in cleanup because pending is unset; (R2) a first terminal entry may trigger downstream cancel_stoploss_on_exchange before a later unknown stoploss is observed. These are inherited risks; original 17 tests mocked downstream effects. This notification is recorded as reported, not as a full independently read review packet. The original patch and failures remain frozen; bounded patch follow-up and a fixed original review are separate from this native-contract transaction. Import/material reading is not a live adoption acceptance.

No Worker/Hub production changes, provider calls, signing, queue/resource mutation, financial authorization or 001/002 action occurred. SDK refusals remain stopped, prior fees UNKNOWN and financial HELD. Old Source24 native card t_9174d027 is not an applicable upgrade governance identity. The reported doctor task belongs to doctor scope, not patch independent acceptance.
