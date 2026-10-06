This is the same Source24 Cloud task and branch, a bounded G1 follow-on. It does
not reopen the accepted r7 runtime graph or the closed canonical-readonly analysis.

The available source establishes an existing deterministic task issuance path,
but does not establish a current authorized Cloud-to-Hermes governance claim.
`safe_task_ingestion.ingest_tasks` takes a trusted caller's tasks, enters the
original admission guard, normalizes/validates them, checks capacity, and submits
`task_ingestion` through `v8_canonical_kernel`. It then runs
`post_write_confirm` and saves the original ingestion manifest. This is the
existing business-task registration implementation, not a new scheduler.
Constructing a JSON task or retaining it in Git has not called that implementation.
Its `dry_run` is not used here: admission guards can still open the original lock.

`runtime/api/main.py:/api/task/claim` is a different endpoint: authenticated
Worker node claim. It requires secure transport and node identity, reconciles
original task states, selects admitted work, then `claim_task_atomically`
acquires the task lock, assigns claim/lease identities, validates runtime pins
and submits `task_claim` through the same kernel. None of these claim operations
intrinsically calls a Provider. They do mutate canonical state. Cloud has neither
invoked this endpoint nor connected to Hub, and this scope forbids Worker start.

Hermes formal task issuance / decision ownership remains the original role.
The read source does not turn the Worker endpoint, typed state query, GitHub
custody, QQ ACK or `finalize_root_global_leap.requested_decision_owner` into a
Hermes-native governance request/claim contract. No callable Hermes claim tool
was exposed in this Cloud tool set. This is a bounded availability statement,
not a claim that the role or a route is absent from the whole system. The current
Root package's complete role declaration and a live applicable governance-task
registration/claim have not been independently read in this scope. The cached
`active_root_contract.load_active_root` proves how the pointer and package pins
are verified; it does not itself issue a task or allocate money.

There are existing consumers for an already made finite Hermes decision:
`research_development_finite_allocation.read_decision/resource/qualification`,
`register`, and `verify_policy`. They use the existing research registry,
`.research_development_supply.lock`, `.research_program_admission.lock`,
immutable `.finite-consumed/{decision,resource}-HASH.json` reservations,
registration-intent/publication records, signed qualification and actual Root
binding. They never mint a decision. `register` does original Registry CAS and
readback; its receipt explicitly says REGISTERED_READ_BACK_NOT_ACCEPTANCE.
These research-specific consumers are not proof of a general engineering fee
inventory or a governance Provider grant. The old expired a753 upper is not
extended, reused, or repaired by a role string.

The existing engineering adapter and SDK executor remain referenced candidates,
not evidence of an installed universally authorized backend. Their deterministic
resource verification/admit/recovery and native-capture association can consume
real inputs; starting a new model-based governance decision additionally reaches
the SDK/Provider. AIAgent completed, exit0, partial JSON, length or incomplete
output do not create a decision. Actual fee stays UNKNOWN unless real billing is
provided. A human/native already complete valid decision can be consumed without
another model call, subject to the original signature/Registry/resource contract.
No new paid call is necessary merely to build or review the present precheck.

The Mac fixed readback at 6a180c62, observed 2026-10-06T12:46:08.119926Z, proves
successor12 policy and initial material references and enabled supply. It also
explicitly records initial_transport_admission_enabled=false and
material_reopen_admission_enabled=false. It supplies no current remaining
inventory or governance cost authorization. The policy expiry is
2026-10-07T13:49:29Z. Two proposals/one economic run are caps, not remaining
balances; the consumed001 and forbidden002 stay as they are. No actual business
claim, decision or Registry write was made by this Cloud work.

The precise next event belongs to the original Hermes issuer/decision owner,
with Dot preserving continuity and Mac providing bounded onsite exceptions:
read back an existing legal governance-task registration and claim, bound to the
current Root and requested business action; identify its actual upstream finite
reservation/allocation and consumed inventory, provider/model/currency/finite fee
and time caps if a model is needed, and a complete original decision if one
already exists. Then the original authorized consumer can verify/consume it and
report the original Registry event. This asks for existing actual objects, not a
Builder future signature or fabricated request002. If a route source is needed,
only its exact request/admit/claim/result-consumer contract and current source pin
are needed, not a control-tree dump. No source-supported contract defect justifies
another controller or an authority relaxation in this deliverable.

Three exact historical001 Git file fetch attempts did not resolve successfully.
The orchestration serialized Error objects as {}; their native failure text was
not retained. No HTTP status, review rejection or PATH_MISSING is inferred. These
reads were not retried or rerouted. Historical cached byte identities remain
reported, with this scope's remote provenance check explicitly unconfirmed.
