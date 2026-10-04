# Finite engineering adapter r1 — candidate, not installed

Same original Source24 Cloud task. Supersedes the admission gap in protocol-r1;
does not modify that package, r5, old upper/qualification, old charges, signatures,
queues, Root or production. There is no waiting for a nonexistent V9 backend path.
V9 declares Hermes formal issuer/decision owner; the new contract below supplies
the missing finite engineering CONSUMER, not a replacement authority.

## Actual backend choice

Reuse exact v8_canonical_kernel.py (16604B, SHA
20ae057b03146f5b00bf870acd3a7e87dd048faacb48ba5def4a84725c67fb97).
safe_task_ingestion already uses its submit_command, precommit_check, single
SQLite journal, outbox and append-only task projections. The adapter uses that
same mechanism and existing tasks.jsonl/results.jsonl. No new table/database,
queue, scheduler, economic ledger or research allocation is created.

Research finite/operational allocations are not reused as engineering grants.
Their actual Git names are research_development_finite_allocation.py and
research_development_operational_allocation.py, not the short aliases supplied
initially. All five supplied SHA/byte identities were read/verified at 3973202;
no fresh installed kernel/CLI/executor identity is inferred from Git alone.

## Construction, resource and execution are separate

A request may be constructed before any future acceptance. It binds an exact
target manifest, prompt bytes, native argv and task/source identity, and declares
engineering-only scope. No new model or task is created by writing this request.

The original Hermes governance consumer must produce/validate a genuinely
applicable finite decision, with its original native output/capture preserved.
The new resource manifest is a consumer contract bound to that decision, not
permission minted by Builder fields. Before admission this implementation
requires actual canonical acceptance of THIS RESOURCE (distinct from the review
target), a consumed current-Root Registry row, exact decision/capture references,
matching finite caps and normal COMPLETED native governance facts. It never
signs, fabricates a grant, transforms a partial prefix into a decision, renews an
old ticket or requires the target's own future review receipt to start.

Resource limits must be explicit: one provider request, parallel one, retries
zero, tools zero, positive finite time <=150s and output <=8192, actual
provider/model/currency and finite decimal maximum_cost. These are candidate
ceilings, not authority or defaults for spending. In particular 2.07 CNY used
in SYNTHETIC tests is NOT a new allowance; the parent one-shot governance-call
cap does not automatically authorize a later engineering call. No actual valid
new resource is supplied or activated by this package.

admit authenticates the resource and source-pinned provider enforcement interface
BEFORE claim. Missing/inapplicable resources persist a refusal in the ORIGINAL
kernel/results projection, with claimed=false, native_started=false and
resource_consumed=false. Real grant/provider absence is an explicit refusal,
not a task with an invented new resource ID. Source identity conflicts refuse.

The stable work key uses target SHA, not caller task/path/queue names. The spent
resource key uses the original governance native task/source/run identity, not
a copied decision path or changed resource label. Kernel precommit performs
global duplicate, consumed-resource and parallel/UNKNOWN fences. Nothing is
refunded, deleted or reset, including a zero-start held reservation.

start persists DISPATCH_REQUESTED before executing once; concurrent CAS/replayed
command cannot launch twice. A lost write return after actual commit fences the
work into collect-only recovery. outbound reserves the full quoted maximum charge
and one call in that same kernel BEFORE a provider request. An idempotent replay
is not permission for another provider request. Provider/model/currency drift,
excess quote or a second request is refused. SDK continuation/summary must use
this same hook and cannot evade the one-request cap.

No actual billing is invented: actual_cost=null, actual_cost_status=UNKNOWN.
reserved_cost is a pre-outbound cap reservation, not a receipt or zero-fee claim.
No cost settlement/refund or economic results are produced by this adapter.

## Actual native/provider interface still must be bound

Reuse the original native_run.py capture/collector (7172269e…), not the expired
research guard. The existing source-pinned executor must implement:

- preflight(request, grant): read-only validation of actual installed 0.21.5,
  exact approved native argv, provider/model and runtime-wide provider interception,
  one request, zero tools, output/time/cost hard caps. Return the observed version,
  method and limits shape documented in engineering_adapter.py. A mapping of
  Builder flags is insufficient; the implementation itself must be independently
  source-reviewed, applicable and actually deployed. No plaintext CLI cap is assumed.
- capture_path(request, record): deterministic original capture receipt path
  under 04_reports, fixed BEFORE dispatch.
- run_captured(capture, request, grant, record, prompt_bytes, authorize_outbound):
  invoke the genuine pinned original capture API; preserve task/source/run plus
  authorization_ref = engineering-grant:<grant SHA>:<acceptance SHA>. On EVERY
  actual provider request call authorize_outbound(provider,model,currency,
  maximum_charge) BEFORE sending. If the hook refuses or its result is UNKNOWN,
  do not send. Enforce SDK/CLI-wide time/output/tools hard caps and preserve the
  native result, original failure and actual billing uncertainty.

The test executor is explicitly synthetic and NOT a deployable provider wrapper.
No source body/pin for the parent's real _SharedTransport hard-cap wrapper was
supplied here; its exact Git/path/function identity has been requested once.
That adapter binding, installed kernel/CLI identities and actual resource are
the remaining real interfaces. No nonexistent V9-declared path is required.

## Exit and native completion

