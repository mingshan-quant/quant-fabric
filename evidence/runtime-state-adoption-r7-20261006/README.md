# R7 fixed-baseline and observer prewrite repair

Same Source24 task and `codex/source24-loader-offline-20261003`; candidate only.
R6 payload `2f7aeb8a54734ea072220226b6783aa9813cfc74` and metadata
`e906d2bb1645496a1618051bcb210b82f6bdf363` remain frozen. Independent
R6 findings, earlier failures and Dot limited GO remain historical evidence;
this repair requires its own proportionate review. No production adoption.

## Changes

Only `candidate/state_transaction.py` and `candidate/prepare_images.py` change.
Current baseline reads now produce one bounded byte/metadata snapshot, rejecting
change during the read. The four journal before states come from fixed BASE pins;
backup bodies come from those same verified bytes. Later observations must equal
that baseline; they never become a replacement authorization. All target states
and history are rechecked before PREPARED, followed by the original per-target CAS
check before each replace. Unknown bytes remain held; recovery cannot compensate
an unrecognized combination. Original two locks, atomic helper, inverse contract,
d86 and old marker are retained.

Image validation now byte-pins the adjacent unchanged original observer patch
builder before executing it. It checks the exact existing-hook patch using the
actual release and parent launcher byte hashes, restores the exact 39226-byte
original observer body with SHA6bdd6f..., and verifies that full body. Updating
an image hash alone cannot hide a stale embedded launch pin. Coherently regenerating
the observer is allowed, including valid JSON byte serialization differences.

The normal frozen graph's twelve runtime source bodies plus generated release
and observer are byte-identical to R6. These two changed tools are construction/
CAS tooling, not new runtime replacements. The exact sixteen runtime paths and
three proposed directories remain those in the fixed R6 runtime-mapping; no new
namespace, controller, queue, grant, scheduler or financial ledger.

## Materialize and review

Fetch this definition's exact payload files and verify size/SHA. For the reviewed
constructor closure, additionally materialize **unchanged**
`2f7aeb8a54734ea072220226b6783aa9813cfc74:evidence/runtime-state-adoption-r6-20261006/candidate/observer_patch.py`
as `candidate/observer_patch.py` (5677 bytes, SHA
`5eda8e009005f76c043b6569c8433b6235c969ce3963de5ebb31b4d92dec1fad`).
It is a pinned dependency reference, not a duplicate export or production path.
`state_transaction.py` pins its adjacent new `prepare_images.py`, which pins that
unchanged observer tool. The complete runtime/helper/source closure is explicitly
indexed in `source-index.json` and the fixed R6 source-index/runtime-mapping.
Private receiver config stays in integrator memory; do not export or invent it.
R7 construction still accepts the original bounded private config and the fixed
original observer via `prepare_images.build`; original installer/adopt helpers
are explicitly pinned and loaded via `state_transaction.modules`.

Selected safe reproduction: `python -B -m unittest -v test_fixed_prewrite`.
For a scoped materialized checkout set `QF_R6_FIXED_PACKAGE` to the fixed R6 package,
`QF_FIXED_EXTERNAL` to the directory containing its six indexed runtime references,
and `QF_ADOPTION_HELPERS` to the two original adoption-r4 helper bodies.
The Cloud run used their existing local immutable paths. This test module invokes
only synthetic construction/CAS roots, never observer.main, receiver.run or Hub.
Eleven distinct new cases passed; exact commands/results are in verification.json.
No old R6 20-case suite or material R2 suite was rerun.

## Applicable limits and handoff

The initial race is a synthetic counterexample for a noncooperating writer, not
an observed Hub event. No claim of atomic exclusion against malicious filesystem
writers is made: they can still race the final check and rename. Onsite adoption
must establish the applicable writer/ownership boundary and fresh baseline;
unknown state is held, never silently incorporated or compensated.

Mac supplied two-interpreter pure construction PASS on the exact R6 graph (parent
3535990/6759, reader3536019/c0b74), consumed without reexecution. It does not prove
R7 installation, protected startup, actual parent.prepare/receiver.run or the whole
45s/50s chain. Original Mac remains sole onsite integrator; Dot owns control queue
and independent result consumption. Those real qualifications and applicable
adoption decision remain. canonical1544 is not repaired by this change.
Provider/Worker/001002/production writes/signatures/Registry/queue calls: zero.
Finance HELD, historical paid probe fees UNKNOWN. Source originals already supplied.
Requested Sol/High/Standard; actual model routing NOT_EXPOSED.
Engineering PR4, historical main rules and adopted SOP2.18 remain distinct in
source-index. Git custody never constitutes Hermes/runtime/financial acceptance.
