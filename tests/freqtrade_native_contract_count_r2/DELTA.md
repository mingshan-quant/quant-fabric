# V2 native trade-count delta

Base: payload6dcb4a820380c4a6104518833567324637557656 / metadata345b0d19878992b4bed53a67c9f354e365004327. Root independently derived a P2 before adoption; this delta reproduces both cases against the fixed predecessor: native.total_trades=2 and summary=2 with one row, and native.total_trades=true with summary=1. Both predecessor trade_dimensions and result_binding were MATCH. That negative source remains in fixtures/prior_v2.py with its original bytes.

The v2 branch now checks total_trades is present, is a non-bool integer in 0..10000, obeys the original task cashflow request's max_trades (non-bool int1..10000), and equals len(trades). Both trade_dimensions and result_binding call the same check, so Python true==1 cannot produce a matching summary. Missing/null counts or limits are UNKNOWN; wrong types/bounds or contradiction are MISMATCH. The old 2026.8 entry does not execute this new branch and retains its original behavior.

Run only the new count tests:

```text
python -B -m unittest discover -s tests/freqtrade_native_contract_count_r2 -p test_count_r2.py -v
```

Initial8 checks passed; after adding the original task count bound,9 checks passed in0.035s on CloudPython3.12.14. Tests include both actual predecessor reproductions, zero/one/10000 legal boundaries, bool/float/string/missing/negative/oversize rejection, task-bound rejection and affected old-branch output equality. Old14 tests are not rerun. All input/summary values are synthetic; 10000 repeated in-memory rows exercise the count boundary, not independent trades or throughput.

The original 2026.9 cashflow remains UNKNOWN/totals=null and formal_acceptance=false. No prices/cost/funding calculation, Worker/Hub run, Provider, claim, resource, signature, production write or 001/002 action is added. Mac's caller/installer write surfaces and the live order patch are unchanged. The two inherited live effects remain held separately. New/old isolated engineering comparison runner is a distinct subsequent write surface, not part of this fixed delta.
