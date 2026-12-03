# New-head independent freeze: one-use authority / activation

Frozen before reading #1064 comment 7387928946. Source commit: `8ccb1c4488a1134a65416fb9d01243bf646f9c06`. Scope only the original entry permit, final vendor-create boundary, and signed-net activation. This is an offline source audit, not a running-site observation.

## Independent findings

- `WorkerPermit.predispatch` / `before_create` bind the exact request and transition REQUESTED → ARMED → CREATE_ATTEMPTED. `WireJournal.create_once` durably claims PREPARED → SUBMITTING by a conditional update; only the winning call may invoke vendor create. Later states query the original client ID. No duplicate-create counterexample found in this slice.
- `Controller.publish_rules(activate_net=True)` writes a protected, identity-bound `live_rule_net_activation.json` before the signed-net `entry_gate.json` projection. `NativeAccountRoot.update` rejects a new ordinary request when that marker exists. `WireJournal.entry_allowed` also reads that marker at the final boundary after SUBMITTING has committed, so a cached old permit is not sufficient to evade activation.
- That last authority read and vendor invocation are not under a common lock with `Controller.publish_rules`: controller uses live_transition/selection/single_bot locks, whereas the original worker uses worker.lock and independent SQLite transactions. A marker published after the successful final read can be followed by the already-claimed original create. This is an explicit linearization limit, not yet evidence of duplicate exposure or a broad safety failure.
- `LiveAccountRoot` records PREPARED/SUBMITTING/UNKNOWN/RETURNED wire rows and REQUESTED/ARMED/CREATE_ATTEMPTED/UNKNOWN requests as unresolved, and also checks root RESERVED/SUBMITTING/UNKNOWN/ORDER_KNOWN intents. Therefore, the above interleaving must not be described as proof that a second net target can simultaneously post; that stronger claim needs its own counterexample.

## Falsifiers / release interpretation

1. A replay or restart makes a second vendor-create call for one client ID: overturn the one-use conclusion.
2. Marker present before `entry_allowed` read but original vendor create still occurs: overturn the activation-read conclusion.
3. A demonstrated common lock spanning last authority read + vendor invocation and marker publication, or an activation drain/ack protocol: overturn the stated post-read race window.
4. If the intended activation contract allows already-linearized original submissions to finish, this window is not itself a blocker; preserve and reconcile that exact SUBMITTING identity. If the contract promises zero original POST after activation returns, current inspected code cannot justify that stronger GO.

No judgment yet on whole PR, exchange minimum/risk mathematics, live environment, or statistical qualification.
