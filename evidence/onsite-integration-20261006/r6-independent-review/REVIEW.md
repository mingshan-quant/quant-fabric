# Independent Narrow R6 Review

Decision: **NARROW_TECHNICAL_HOLD**, not production acceptance, registry action,
grant, or Hermes signature. This reviewer did not implement R6. Findings below
are independent local observations, not reinterpretations of the author's tests.

## Findings

### R6-IR-01 / P1: Fixed baseline can be silently replaced

`candidate/state_transaction.py:202` validates the fixed baseline. Lines 223-226
then sample a fresh state and fresh backup without requiring equality to that
validated baseline. Line 239 compares against this newly sampled state instead
of the fixed baseline. A core target changed in between can therefore be fully
overwritten and the transaction marked COMMITTED rather than held as unknown.
For config, additive preservation at line 207 used the earlier config, so a
late legitimate config update need not survive in the installed config.

Minimal scheduled event: after `current_base(root)` returns, replace only
`10_scripts/hub_github_delivery.py` with
`b'# newer receiver after fixed baseline check\n'`, preserving owner and mode.
The synthetic test substitutes only synthetic BASE/history pins and schedules
this event at the function boundary. Original locks and original atomic helper
remain in use. The resulting journal's `before.sha256` is the newer receiver's
SHA, not BASE's SHA, and install returns COMMITTED with that receiver overwritten.
See `bounded_review.py:87` and `bounded-evidence.json`.

This is conditional on a local writer that does not honor both advisory locks;
it is not a claim that a normal cooperating observer can race those locks, or
that such a writer was observed on Hub. It is nevertheless a concrete defect in
the advertised fresh fixed-baseline CAS. Resolve before relying on that safety
claim, or establish explicit enforceable exclusion of noncooperating writers.
Use the verified baseline bytes/state as the journal preimage, reject any later
disagreement, and bind backup bytes to that same snapshot. A final all-target
check before dispatch strengthens detection but cannot alone eliminate hostile
filesystem TOCTOU; the operating assumptions must remain explicit.

### R6-IR-02 / P2: Observer launch bindings are not validated before writes

`candidate/prepare_images.py:37-60` checks role sources, config, launch contract,
and loader, but the observer receives only a compile check at line 60. Neither
its embedded release SHA nor its parent-launch SHA is checked against images.
`candidate/state_transaction.py:208` relies on this validation before installation.

Minimal input: build normally; append `b'\n'` to `release.json`; update that
entry in `expected_image_pins`; leave observer unchanged. The JSON meaning,
eight role pins, four child pins, and config bindings remain unchanged. Both
validation and installation succeed. Extracting the observer's actual embedded
SHA and invoking original `trusted_parent.BoundParent` immediately produces
`state_parent:TRUSTED_RELEASE_PIN`. See `bounded_review.py:105`.

This is an availability/prewrite-binding validation gap, not evidence of a
read-only escape or an already broken frozen candidate. The normal deterministic
builder regenerates the observer and avoids this mismatch; immutable independently
qualified outputs also avoid it. Verify the complete observer against the exact
original-hook patch with the installed release/parent-launch hashes before writes,
or enforce equivalent independently pinned construction outside this API.

## Positive Observations

- All 23 payload sizes/hashes match the local manifest: 177671 bytes. Manifest
  SHA is `a8acc5c0799c5e5f3f8f5c13b27be944282178358d0e0c73c249d6e6bfc03579`.
  Six external sources and both original helpers match source-index pins.
- Complete set and new config/release/child/helper relationships are checked
  before runtime target writes, subject to the two gaps above. Receipt is
  transaction-generated and written last. Original helper bytes are pinned before
  execution; unchanged observer text is preserved by the normal patch builder.
- Limited BaseException interruption before a target replace recovers to old
  state. An unknown receiver in PREPARED state causes recovery to reject before
  any write; complete file-byte snapshot remains unchanged. COMMITTED recovery
  verifies and returns without rewinding. New inverse transaction semantics were
  read, not dynamically crash-tested across every boundary.
