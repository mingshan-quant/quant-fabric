# Early failure receipt and actual gateway JSON R4

Same original Cloud task/branch, two specific coordinator-supplied onsite
counterexamples only. Frozen R3 payload1711c9ffc8f93069ec176ba7588f2ed7281832f7 /
metadata90d481b94097b9a71072e5b1c99ea95ee30b6dad is unchanged. Its limited
independent3/3 GO and subsequent real qualification failure are different scopes.

Original coordinator reports one real R3 qualification at
2026-10-06T23:43:12.750Z–23:43:13.059Z, exit2, raw_complete true, no timeout,
no successful OS checkpoint/session/wire or Provider/claim/reserve/unblock. The
specific failed check/error class was NOT_RETAINED. Private retention remained
empty; the native parser correctly found no result. Cloud did not fetch those
private originals or rerun the check. Supplied receipt SHA
c82c184a20e7110ca562a4ad81192f10621696914c89ff1f05e85d79f0ba3a08
is a coordinator-reported identity, not a Cloud byte verification.

The R3 blind spot is reproducible in its main: check_os fails before
boundary_verified, then saving its private result is itself gated by
boundary_verified. Its public whitelist omitted the primary error. R4 adds a
static vocabulary of requirement check IDs, phase/group and error-class enums,
plus a bounded numeric errno. Full exception strings, filenames, paths, class
names outside the whitelist and arbitrary SDK values remain absent from stdout.
The original parent native capture persists this factual safe frame; a frame is
not a new signature or acceptance. Unknown runtime exceptions honestly retain
UNCLASSIFIED_EXCEPTION and the observable phase/group/class, no inferred cause.

Before full OS boundary verification: do not write raw/warnings/index files, do
not read native-start or reconstruct a session from that unqualified directory.
Return qualification_result HELD, os_boundary_verified=false and
raw_evidence_status=NOT_ATTEMPTED_UNVERIFIED_BOUNDARY. This distinguishes a known
candidate failure from the unavailable original-retention capability. Parent
capture failure/missing_result remains expected. After verification the same
private bounded original output procedure is retained. Its separate failure
diagnostic cannot overwrite the primary inspection diagnostic.

Separately, the coordinator has established gateway.pid as an actual250B JSON
object with pid/hermes_home fields, not a decimal integer file. R4 binds an int
pid (excluding bool) to the role's actual service MainPID, and hermes_home to the
same original role/home and resolved home. Extra native metadata is tolerated;
duplicate keys, wrong types/home/pid, legacy integer and >4096B are rejected.
Production gateway format and role identity are never rewritten. This necessary
compatibility fix is NOT asserted to be the unidentified R3 stopping point.

Runtime closure: namespace_profile.py (byte-identical R3) + inspect_child.py.
prepare/spec/protection/canary-holder/expiry/capture contracts remain as R3;
use the NEW actual child hash, never execute a stale child under changed metadata.
Signal denial probes, original_streams/artifacts/session functions are AST-equal
to frozen R3; old tests not rerun. Seven new pure/synthetic tests pass in0.477s,
including early failures with a secret canary and pre-existing fake session in
an unqualified output directory: no raw export, no directory modification and
no fabricated native result. No SDK/systemd/Provider/production probe executed.

Actual Shell available2026-10-06T23:50:26.493733Z /workspace uid1000; no tool
transport error, environment/task rebuild or old publication repeat. Requested
Sol/High actual routing NOT_EXPOSED. Same original reviewer incremental review
and original coordinator recovery qualification remain pending. Source24 task
fees UNKNOWN, finances HELD and001/002 unchanged.

Daily report branch is paused at
/workspace/report-source-bindings-r10-20261007/PAUSED-CHECKPOINT.json. Fourteen
new tests last passed; subsequent pure producer adapter/fixture delta remains
unverified/unpublished. Its own five-source candidates and initial failures are
preserved, separate from this fixed two-file Source24 closure.
