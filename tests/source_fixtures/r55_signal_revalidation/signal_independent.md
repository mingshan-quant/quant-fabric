# R55 signal revalidation — independent freeze

Frozen: 2026-12-03 15:52 JST. Seat: GPT cloud isolated research/construction; not Main. This judgment was formed from the task, target/authorization and the original source below, before reading Claude's opinion. Root authorized only this `r55/` prototype write domain. No exchange access, credentials, live orders or production edits.

## Judgment

An execution request expiring does not by itself establish that its economic opportunity expired. Conversely, an unchanged price or unchanged entry flag does not establish that the opportunity remains valid. The shortest useful change is to let the existing frozen rule evaluator reassess current facts, while preserving the old request and linking a new execution attempt to the original opportunity. A rule with no predicted per-trade return must not acquire an invented universal gross-edge threshold. Its own frozen contract determines whether signal validity and costs still apply; an absent extension contract requires a new experiment contract, rather than silently widening the old one.

The observed code couples three meanings to `signal_at`: original candle close, request expiry origin, and part of the permanent request identity. `OrdinaryAccount.entry_identity` hashes run/pair/signal_at/direction. `expire_precreate` terminalizes REQUESTED/ARMED without a create. Current bootstrap refuses a non-REQUESTED frozen row, and WorkerPermit and AccountGate use signal_at + signal_ttl_seconds. Thus a still-valid opportunity can be unreachable after request expiry in this design. This is a source-derived possibility, not proof that the nine reported 09:00 requests were still valid, or are valid now. Their actual loaded version, observations, phase/venue reconciliation and rule contract remain unverified by this seat.

Only a proven pre-create closure can become the predecessor of this prototype's new attempt. UNKNOWN, CREATE_ATTEMPTED, SUBMITTING, a known order, contradictory or absent evidence means reconcile the original identity. Time or a different client ID is never evidence of no order. Root's existing original no-create proof and the original worker journal are the appropriate producers; the prototype accepts their normalized verified facts, and does not verify arbitrary caller claims cryptographically.

The target is not reset on a retry. Compute the same-direction delta from original target minus current position minus confirmed in-flight exposure, all in the same declared unit and account scope. The current AccountGate prohibits same-pair additions; this prototype reports ADAPTER_REQUIRED with the computed delta when an adjustment is needed. That records a current integration limit without defining a permanent rule against same-pair adjustment. A retry also needs a positive original unconsumed attempt budget so that closing a position cannot silently reset an already-consumed opportunity.

Three times remain explicit: `origin_signal_at`, current `evaluated_at`, and new `attempt_at`. The new request gets a short TTL from attempt_at, capped by the original opportunity, package and evaluation validity deadlines. Neither the old request's deadline nor any package/model/rule deadline is extended. The existing writer must atomically claim at most one successor for a predecessor, using the expected ledger revision, then run its normal current account/market/position/order checks. A candidate returned by a pure function is not an order permit.

## Frozen counterexamples / reversal conditions

1. If a current frozen rule accepts fresh facts after the original 60-second request expiry, but this prototype rejects solely because of the origin signal age, the proposed separation is ineffective.
2. If any unresolved/contradictory original order state can produce a new attempt, reject the implementation.
3. If concurrent evaluations can claim two successors to the same predecessor, reject integration until the original writer's transaction closes that race.
4. If a retry can exceed original target or original unused attempt budget, or reset consumption after a position closes, reject the implementation.
5. If unchanged price passes when the registered cost/validity contract fails, or a rule without per-trade forecasts is blocked by an invented forecast requirement, reject the evaluator adapter.
6. If any origin deadline is extended, any old request/body is rewritten, or the new identity loses predecessor/evaluation/version provenance, reject the implementation.
7. If real replay shows that the nine requests had lost their opportunity, the incident does not support recovering them; the lifecycle defect can still be tested with a synthetic counterexample and prospective observations.
8. If Main's throughput repair consistently consumes all eligible current requests within the existing rule window, that lowers the urgency of production lifecycle work; it does not prove the two clocks have identical semantics.

## Current source verified against Git