- Parent uses fixed fresh `-B -I -S` launch and the same verified in-memory config.
  BoundParent pins all eight role bytes before loading; original helper/observer
  protection was reviewed statically, not exercised via observer.main/receiver.run.
- Child pins four role sources and guard before execution, installs the filter
  before consume, then checks protection envelope and source bindings. Declared
  encoded filter is 147 instructions / 1176 bytes / SHA `2d54aeca...`.
  Static BPF evaluation rejects FD3 write/writev/pwrite, write-open, unlink, execve.
  FD1/FD2 remain writable intentionally; the actual bounded launcher supplies
  private output/error temporary files and Popen's default close_fds behavior.
  This is not a universal arbitrary-code or all-preopened-FD sandbox claim.
- Deadline logic caps the receiver deadline at outer minus cleanup reserve;
  service probes and reader use the same original deadline, reserve, and group.
  No new logical deadline was found in those R6 paths. Wall-clock upper bounds,
  startup I/O, cleanup and end-to-end timing remain onsite qualifications.

## Scope And Limits

Only the specified package was read for review; only this review directory was
written. The local memory registry search had no relevant R6 evidence and was not
used for technical conclusions. No Hub, secret, QQ, Git, Model, or trading calls;
no candidate edits; no old suite or author's 20-case suite rerun. In-memory compile
covered 18 source files. Four new synthetic scenarios were run with Python 3.13.3
on this Mac, twice while adding explicit stale-pin/committed-recovery verification.
They use private synthetic roots under this directory, removed after each run.

No real interpreter identity, private config, real baseline/history/locks,
complete 45s/50s chain, kernel seccomp, WAL, power-loss, or full inverse crash
qualification is claimed. The four original launcher/filter source blobs named
in source-index are not present in this scoped package; declared encoded-filter
SHA consistency is checked, not independent full-byte comparison to those blobs.
Original atomic helper can leave an unrecognized temporary file if killed inside
its replace sequence; exact closure recovery conservatively holds such a state.
The interruption test used a clean pre-replace boundary, not actual SIGKILL there.
Main retains the requested actual two-interpreter static construction qualification.

The metadata commit prefix is user-supplied, not locally Git-verified. This report
verifies local custody bytes; it does not certify Git publication or authority.

## Supplied Actual Construction Evidence Update

Reviewed only the newly supplied `../runtime-r6/ACTUAL_CONSTRUCTION_UNITS.json`,
SHA `1ab3bff21eb5a712142c9b3feb9ad7bb1b8609efced1f03c1c843f2bbf219acc`.
No further synthetic cases or scope expansion. Parent PID3535990 / binary6759 /
SQLite3.50.4 / 0.419911s and reader PID3536019 / binaryc0b74 / SQLite3.53.1 /
0.383800s report successful pure construction, without adoption or receiver.main.
The two records have identical 16-target mappings. Independently compared their
14 public image size/hash pairs with the fixed payload/source-index, and their
four explicit core preimage hashes with the fixed baseline: all match. Private
field preservation and protected-preimage nonmutation are reported by these
onsite units, not independently rerun by this reviewer. The user additionally
reports d86 accuracy; this JSON has no separate explicit d86 hash to compare.

Refined decision for THIS fixed R6: pure-construction stage PASS on the reviewed
records. R6-IR-02 is not an observed mismatch or deployment blocker for these
unchanged fixed construction bytes; retain it as an API validation limitation.
R6-IR-01 remains a conditional real baseline-CAS blocker: the old-baseline snapshot
can still be replaced by a new sample at installation time. Resolve it in candidate
code or establish enforceable exclusion of noncooperating target writers before
relying on that CAS. Earlier matching preimages do not close a future race window.

No further code blocker is established by this update. Protected startup, actual
child collection, deadline timing, Git dispatch, and complete 45s/50s chain remain
unqualified, not newly proven implementation bugs. Main can select bounded safe
follow-on qualification within its existing authority. This review does not grant
installation, formal consumption, resources, registry action or production_ACCEPTED.
