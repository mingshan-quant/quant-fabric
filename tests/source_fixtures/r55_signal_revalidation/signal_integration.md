# R55 signal prototype: consumption and remaining work

Baseline: `aba415319ming/quant-fabric@c6f467f3db52e605e2b6016af286c44bfa34cc46`.
Independent judgment and falsifiers remain unchanged in `signal_independent.md`.

## What is implemented

`signal_revalidation.revalidate_entry` is an offline pure function that can be imported by an existing trusted consumer. It separates original signal time, current evaluation time and request construction time; preserves original request facts; accepts only a proven pre-create closure; delegates opportunity/cost validity to the already-frozen rule evaluator; calculates original unused target quantity; and returns a traceable, non-executable successor candidate.

Following Root's independent implementation review, target accounting uses **fixed base quantity plus target_revision**, rather than mark-price notional. A price drop cannot enlarge the original target. Current position and confirmed in-flight quantities are signed; opportunity fills and in-flight consumption are cumulative unsigned quantities. Reopening after an already-consumed target requires its own rule/target decision, not a retry that forgets its previous fills. A target revision change is not handled by this old-target retry path.

The prototype covers previously unsubmitted attempts of the kind described in the 09:00 report. It does not claim that all nine actual attempts qualify, and it does not implement the separate partially-filled, confirmed-cancel or opposite-position transition branches. When the target delta implies adding to an existing same-pair position/order, it reports `ADAPTER_REQUIRED` and the exact residual. The current AccountGate's same-pair restriction remains a production integration limit, not a new permanent economic rule.

`current.costs` is a source-bound input envelope for the specific frozen contract. The helper does not presume that live slippage or future funding predictions already exist. The example tests inject declared synthetic costs into a frozen synthetic rule with no per-trade return forecast. Missing extension contracts return `CONTRACT_REQUIRED`; no universal gross-edge threshold is imposed.

## Current consumer contract

```python
decision = revalidate_entry(opportunity, previous_attempt, current, limits,
                            frozen_registered_rule_evaluator,
                            attempt_at=original_writer_timestamp)
```

The exact reproducible input example is `fixture()` in `test_signal_revalidation.py`. A successful decision includes `candidate`, `expected_ledger_revision`, `remaining_quantity`, `target_delta_quantity`, and `unconsumed_quantity`. The candidate binds opportunity/run/package/source version/contract, the three timestamps, original target revision, original no-create evidence hash, predecessor body hash, complete evaluation hash and rule verdict hash.

The trusted adapter must read verified original worker/Root/account facts. A dictionary containing the expected source name or a SHA field is not authenticated proof on its own. No external caller or arbitrary strategy field is entitled to mint these facts. The evaluator must be loaded from the existing frozen registry; the helper's callback interface is not permission to execute user-supplied code.

A verified original Gate `NO_CREATE` row is a durable terminal fact. Its persisted original receipt is reusable without an age cutoff and without refreshing its original observation time. For `ABSENT`/`EXPIRED`/`REJECTED` normalized cases the adapter still supplies a current no-create observation; that dynamic evidence is checked for freshness. The current account/ledger/market facts are checked independently of terminal-receipt age.

Ending this old opportunity retry because its package, rule window or target revision expired does not permanently discard the strategy or pair. A new package or genuinely new opportunity enters through the existing registered candidate/strategy evaluation and native entry path with its own current contract and identity. This helper is only the branch for an old, proven unsubmitted predecessor; it does not replace new opportunity generation or silently extend old authorization/expiry.

Before any order dispatch the **existing writer transaction** must compare-and-swap opportunity revision and current predecessor, retain at most one successor per `(opportunity_id, predecessor_attempt_id)`, and persist its reservation/identity together. A conflicting claim causes a fresh read and recomputation. The SQLite test demonstrates this required consumer behavior, but no production claim adapter or schema migration has been installed.

The candidate is deliberately `executable: false`. The helper checks only the target quantity upper bound in the supplied native plan; it does not independently reproduce native plan checks for side, amount/price/notional consistency, leverage, margin, stop/liquidation or exchange filters. The actual `native_plan` / `OrdinaryAccount` / `WorkerPermit.before_create` / AccountGate consumer must perform its existing complete checks against the new attempt and final current facts. Production integration must not treat a pure-function candidate as a permit.

## Actual integration points

1. `freqtrade_bootstrap.enter` obtains the original candle signal and current fees, reads `ordinary.frozen_request`, plans and calls `begin_entry`. This is the existing place to invoke the lifecycle function after a fresh registered-rule assessment and predecessor proof. Its legacy refusal remains intact in this deliverable.
2. `OrdinaryAccount` and `WorkerPermit.expected/predispatch` need an expressly reviewed new-attempt envelope while keeping every previous body unchanged. The old `signal_at` must not be rewritten to look fresh.
3. `NativeAccountRoot.worker_row/reconcile/update` must supply original no-create facts and consume a claimed successor with the current account observation; UNKNOWN remains on original reconciliation.
4. `AccountGate` signal uniqueness, TTL and same-pair paths must consume the original-writer claim correctly; target adjustment is a separate adapter branch.
5. `current_commission._check_quote_fields` also caps current minus signal_at by request TTL. It needs explicit origin/evaluation/request semantics; otherwise changing only WorkerPermit leaves revalidation blocked.
6. `position_policy._rule_probe_close` freezes the registered hourly rule's allowed entry window using the same TTL. A revalidation window outside that contract requires a new frozen experiment/rule contract, not an unreviewed execution-layer bypass.

No files in those production domains were changed. Main retains their existing throughput work. This artifact supplies a small callable algorithm and exact counterexamples for integration review, rather than claiming a live fix.

## Re-run

```sh
python tests/source_fixtures/r55_signal_revalidation/run_regression.py --source-root . --output signal_result.json
```

The runner takes an explicit source root and verifies the four complete original import dependency blobs listed in README before importing WorkerPermit. It uses a temporary SQLite file with synthetic TEST identity, no orders or network. The runner sets `QF_FROZEN_SOURCE` for the original-source test; there is no implicit r54 workspace dependency. All other tests use only the standard library and an in-memory test claim database.

Separate outstanding evidence: production adapter construction and original-consumer replay; non-constructor review bound to the final artifact; Main integration/release and loaded-version receipt; natural-window opportunity/attempt outcomes. Synthetic PASS does not establish recovered real opportunities or economic gain.


## R55 publication layout

The reviewed algorithm is published unchanged under `executor/opportunity_revalidation.py`. No production caller is enabled. The runner loads that exact file from `--candidate-root` (default: this checkout root), separately from the frozen original sources supplied by the other arguments. Use the runner; direct unittest discovery is not the publication entry point.