Normal receipt origin/reason/exit/result flags are necessary but insufficient.
The final captured native result slice is read by exact SHA/byte count and must
preserve completed=true, failed=false, finish_reason=stop and a normal explicit
turn_exit_reason (completed/end_turn/stop). Missing/unknown native facts refuse;
the runtime source adapter must map the actual SDK facts without inventing them.
Neither failed=false nor outer systemd exit0 is a completion signal.

Parent real session20261005_053731_de1911: one request, length, completed=false,
max_iterations_reached(1/1), outer exit0. session20261005_054329_9b7853: same
incomplete native terminal, outer exit2. Both are failures/no complete decision;
both fees remain UNKNOWN. The prior pre-send failure with zero API is preserved
separately. Two real requests exhausted that现场 correction bound; no new paid
retry is requested. A partial governance view, including the wrong UUID/run rule
or a zero-recharge/zero-spend inference, is never consumed as a grant.

recover reads only the original pre-dispatch capture path after the original
collector is invoked by the existing integrator. It may read an expired resource's
already captured result; it cannot admit/start/extend it. Timeout/interrupted exit0,
length/incomplete or missing process evidence become CAPTURE_FAILED; unknown exit
remains UNKNOWN. No executor/provider call occurs during recovery.

## Result and Registry

Reuse protocol-r1 canonical_result_binding.py unchanged (4eb8c328…), with the
existing signed P2 hash binding task/source/claim/native run/target/capture.
Canonical acceptance UUID stays distinct from native run ID. consume_result uses
the original kernel CAS to persist an existing independently accepted association.
No capture alone advances to ACCEPTED. Existing Registry read_jsonl/project
provides a read-only view: this entry does NOT invoke writing refresh/discovery,
consume new acceptance signatures or become another canonical controller.

## Entry and bounded verification

runtime_entry.py provides check/admit/start/recover/consume; all installed core
sources are hash-verified before import. check reads authenticated resource inputs
only and reports that provider enforcement has not yet been verified; it creates
no claim. admit imports the authenticated resource's executor, then verifies the
provider interface and atomically reserves. Use the ORIGINAL notifier/task
machinery for explicit invocation after applicable review/adoption; no new job.

Entry arguments: --root <actual root>, --capture-path <actual relative original
capture path>, --action check|admit, --request-ref/--grant-ref/--acceptance-ref each
an exact JSON {path,sha256}. start/recover/consume use --work; recover uses
--receipt-ref; consume uses --binding-path pointing at the unchanged signed-P2
adapter. Paths are supplied/verified, never guessed production prefixes.

17 final isolated tests passed, 0.418s (bf0746). They execute the GENUINE pinned
kernel and collector in temp roots; Registry/signatures/provider/SDK/process facts
are explicitly doubled/synthetic. They do not prove actual resource authority,
paid SDK success, deployment or real acceptance. Original first failure and each
subsequent run are retained; no r5/report/bridge tests rerun.

Reproduction: set QF_PINNED_SOURCE_ROOT to a checkout containing the exact pinned
kernel and native source, QF_RESULT_BINDING_PATH to protocol-r1's exact unchanged
adapter. From this directory run PYTHONDONTWRITEBYTECODE=1 python -m unittest -v
test_adapter. Source hashes are checked BEFORE test imports. Old bodies are
referenced by exact Git identities, not re-exported as fixture evidence.

Cloud performed no Hub/provider/Worker call, signing, deployment, queue registration,
grant activation, request001/002 or economic action. This is reviewable executable
consumer code and a missing-interface refusal, not production qualification.

Fixed actual outbound wrapper is now available at commit3450ee1d7211e929a682fc96ac7281a8babc966f, evidence/governance-migration-20261005-r1/outbound_budget.py, SHA952ae70615e4021923846d95048a981fa2ef81308c69bab121e4f1b37e3d6903 (6664 bytes). This resolves the earlier missing wrapper source, without supplying a grant. guard_bridge.py loads only that source and subclasses reserve: final original route/model/body validation, followed by the existing kernel outbound CAS before actual send. It rejects resource output ceilings smaller than the request and a resource cost bound below the wrapper conservative 2.07 CNY peak. That peak is a reservation quote, never an actual bill or a default permission. A CAS refusal leaves the original local reservation spent; no network send or refund is permitted. Six additional isolated tests passed in 0.019s; they call actual reserve with synthetic requests, never install socket hooks or initiate SDK/network. The original wrapper source is referenced, not duplicated in this bundle.

Remaining executor ABI is concrete: source-qualified SDK initialization and original native capture orchestration must implement preflight/capture_path/run_captured and install the bridged guard in the same process before Hermes initialization. The provided BudgetGuard itself has none of these three methods, so it cannot simply be passed as an executor or declared production-ready. It qualifies only the pinned process_bootstrap32c754f552ad6e043267c6284e91677e2fa69d71e404e9c620c09ca51bb2da40 transport and synchronous HTTPX. Runtime wall-time/output collection must be enforced by that executor, and actual SDK terminal facts must survive the captured final event. Missing executor, wrong source, unsupported SDK facts, missing actual decision, or invalid current resource remain fail-closed. Mac owns this actual installation/independent qualification/bootstrap. No further provider requests are authorized by this candidate.

Reproduce bridge tests with QF_OUTBOUND_BUDGET_SOURCE pointing to the exact Git original and python -m unittest -v test_guard_bridge. The earlier missing-source description above records the prior checkpoint; this fixed source supersedes only that specific gap.
