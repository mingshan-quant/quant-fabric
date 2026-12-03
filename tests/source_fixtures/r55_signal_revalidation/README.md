# R55 no-create signal revalidation fixture

This is an importable offline lifecycle prototype plus reproducible counterexamples, intended for `tests/source_fixtures/r55_signal_revalidation/` in the existing PR. It changes no production modules and cannot issue an order.

## Run from the repository root

```sh
python tests/source_fixtures/r55_signal_revalidation/run_regression.py --source-root . --output signal_result.json
```

The runner requires an explicit source root and verifies Git blob IDs before importing original code. It does not fetch, guess or silently skip a source check. The source root may be a frozen checkout separate from the candidate checkout.

Frozen reference: `aba415319ming/quant-fabric@c6f467f3db52e605e2b6016af286c44bfa34cc46`. Complete original-source import dependency list:

| Original file | Git blob |
|---|---|
| executor/account_native_client.py | c1a980b1e9ab15881690b50388a48638ef914bb9 |
| executor/daily_probe_ctl.py | 4977d6dda8031e84d4496bd71f07bb7cbeee5ddb |
| executor/position_policy.py | e1cb2a1870ab6bd61fec84f600f55180ee60b1b5 |
| executor/execution_environment.py | a83c22bf9ce5054b32873614964fc4f1f625057d |

The runner and all prototype tests need only Python's standard library. The original check instantiates the actual pinned `WorkerPermit` on a temporary TEST SQLite journal, then proves it terminalizes an unsubmitted request after the original 60-second TTL. It makes no exchange/network calls. The rest of the tests exercise this candidate and an in-memory example of the required original-writer CAS.

## Consumer and scope

Import `revalidate_entry` from `signal_revalidation.py`; `fixture()` in `test_signal_revalidation.py` is the exact input example. Supply the trusted original no-create/account facts and the already-frozen rule evaluator. A valid opportunity after 60 seconds can yield a new traceable attempt, with origin/evaluation/attempt times distinct and all original deadlines preserved.

The output is always `executable: false`. The original writer must atomically claim one successor and run its current full native plan/permit/order checks. This helper validates the fixed base-quantity target upper bound, but does not reproduce native direction, amount/price/notional, leverage, margin, stop/liquidation or venue-filter validation. No production consumer has yet been connected.

Current same-pair adjustment needs an adapter and is reported as `ADAPTER_REQUIRED` with its residual quantity. Partial fills and confirmed cancels are separate branches; this fixture only renews a proven no-create predecessor. The current cost envelope binds the actual frozen contract's required checks, and does not assert that live slippage/funding predictions exist. No per-trade return forecast or universal gross-edge hurdle is introduced.

A verified Gate `NO_CREATE` terminal receipt remains usable at its original timestamp; it is not refreshed or aged out. Current account/market/ledger facts and nonterminal absence observations retain their separate freshness checks. A new package/opportunity continues through the existing strategy/candidate entry path; expiration here only ends this old-target retry branch.

See `signal_independent.md` for the pre-opinion freeze and falsifiers, and `signal_integration.md` for the exact production call sites and remaining consumer work. The prototype and synthetic tests do not prove any reported 09:00 request was still valid or any real profit was recovered.


## R55 publication layout

The reviewed algorithm is published unchanged under `executor/opportunity_revalidation.py`. No production caller is enabled. The runner loads that exact file from `--candidate-root` (default: this checkout root), separately from the frozen original sources supplied by the other arguments. Use the runner; direct unittest discovery is not the publication entry point.
