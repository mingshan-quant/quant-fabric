Fee send-once r5: fixed Hermes 0.21.5/f97608f stream timeout compatibility

This successor changes only sdk_once_policy.py and native_governance_once.py.
Approval, physical-send guard, peak reservation and outbound wrapper remain the
exact r4 bytes. It does not adopt Hermes 0.21.6/818c13be: that version requires
separate source and installed transport qualification.

Main originals at 12df35fd6d0fbf9a110e793e627771dce056a12b demonstrate that the
stream helper constructs a new HTTPX per-request timeout: write1800/read600,
despite client.timeout420. Both helper sources match the actual loaded sources.
The extracted function fixture preserves the source algorithm, with indentation
removed only. It is not a substitute for an installed AIAgent qualification.

The runner sets supported HERMES_API_TIMEOUT and HERMES_STREAM_READ_TIMEOUT to
420 after dotenv and before AIAgent construction. This is process-local; no
production config/cache, SDK helper or shared service is modified. Provider/model
request timeout fields retain their source precedence and smaller positive values.
Both explicit fields must independently be finite, positive and <=420, including
a provider value masked by a model override. Config/environment/client/rebuild
drift fails before the physical transport. Final HTTPX request.extensions.timeout
is still checked by the unchanged guard; timeout is not server cancellation or a
billing proof. The safe timeout binding is recorded in the private native identity.

CLI remains the r4 single-business-session interface:
  <actual-Hermes-venv-python> -I -B <absolute-runtime>/native_governance_once.py
    --execute --directory <existing-fixed-STATE>
  or --inspect-request in place of --execute.
STATE is the exact peak_send_once.STATE value; do not rename it or create a new
reservation. Inspection reserves the same business-session identity and cannot
be followed by a second SDK constructor. Tests use no business session or sockets.
The adjacent five-file runtime closure and the original qualification-r4.json,
HERMES_GOVERNANCE_REQUEST.md, current approved original and true applicable source
qualification are required. Null amendment/send-review pins are deliberately
unchanged. Future review/acceptance is not needed to compile this candidate.

Run only the new isolated tests from this delivered directory:
  python -B -m unittest discover -s tests -p test_timeout_binding.py -v
Dependencies: Python3.11+ and HTTPX0.28.1. Fixtures are included; no parents2/inputs
or external delivery checkout is needed. Twelve tests passed on Cloud Python3.12.14
with real HTTPX0.28.1, exact extracted stream/config algorithms and synthetic config
and agent doubles. They reproduce the original failure and cover source-supported
stream controls, nonstream/rebuilt final request extensions, smaller settings,
invalid/conflicting/masked fields, post-bind drift and the unchanged final guard.
All five runtime modules compile. No old full SDK suite or native session rerun.

Main next qualification: use its installed0.21.5 source-pinned venv and zero-network
synthetic HOME, verify the actual stream request reaches the guard with all four
timeout extensions <=420, then assess actual source/retry/one-session controls.
Production config with an explicit incompatible timeout must be HELD, not rewritten.
Actual installed qualification for this successor is PENDING; fixture PASS is not
permission to dispatch or acceptance of a governance decision.

Peak hard reservation remains2.162688 CNY (1048576 input at2/M +8192 output at8/M).
The actual approved1.60 CNY remains HELD; offered2.17 approval has NOT been received.
Approval expiry remains2026-10-10T00:00:00Z (08:00BJT), not the obsolete offpeak
engineering window. Charge is unknown/null; no send, no refund or replacement ticket.
Provider calls0, Cloud SDK business sessions0, deployment0, economic execution0.
Actual Cloud model/routing NOT_EXPOSED. SOP2.19 was actually read in this task;
its exact snapshot identity is in READ_RECEIPT.json. Historical failures are retained.
