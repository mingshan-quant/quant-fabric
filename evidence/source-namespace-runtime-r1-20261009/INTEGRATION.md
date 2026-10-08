This is a create-only custody and read-only entry candidate for the existing Cloud
task, not an activation, Hermes decision, financial grant or production acceptance.
The original v4 wrapper, canonical24, CURRENT20, original ownerScope, Root, pointer,
fees and historical failed versions remain unchanged. There is no new scheduler,
queue, issuer, signature, allocation or model/provider call.

The fixed target is:
`/opt/quant-fabric/04_reports/freqtrade-upgrade-capacity-20261007/cost-source-namespace-r3`.
Its `source/` contains exactly 40 flat source files and the two shared math files in
`freqtrade-cost-v2/`. Entry, bindings and three control files stay outside that exact
source directory. The programmatic source rows in generated/INTEGRATION_DEFINITION.json
identify all 42 existing bodies by original commit/path/SHA and physical target.
They are references, not another export of historical source bodies.

Construction requires no future signature. Rebuild with:
`python -B construct.py --workspace /workspace --out <fresh-output-directory>`.
The fixed former builder is referenced at payload e2010b84d46d359af30b2a2d3fbb8637530aa90b,
evidence/source-namespace-integration-r1-20261009/build_definition.py,
SHA781bb86b49a8f2214fe209969d73b3476470cb3f5297ec897d2df39eb2693a05.
Current live input is a75ae90336cb6c6a9c2b342b0e827d4e1df5257f,
evidence/factory-integration-b-20261008/CLOUD_LIVE_CONTEXT_OBSERVED_B1.json,
15746B/SHA36b70597806270bccaaaa6bbb6e82b15beb6eea49332891a39481caa31491699.
Original wrapper/owner embedded raw bytes were checked independently against their
declared size and SHA. The generated scope is additive; old descriptors whose bytes
are unchanged are reused. The old v4 scope/signature is never a new namespace grant.

Main materializes a fixed in-memory `members: dict[str,bytes]` with 49 members:
42 files under source/, generated readonly_entry.py, readonly_binding.json,
source-control/{owner_scope,consumer_migration_scope,consumer_version}.json,
generated lock-contract.json and namespace_installer.py. Compile/review the exact
programmatic graph first. The installer is a bounded custody primitive, not a
replacement for this graph review. Reject pin mismatch before invoking it.

Installer API (Linux only, no CLI or arbitrary target):
`parent_identity(Path(ROOT)/PARENT)`;
`stage(ROOT, members, exact_sha256_map, expected_parent_identity)`;
`inspect(ROOT, journal_basename)`;
`retire(ROOT, journal_basename)`.
PARENT and TARGET are constants. The parent must already exist with canonical
physical path and protected permissions. Caller owns the actual OS boundary against
noncooperating writers; advisory locks alone do not supply it. Stage does not create
Root/parent or modify any original file. Lock acquisition is nonblocking. INTENT,
PREPARED, COMMITTED and uncertainty records are exclusive, fsynced files in a unique
private journal; staged body bytes and all directory entries are fsynced before
Linux renameat2(RENAME_NOREPLACE). No fallback can overwrite an existing empty tree.
The CAS before-image is ABSENT, not a newer file read after an earlier validation.
Post-publish failure is UNKNOWN and originals remain. inspect never resumes writes
or infers acceptance. Journal failure or process kill can leave partials without a
terminal record; that is uncertainty, never automatic success/retry.

Rollback is custody retirement, never deletion or a live pointer rollback. Under the
same lock, exact byte/state inventory and inactive namespace are required, then the
tree is atomically moved into its private journal. Drift refuses retirement. A failed
post-move close preserves the quarantine as UNKNOWN; it never restores over unknown
bytes. Main must also exclude in-flight consumers when retiring; pointer absence
alone is not a proof that every other process is idle. No hostile-writer atomic
snapshot is claimed. The actual OS protection and no-consumer condition remain an
onsite qualification dependency.

Fixed read-only CLI, in a fresh isolated process:
`<qualified-python> -I -B <target>/readonly_entry.py --history <task_id>`.
The task ID is a bounded ledger identity, not an arbitrary operation/path. No other
argument mode exists. Binding/loader/Root physical pins and unchanged original wrapper
are checked before imports. An actual active namespace pointer with the exact new
scope is required; missing activation fails before the constructor. Preparation uses
the real R3 factory. Before actors execute, the genuine old and new acceptance
verifiers are consumed, and their signed manifest must contain EXACTLY the generated
`readonly_entry_contract` as an additional field alongside the EXACT
`consumer_migration_scope`. This binds actual entry bytes, generated binding and new
ownerScope without a construction cycle. Then the real mapped resolve verifies and
executes the full witnessed40 closure. Only native_cost_result_custody.history is
called, with a five-second database-read deadline. The read set closes before actors,
before history and after history; byte restoration with changed state is rejected.
CLI output is bounded and does not authorize cost settlement/adoption or research.

The future genuine acceptance wrapper and its namespace pointer reference are NOT
constructed here. Main uses its existing original governance/Registry consumers after
independent technical and appropriate resource/deployment qualification. Keep the
wrapper outside the immutable custody target, for example a separately qualified
acceptance directory. Applying a pointer is entirely outside this installer. Original
pointer SHA from live observation is the activation preimage, not a claim that it can
remain unchanged after a real additive namespace activation.

Validated locally: 49-member custody construction from actual 42 source bodies,
genuine R3 preparation under an explicitly synthetic Root/policy (no signatures),
entry missing-activation rejection and isolated negative transaction/read cases.
NOT RUN: real HMAC/Registry acceptance; accepted entry startup; real canonical24/
Source60 runtime replay; original SQLite history; actual Hub Linux ownership/mount/
lock protection; Main pointer CAS; actual independent acceptance/finite resources.
The Python guards are not a sandbox. Main must bind the actual interpreter and
protected process profile. No Provider, Worker, formal 001/002 or economic run occurs.

Run only the scoped offline tests:
`python -B -m unittest -v test_runtime_candidate`.
They require referenced historical local inputs at /workspace for the actual42 test.
The prior ENOENT is preserved in PRIOR_FAILURE_CHECKPOINT.json; its command never ran.
The corrected directory creation is a same-Shell ordering repair, not a permission
bypass. Existing denied targets and earlier failed deliveries remain frozen.
