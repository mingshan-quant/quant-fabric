# R9 import-stage identity and original diagnostics

Same original Source24 Cloud task and `codex/source24-loader-offline-20261003`
branch. This is an engineering custody candidate, not SDK startup acceptance,
a new task, a grant, or production adoption. All prior payloads remain immutable.

## Actual R8 failure preserved

Mac receipt `a4785e7c91f14ac0121eee0c96c5712f9439bf84`,
`evidence/sdk-r8-onsite-20261005/ONSITE_R8_R1.json`, and its full unit journal
confirm exit 2 / HELD on `loaded_source_path:agent/process_bootstrap.py`.
The receipt has 82 denials (80 outside reads, one credential-file refusal and
one ambiguous relative open), one `tools.approval` warning, and zero-byte
stdout/stderr buffers. The warning was not silence: the R8 handler stored its
hash only. The two observed state.db connects do not prove the later native-home,
empty-ledger, dependency or fixture postconditions, which were after the failure.
The actual launch used the R1 harness preimage; later harness strengthening is
not counted as executed here. Mac owns the harness/OS follow-up.

Official f97608f `run_agent.py:309` imports `agent.agent_init` inside the
constructor; that module imports `agent.process_bootstrap` at line 34 and calls
its stdio installer in `init_agent` at line 2357. The run_agent compatibility
OpenAI entry is also lazy. Cold import does not require construction-stage
process_bootstrap to have loaded. R8 combined absent and wrong-path cases in one
assertion; its receipt does not distinguish those cases. R9 makes them explicit.

`tools/approval.py:344,444` contains `Failed to load permanent allowlist: %s`.
Combined with the recorded boundary reason, the reconstructed text exactly
matches R8 warning hash b016ad65. This is static source corroboration, not a
recovered original log. Its attempted path was not recorded: do not guess it.
Exact source blobs, line references and receipt identities are in source-evidence.json.

## Small runtime closure

Keep these three files together in the new qualified namespace:

- qualify_isolated_import.py
- isolation_boundary.py
- official-source-pins.json

The eleven original static SHA pins and pin-file SHA are unchanged. All eleven
files are checked before import and again when inspecting the loaded set. Ten
are required import/recovery modules. Only process_bootstrap is allowed to remain
unloaded at the import stage, recorded as STATIC_PINNED_NOT_LOADED_AT_IMPORT.
Whenever present, it must match the exact resolved installation path and SHA,
even if a duplicate elsewhere has equal bytes. The final set is checked again
after dependency imports. No constructor is invoked to force a module to load;
construction/runtime qualification remains NOT_GRANTED.

Boundary denials now include bounded filesystem-only requested/resolved paths
and the audit event, never file contents, credentials, SQL statements or network
arguments. Relative open remains refused because audit omits dir_fd: its base is
explicitly UNKNOWN, not guessed from cwd. Details cap at 256 events / 4096 path
characters with a truncation marker. All prior denials still fail qualification.

The new home is private (0700). Four exclusive 0600 files preserve independently
bounded originals: sdk-import.stdout, sdk-import.stderr, logging-warnings.log,
and python-warnings.log. Each retains up to 262144 UTF-8 bytes, including the
exact byte prefix if an excessive write splits a multibyte character. Original
warning messages and available exception text are in the local logging artifact;
the JSON contains counts, hashes and offsets, not warning bodies. Python warnings
retain message/category/location without reopening source files. These raw files
stay in the new home and are not automatically exported into Git or mixed with
production logs. Buffer and artifact identities/limits are reported even for empty files.
Output preservation failure, nonzero stderr, any warning, caught denial, overflow
or truncation remains HELD. No existing artifact can be overwritten or followed
through a symlink. Raw native/direct-fd bypasses are still outside the Python
observer: same-process OS confinement and the native unit journal remain required.

## Limited validation and follow-up

14 new unit/counterexample tests and two synthetic cold-import qualify() tests
run locally. The latter substitute test preflight/source prerequisites and SDK
imports explicitly, while executing the real boundary, SQLite, final gate and
raw writes. They establish control flow only. No installed SDK, AIAgent, Provider,
production path, budget backend or prior suite was executed in Cloud.

Mac may independently qualify this exact closure in its existing protected
one-shot harness, preserving all failures and the four new-home raw artifacts.
The actual R9 loaded-stage and denial-path/warning outputs, strengthened harness
and independent applicable acceptance are still required. Old R8 OS observations
do not become R9 software acceptance. No path expansion or warning exemption is
proposed before that evidence; no own future signature is required to construct
or review this candidate. Financial admission remains HELD; zero-provider import
qualification is separate from finite financial authorization. All previous
spent requests, UNKNOWN costs and failed qualifications remain unchanged.

Rules: original engineering baseline PR4 290b0b8; historical SOP2.16 f5675939;
actual current SOP2.17 per same-task fixed R5 closeout efce0336, without claiming
a new SOP-body verification. Main d2c32a38 checkout is not the engineering baseline.
Git custody is not Hermes acceptance. No queue, signing, merge, deploy, 001/002,
paid call, live DB or environment publication is performed by this delivery.
