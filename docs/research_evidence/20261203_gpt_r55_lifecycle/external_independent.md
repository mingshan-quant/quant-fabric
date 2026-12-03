# R55 external execution: independent criteria

Seat: GPT cloud isolated external-method evidence. Scope: research and deterministic offline reproduction only. Frozen source: main `c6f467f3db52e605e2b6016af286c44bfa34cc46`; read AGENTS.md, SOP.md, ROLES_SCOREBOARD.md in the supplied frozen slice. No Claude comments/conclusions, target prototype, or other-seat findings read before this freeze.

## Independent initial hypothesis

1. Rolling a strategy/data package while positions remain open is a state/ownership problem. It is feasible if the single executor reconciles account positions and pending orders, retains each position's exit-policy provenance, and atomically changes only the authority for new entries. A new package alone cannot silently transfer or erase old risk.
2. An unfilled order's lifetime is distinct from its underlying opportunity's validity. Canceling an order, reaching a transport deadline, and rejecting an expired signed package need not permanently reject a freshly recomputed opportunity. Conversely, unchanged price cannot by itself renew alpha, package, account, or risk validity.
3. A repeated decision should derive a target position from current information, compare it against confirmed holdings plus nonterminal commitments, and create only a residual. If order outcome is unknown, reconciliation precedes any new risk-increasing submission; changing client order ID is not a recovery method.
4. The economically relevant question is forward expected benefit net of incremental trading, financing/funding and inventory-risk cost. It is not whether the price remains close to the first rejected price, and it must not reuse sunk fees as a reason to hold or enter.
5. Event-triggered reevaluation plus a bounded fallback heartbeat should be cheaper and safer than keeping every stale order alive, polling all packages at high rate, or extending the old signature's expiry. Signals may be reissued as new, traceable opportunities if their updated inputs still satisfy frozen qualification.

## Evidence needed and falsification criteria

- Mature engine primary documents/code must show separation between signal/portfolio targets and execution, and the treatment of existing holdings and open orders. If the cited execution method ignores holdings/pending quantities, narrow or reject that example.
- Current Freqtrade official callbacks/source must distinguish timeout, entry confirmation and order adjustment; callback invocation cadence and backtest/live differences must be stated. If repeated adjustment restarts timestamps or gives contradictory entry ownership, demonstrate rather than assume persistence.
- Binance primary contract must specify unknown execution outcomes, client IDs, status lookup and current conditional-order endpoints. Client IDs unique only among open orders do not establish lifetime exactly-once semantics.
- Reproducible counterexamples must demonstrate at least: (a) same price, expired/changed forecast; (b) same price, unknown already-filled order; (c) same price, changed funding/incremental costs; and (d) unfilled/canceled order, opportunity revalidated later, no permanent veto. If a rule accepts (a)-(c) or rejects all of (d), reject it.
- Rolling activation must preserve existing exit rules and pending-order ownership, or explicitly prove safe migration. If changing data/model requires strategy callbacks/state incompatible with old positions, only compatible scope may roll until an actual migration is tested.
- A candidate improvement is not profitable merely because an execution model predicts a benefit. Require a frozen comparator, realistic fills/fees/funding, and untouched out-of-sample or forward evidence; otherwise label it an unproved candidate.

## Minimal deliverable

Primary-source URLs with exact applicability limits; a small deterministic runnable economic counterexample; a lean execution contract with state, inputs, event triggers and invariants; explicit distinctions among source fact, engineering inference, simulation and UNKNOWN. No source edits, production actions, credentials, new operational gate or trading.
