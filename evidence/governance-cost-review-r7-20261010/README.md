# R7 scoped independent review and original-consumer recovery

Candidate source only. No Provider request, business SDK session, signer, Registry refresh,
Windows operation or production write occurred in Cloud. Main remains the onsite integrator.
The seven reviewed business source bodies and three original consumer source pins are unchanged.
R6 remains frozen. This namespace contains a new complete runtime closure and isolated fixtures.

## Fixed entry

Place all twelve `runtime/` modules together, preserve their pins, and use the actually qualified
Hermes 0.21.5 venv entrance. The state path remains:
`/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009`.
No new task/state registration, ledger reset, refund, expiry extension or automatic retry.

Construction (no Provider):

```text
<qualified-venv-python> -I -B <absolute-runtime>/native_cost_review.py --prepare-review --directory <same-state> --review-stage cost-cashflow-review-r7 --scope-file <private-scope-filename> --scope-sha256 <actual-sha256>
```

New scope schema is `qf_cost_affected_source_independent_review_scope_v3`. Preserve the existing
scope fields and add `review_stage` and `reasoning_profile`. Exact stages and ordered target roles:

| Stage | Roles / complete reviewed sources |
| --- | --- |
| cost-cashflow-review-r7 | historical-cashflow-replay: cashflow + native execution contract |
| cost-parent-review-r7 | historical-parent-source-epoch: publication + supply.parent-r4 + Source24 contract |
| cost-mature-review-r7 | parent then cashflow: union of the preceding scopes |
| cost-first-transport-review-r7 | first-initial-transport: current supply + projection + migration + Source24 contract |

Parent publication's ordinary supply import maps to **parent-r4 bytes**, never current supply.
The dependency contract must also be pinned in the applicable 24-source epoch. All criteria,
manifest review controls, runtime attestations, Main consumer verification, permission target
hashes, prompt, decision and layer receipts bind the same exact selected source set. No other
scope gains acceptance from this decision. Existing v2 seven-source behavior stays unchanged.

`reasoning_profile` is explicitly `THINKING_LOW_V1` or `THINKING_DISABLED_V1`.
Low constructs `effort=low` and requires final wire `thinking.type=enabled, reasoning_effort=low`.
Disabled constructs `enabled=false, effort=none` and requires final wire `thinking.type=disabled`
with no reasoning_effort. Missing/none/high/mixed wire cannot silently fall back. Either profile
still requires the same independent P0/P1/P2 decision; neither guarantees output or quality.

Main builds a newly qualified scope from actual target manifests/current criteria and existing
Root/resource/runtime/acceptor evidence, not future signatures of the target. Preparation does
not issue authority. Then Main supplies the existing `qf_explicit_next_stage_financial_v1`
continuation record binding this stage/request/registration/current journal, actor Hermes,
resource and qualification. The existing `--preflight-review` and `--execute-review` modes take
`--review-stage`, `--stage-record-file`, `--stage-record-sha256`. Cloud has NOT executed these.

Each new explicit stage permits one session/one physical request, no retry. All share the existing
complete-task cap, fresh available balance and resource ceiling. Peak reservation remains
2.228224 CNY per review request (1048576 input rectangle + 16384 generated tokens, 2/8 CNY per
million); low/off/cache/short sources give no refund. All review reservations together stay
below 15 CNY. Reported preexisting risk 6.619136 CNY is retained by the actual journal, not
injected by Cloud. Consumed legacy review cannot be replayed under its old stage.

## Bounded original consumption and recovery

After real complete native/provider stop, qualified decision and existing acceptor permission,
`--consume-review --directory <same-state> --review-stage <stage>` invokes only the pinned
original signer and Registry. Root and their hashes are unchanged. Before signing, the original
Registry state must be a physical single-link record of at most 2 MiB. Registry stdout has the
same explicit 2 MiB cap; signer stdout and stderr each have a 512 KiB cap; each consumer has
a 120-second running deadline. No history pruning or fake ACK.

Capture writes exclusive intent and original stdout/stderr while counting bounded chunks.
Normal EOF, actual exit and fsync are required before parsing. Output must equal the stored
Registry state and every acceptance identity must match. Late overflow/timeout/fsync/cancellation
preserves originals and UNKNOWN side effects; the first cancellation survives cleanup failure.
Overflow preserves through the first overflowing 64 KiB chunk; unread remainder is UNKNOWN,
never complete JSON. Local process exit is observed separately; whole-tree exit remains unknown.

For an existing failed consumption, `--recover-readonly --directory <same-state> --review-stage
<stage>` reads current original Registry and uniquely matching acceptance bodies, checks all
hashes and late drift, and returns only a read-only reconciliation. It never signs, refreshes,
deletes old intent, refunds risk or retries. Missing/unconsumed/ambiguous targets stay HELD.
If Registry was not consumed, only Main can explicitly run its original supported refresh after
proving the prior process exited; no automatic re-sign. Parent and cashflow can mature before
the future first scope's signed-parent/Worker/policy binding; the latter uses its own new stage.

## Evidence and limits

`python -B delivery/tests/test_r7_changes.py`: final 23 affected tests passed; no broad discovery.
Fixtures explicitly contain synthetic unsigned authorities/signatures. The 21-test prior result
and a subsequent fsync-close ResourceWarning are retained; the warning led to the final close fix.
Complete test dependencies, original consumer fixtures and eight business/dependency sources
are included. These test sources are review evidence, not installed runtime replacements.

Main's fixed LENGTH diagnosis is preserved in `RECEIVED_DIAGNOSIS.json`; no private reasoning
was copied. Actual SDK low/off construction/final transport, live scope/Root/resource/permission,
signer/Registry and onsite recovery qualification remain **NOT_RUN_IN_CLOUD**. Pins still target
Hermes 0.21.5/f97608f; 0.21.6 is not qualified here. No formal acceptance, allocation, deployment
or research/economic result is claimed. Requested Sol/high actual routing is NOT_EXPOSED.
