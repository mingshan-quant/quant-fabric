# Engineering governance protocol candidate r1

Same Source24 task and original engineering branch. First-round protocol and
read-only result-association implementation, not a runnable replacement intake.
Remote head was 4af248576d415321522b819343f5565183548311; no later branch work was
visible. No old suite, report or bridge was rerun.

## Two independent contracts

The old guard pins upper a7537630 and its expired deadline. Its qualification
purpose is specific to the old receiver. That does not remove V9 Hermes formal
task issuance or decision ownership. Neither old research qualification nor
that upper is an appropriate prerequisite to constructing/issuing a new bounded
engineering governance task under the existing V9 authority. Old resources,
debits, attempts and failures remain immutable; no ticket is renewed here.

r5 result_acceptance also equates acceptance review_id with native run_id.
The exact Git hub_canonical_accept.py generates uuid.uuid4().hex and offers no
caller review-id argument. Choosing a run ID equal to an unknown future UUID
cannot implement the intended association. Changing IDs after capture or
adding a Builder-selected --review-id would not prove which run was reviewed.

## Minimal result protocol: retain canonical UUID, sign the link via P2

The existing acceptor signs p2_snapshot_sha256; Registry validates that hash,
the snapshot path, current delivery/Root and the existing HMAC contract. Keep
acceptor UUID generation, acceptance schema, Registry and keys unchanged.
For a NEW independent review, its real P2 snapshot includes exactly this link:

```text
engineering_review_result_link = {
  schema: quant-fabric/engineering-review-result-link/1,
  task_id, source_id, claim_id, native_run_id,
  target_manifest: {path, sha256},
  capture_receipt: {path, sha256}
}
```

These are identities from the real persistent task/claim and captured run,
not placeholders written into a signed record by Cloud. The independent reviewer
checks the actual capture, target and claim before making the P2 decision.
The ordinary acceptor snapshots this P2 and signs its existing fields. No new
signature field or sidecar with unsigned provenance is introduced.

canonical_result_binding.associate implements the read-only consuming boundary:
normal captured execution and exact native/task/source identity; existing
canonical Registry row; real Registry signature check; current Root/target;
review timestamp not before claim; signed P2 path/hash and exact link equality.
The acceptor review UUID and native run ID remain separate return fields.
Legacy P2 without the link is unassociated, never rewritten or backfilled.
Wrong, missing or drifted links cannot complete this candidate association.

The function returns evidence metadata, not ACCEPTED authority or a claim write.
An adopted caller must use its existing lock/CAS to persist the association and
record the actual canonical decision. Replay performs reads only. No native
start, reserve, signing, queue creation or resource allocation exists here.
Do NOT wire it into r5's old admission path and call that a qualified new entry.

## New engineering task admission under existing V9

Use the existing formal issuer/decision owner and persistent task machinery,
not the old qualification receiver or another scheduler/queue. Keep stages
distinct: construction -> real Hermes finite decision/resource -> original
claim/lease -> native capture -> independent result review -> existing canonical
acceptor/Registry -> claim result consumption. The task being reviewed does not
need its own future signature to be issued or its candidate to be constructed.

Before a new paid/native start, the actual governance/backend contract must
authenticate all of the following (none is supplied as a grant by this package):

- Current Root pointer/hash, actual issuer and decision-owner authority; exact
  source/CLI version 0.21.5 and applicable implementation/contract identities.
- Real governance decision identity and task/resource reference in the existing
  inventory, exact target/prompt/source/argv/limits binding, engineering-only
  scope; no economic execution or request001/002 permission.
- Timezone-aware not-before/expiry, finite per-call and total duration; maximum
  one call, parallel one, automatic retries zero for this proposed bounded task.
  These proposed limits must be granted by Hermes, not interpreted as a grant.
- Explicit actual provider/model/currency, finite maximum total cost and remaining
  resource/usage proof from the original ledger; no assumption of free provider
  from new_external_paid_services=0. Validate consumed/spent and applicable scope.
- Existing global dedup/lease, prestart CAS and durable intent; reserve through the
  original issuer/resource backend once. Recheck identity/expiry before start.
  Unknown reservation/submission is recovery-only, never fresh retry or reset.
- Existing source-pinned capture/collector and sandbox, original completion
  semantics and result consumer; expiry blocks fresh starts but does not erase
  task history or require renewing a ticket to read an already captured result.

If V9 already supplies those predicates, reuse them without a parallel resource
ledger. If its finite engineering decision format lacks a predicate, version
that original contract/backend with explicit applicable review, not old-upper
editing or an arbitrary resource ID. The fresh decision is distinct from runtime
adoption of this candidate; Owner engineering delegation is not a cost grant.

## Bounded live sources needed to finish the actual admission adapter

Known exact physical sources: /opt/quant-fabric/00_root_seed/current_root_package.json
(last supplied SHA ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d),
/opt/quant-fabric/00_root_seed/distributed_quant_self_operating_root_v9.txt
(30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619),
/opt/quant-fabric/10_scripts/hub_canonical_accept.py (exact live bytes/hash not yet
supplied; Git source b8c2b871 is verified as Git, not fresh installed identity).
The already fixed Registry and Root loader bodies are reused, not requested again.

From that V9 Root/real current finite engineering decision, supply only the exact
paths it declares for formal_task_issuer, decision_owner and persistent native
task/claim/resource backend, plus their bounded source/contract identities and
the resolved installed 0.21.5 CLI source/version interface. These implementation
paths are not exposed in the material read here, so Cloud does not guess them or
copy a control graph. No new paid call or task issuance is requested as evidence.
Resource status may be supplied as redacted bounded metadata, never credentials.

This is sufficient to select an actual admission adapter without assuming the
old research guard is V9 authority. The result adapter can be independently
reviewed now; production admission remains unimplemented/unqualified until the
actual original interfaces are bound. This is a concrete first-round contract,
not a claim that merely waiting for a resource makes r5 deployable.

## Verification limits

8 isolated tests passed (0.020s), command: PYTHONDONTWRITEBYTECODE=1 python -m
unittest -v test_result_binding, in /workspace/engineering-protocol-r1.
Tests-first.txt preserves actual output. P2, captures, Registry rows and signature
objects are explicitly synthetic; authority verification is doubled. Tests prove
association/parser/replay branches, not authentic signing or real acceptance.
The production-facing function always invokes the supplied real source-pinned
Registry contract checker; no fake signature or future receipt is generated.
No native/provider/Worker/Hub action, queue change, key change, merge or deploy.
