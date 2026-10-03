# Versioned R14 retirement candidate r1

This separate versioned entry uses the fixed accepted read-only engine
`loader-integration-r1/prewrite_r14.py` (SHA256 ca15df1f...) without changing
any of its write, rollback, CAS, proof, inventory or five-fence functions.
The old read-only CLI and all six loader binding files remain byte-identical.
There is no new task, queue change, signing, resource issuance or live action.

The repo namespace is `candidates/g1g2/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/transport-initial-r12/loader-retirement-r1`.
The explicit proposed Hub candidate destination is `04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/loader-retirement-r1`.
It is a NEW candidate namespace, not an observed production installation.
The original kernel's effect targets remain its exact R14 event/OWNED/ACTIVE/
CONTROL paths; Cloud has not written to them. Mac owns onsite integration.

Fixed PR8 commit 86a7c5eb... now supplies the genuinely signed/consumed historical
read-only prewrite evidence: binding f38a2de0..., signature SHA 6c7306a5...,
Registry event 97c39a7e..., and native exit0 at 02:50:23.778858 UTC. All six
published evidence files were byte/hash checked and signature/Registry/intent/
stdout/result cross-bound. HMAC keys and current live Hub were not reverified.
The successful prewrite was NOT rerun. Its write/resource/transport flags are
all false; it cannot authorize this retirement candidate.

New scope `SOURCE24_LOADER_EXACT_R14_RETIREMENT_V1` is required. The original
authority must accept a distinct immutable manifest naming this exact entry,
the unchanged engine, accepted loader binding and genuine resource-decision
file. The same acceptance must explicitly adopt/qualify that real resource's
exact snapshot and zero-call one-event limits. The candidate does not create
that decision or require its future acceptance to construct engineering code.
No additional invented signing chain is introduced.

The new signature/latest Registry, scope, physical pins, applicable resource
and current window are checked before and after the original full fenced
recheck. Only then does the CLI call the original phase_write/restore function.
The first original durable intent binds the new complete authorization snapshot.
Retirement replay requires that same snapshot. Rollback additionally requires
an explicitly signed exact owned-intent ref and original completed retirement
receipt; a fresh applicable rollback authority may bind the old intent without
editing it. The original rollback preserves history/Registry. The revised wrapper blocks
retirement replay after completed retirement when config is restored, including
the crash window before rollback receipt creation. Expired/retracted authority never renews itself; partial
failure after authority expiry needs an original governance recovery decision.

Required CLI arguments are the original `--qualified-manifest`,
`--qualified-signature`, `--qualified-event-id`, `--loader-binding-path`,
`--loader-binding-sha256`, plus NEW `--retirement-manifest`,
`--retirement-signature`, `--retirement-event-id`. `--rollback-config` selects
the separately applicable owned-config rollback. No manual call to retained
write functions is an authorized alternative. No live invocation is included.

The one NEW isolated suite is:

```bash
python -B -m unittest -v test_retirement_entry
```

The original candidate passed 16 tests in 0.495s before this revision. Temporary fixtures execute the real original
acceptance/latest-ledger parser, append/CAS/write/partial-replay/rollback,
five actual flock operations, and 66-debit inventory comparison. Root
cryptographic verification and missing historical qualification/proof/material/
service boundaries are explicit mocks. Synthetic signature-shaped JSON is not
acceptance or a grant. The temporary LIVE pin and available statvfs capacity
are fixture seams only; production bytes and original 4GiB floor are unchanged.
No old prewrite or prior 31/9/7/r1/r2 suites were rerun.

`qualification-contract.json` defines the exact new qualification boundary and
remaining physical inputs. `receipt.json` records exact source identities,
offline success/failure checkpoints and all unverified current-Hub dependencies.
`delivery-definition.json` binds immutable GitHub payload custody, not execution
authority. Original Mac/Hermes must qualify current Hub applicability and the
genuine resource before any production action. No new retirement acceptance
or real resource has been supplied here. Source24 transport remains
`NOT_RUN_NO_ACCEPTED_V4_SCOPE`; no request002, Worker, paid call or economic work.

The rollback crash window was reproduced against commit 33359e2f...: restoration
CAS succeeded, rollback receipt append failed, and same valid original retirement
replay disabled config again. This was a synthetic temporary fixture, not a
production incident. The revised six-line wrapper guard requires the disabled
after-image when a completed retirement receipt exists, inside the original
fences and before phase_write. Original functions remain unchanged. No new
durable marker or workflow is introduced. Partial retirement without completed
receipt still resumes; explicitly applicable rollback can finish its missing
receipt without changing config again.

Three new focused crash-window tests passed (0.151s), and two selected completed
rollback/idempotent retirement cases passed (0.090s). No full old suite was rerun.
`crash-window-evidence.json` records original rearm and revised rejection with
exact durable SHA snapshots: zero phase_write calls or byte changes on rejection;
rollback recovery adds only rollback-receipt. Parent/Mac/Hermes must review
the narrower replay semantics and qualify the revised entry SHA. Existing
acceptance, resource gaps and production boundaries remain unchanged.
