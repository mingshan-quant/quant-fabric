# Capture ABI and process signal closure

Use this two-file runtime closure for the original coordinator's zero-egress
check. All R1 contract/spec/protection/material requirements remain applicable:
fixed metadata cdc5b9916e335769eaec4e535f92ecf0c2cceb39, payload
c37a8612aceb587b040381f89fca2fd9d11b0fc3, original CONTRACT.md in
evidence/source24-zero-egress-compat-r1-20261007. That first pack is preserved and
not the recommended final execution version.

During fixed-delivery ABI verification Cloud read the REAL original native
capture parser: a `type=result` requires a nonempty actual SDK session_id. R1's
generic inspection terminal omitted it. This increment reads ONLY the actual
R3 SDK-produced native-start.json after SDK construction and validates task/target
identity; successful inspection cannot invent or omit the session. Pre-SDK failure
has no observed session and emits qualification_result, remaining HELD/incomplete
under native capture rather than manufacturing SDK provenance. Inspection status
does not imply Provider finish_reason/completed, decision, formal acceptance or fee.

Also deny kill/tkill/tgkill/pidfd_send_signal in this process-local unit. Empty
ephemeral state/recent empty scratch cannot authorize signals to production
processes. If an SDK cleanup attempts a forbidden operation it remains a bounded
failure/warning requiring review, never permission to relax protection.

Two affected new tests passed (0.005s) using the source-pinned REAL native Lines
parser and explicitly synthetic SDK-start metadata, no provider/SDK/capture run.
R1's16 new tests are reused, not rerun. Only the two runtime files change from R1;
all scope/inputs/Python/config/native task guard/expiry and readonly limits stay.
No old R7/R11/economics/report replay, no script from the rejected metadata pack.

Execution still belongs ONLY to original coordinator: import namespace_profile,
call prepare(spec) with existing exact actual materials/role observations, use its
argv under the existing local capture flow while the preparing process remains
alive, then release(c). Verify original artifact chunks/ends/full SHA index and
actual terminal. This qualification entry never launches systemd by itself.
Real effective unit, filesystem targets, class/source/loading and socket/FD alias
negatives remain NOT_RUN_BY_CLOUD. Failure/missing target is exact HELD, not future
signature waiting. No reserve/unblock/Provider, finance permission or002 release.