Repository: `aba415319ming/quant-fabric`; frozen main commit: `c6f467f3db52e605e2b6016af286c44bfa34cc46`.

| File | Git blob |
|---|---|
| AGENTS.md | 9f1d9dc8c41229ef20148e7fc0bbc975724e1f7c |
| SOP.md | 43a7adade86e5fed06cb91f1d158b932f00eb965 |
| ROLES_SCOREBOARD.md | b1a9062e65715b11b95054bc8953345c46566004 |
| docs/GPT_REVIEW.md | 5322f919661d8d3b1ba52856d6a5e438e5024d30 |
| executor/account_native_client.py | c1a980b1e9ab15881690b50388a48638ef914bb9 |
| executor/account_gate_v1.py | 8cbd3b3fb8cae574f66fb3fa3c5ca469eee7fb74 |
| executor/account_native_ordinary.py | 7cd5d68218bf8115fb0785d2ca3b698b0a17eadd |
| executor/account_native_root.py | 0f2ec8f290db09e8d1c26296ad21b29178246aa5 |
| executor/position_policy.py | e1cb2a1870ab6bd61fec84f600f55180ee60b1b5 |
| executor/freqtrade_bootstrap.py | 80010c7b8bc36fc6a8615127daef5727a8f3322e |
| executor/current_commission.py | 30e929778a80909428da81e817d3e180b11f07cc |

Source reads covered the actual entry hook, original worker request/permit phases, original Root no-create/reconcile/permit flow, AccountGate reservation/TTL/same-pair checks, position planning, and commission checks. The local r54 bootstrap was NOT reused as current: its blob differs. The other listed local r54 counterparts were hash-matched to the frozen Git originals before reuse.

## Concrete interface / integration boundary

Prototype files: `r55/signal_revalidation.py` and `r55/test_signal_revalidation.py`. No production module is changed. `revalidate_entry(opportunity, previous_attempt, current, limits, evaluate_rule, *, attempt_at)` returns a decision and, only on success, a non-executable new-attempt candidate. `evaluate_rule` is an injected already-frozen rule evaluator, not a model opinion or string to execute. Its verdict is bound to the exact opportunity, evaluation snapshot and contract hash.

The original writer consumes `expected_ledger_revision`, `predecessor_attempt_id`, and the candidate. It must compare-and-swap the opportunity's current predecessor/revision and persist the successor and reservation together. The replay tests include a two-evaluation race against SQLite to show this consumption requirement. The helper does not introduce a daemon, queue, database, order client, permission, generic economic threshold or generic position ceiling.

Actual consumers needing coordinated adaptation before any production use:

| Current call site | Required semantic adaptation |
|---|---|
| freqtrade_bootstrap.py `enter`, L1374–1440 | Preserve original candle identity; obtain current rule verdict and fresh plan for an independently claimed successor. Current L1407–1412 refusal remains in production. |
| account_native_ordinary.py `entry_identity`, `frozen_request`, `begin_entry`, `expire_precreate` | Separate opportunity from execution-attempt identity and retain every previous terminal row; claim one successor in the existing writer transaction. |
| account_native_client.py `expected`, `predispatch`, `_permit`, `before_create` | Bind the new attempt's three times and proof, while retaining original request immutability and final pre-create checks. |
| account_native_root.py `worker_row`, `reconcile`, `update` | Produce exact original no-create evidence; bind a new attempt to its verified predecessor and current account source. |
| account_gate_v1.py `_reserve_intent_in`, `_entry_reason` | Review signal/attempt uniqueness and fresh request expiry; consume the claim atomically; separately review any same-pair adjustment support. |
| current_commission.py `_check_quote_fields`, L169–172 | It also uses current minus origin signal_at < request TTL. Merely changing the worker leaves this blocker. Keep original source time and current cost decision time distinct. |
| position_policy.py `_rule_probe_close`, L316–329 | Registered-return rules additionally freeze an entry window from the hourly decision. Widening it changes that rule contract; a throughput patch must not silently widen it. |

Prototype success proves local lifecycle behavior only. ARM64/review/real original-consumer replay, Main adoption and subsequent natural-slot results remain separate evidence.
