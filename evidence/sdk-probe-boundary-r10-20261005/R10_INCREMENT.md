# R10 exact probe compatibility under the original isolation

Original Source24 Cloud task / codex/source24-loader-offline-20261003.
Primary repair address G2.3; effect on O1.3. New evidence namespace only.
R8/R9 failures, signatures, hashes, raw warning and resource history stay unchanged.

## Fixed counterexample and root

Mac 7483042c51e9ad57133be17ca711dea5f8c15597 proves R9 error=null,
ten actually loaded SDK pins and the static construction-stage bootstrap pin,
fresh native-home/state and four dependency postconditions. Twenty-four OS
observations are true. It still returned HELD/exit2: 77 cgroup reads, three
proc/stat reads, one nonexistent new-home .env lookup and two editable placeholder
file lookups were refused. The 112-byte original tools.approval warning is fixed
in that commit. Postflight fe98bcaf2438019e6a2811ae8e60e7f453810f2d confirms
.env absent, home owner65534/mode0700 and the original synthetic config hash.

The fixed SDK source shows load_config_readonly -> ensure_hermes_home ->
initialize_home -> secure_dir -> apply_secure_dir_policy -> container detection.
That detection reads /proc/1/cgroup and, if necessary, this process's mountinfo.
Its helper catches OSError, whereas the old boundary raised RuntimeError.
The permanent-allowlist loader catches the resulting failure and emits the
recorded warning. Missing command_allowlist itself already means an empty set.
R10 changes no approval setting, allowlist, config bytes, SDK source or logger.
This is static chain corroboration, not recovery of an actual R9 call stack.
Mac's additional psutil CPU/time caller finding does not prove the precise three
proc/stat stacks. R10 records code-only caller locations to resolve attribution.

## Four-file runtime closure

- qualify_isolated_import.py
- isolation_boundary.py
- editable_observation.py
- official-source-pins.json

Keep all four beside one another; only the qualifier is the entry. Existing CLI,
original venv, exact installation, cold process, new private home and protected
Mac one-shot harness remain required. No AIAgent is constructed or run.
Original eleven static pins, four dependency pins, bootstrap-stage checks and
all source origin checks remain. os-preconditions.json is the unchanged R9 file.

Only exact readonly /proc/1/cgroup and /proc/stat opens are newly permitted,
plus the fixed SDK's source-explicit /proc/self/mountinfo fallback. The latter is
bound to the current process's resolved mountinfo, never another PID or arbitrary
/proc subtree. Aliases, other proc files and writes remain refused. Native open
still runs under the OS's existing restrictions; no contents are copied into
the diagnostics. This is an explicit narrow read policy change for independent
review, not clearing a deny list or silently rejudging R9.

Only an exact new-home .env readonly lookup with lstat-proven absence gets
deterministic ENOENT. The audit hook raises before native open can resume, so a
concurrent materialization cannot cause a credential read. Existing files,
including dangling links, and every credential write remain refused. Other
credential paths and all production secrets remain refused. No .env fixture,
approval flag, HERMES_CONTAINER override or permanent allowlist is introduced.

The one exact editable placeholder is allowed only as a virtual missing-file
lookup, not a relative open. Before import, the qualifier observes its sys.path
membership, registered _EditableNamespaceFinder._path_hook, preloaded module
file in the actual venv, function globals/code origin and three package mappings
to the actual installation. It records that source's actual SHA and rechecks the
same registration after SDK/dependency imports. This is actual loaded-source
observation, not an invented fixed source pin or a claimed installed setuptools
version. Unknown/mismatched registrations fail preflight. A materialized file or
symlink fails; even a dir_fd cannot turn the virtual query into an outside read.
Arbitrary relative paths still fail. The observation never calls a finder method.

Permitted reads and absent queries are recorded separately with bounded code-only
caller locations: filename/function/line, never locals, arguments or source lines.
The original denies are retained, not removed. Truncated observation evidence
also keeps qualification HELD. Every remaining warning, stderr, denial, overflow,
raw-preservation failure or source drift still fails. R9's four bounded original
stream/warning artifacts remain exclusively in the fresh home, never auto-exported.
Native/direct-FD blind spots still require OS confinement and the native journal.

## Limited validation / actual consumer

14 new boundary and editable-source tests passed; two new synthetic qualify()
interface cases passed, including post-import registration drift and original
artifact preservation. The exact upstream setuptools83 finder template, fixed
SDK host helper and approval parser excerpts are small source-bound fixtures.
Only the helper/parser fixtures and synthetic SDK replacements run locally;
no installed SDK, full import/recovery, Provider, AIAgent or production path runs
in Cloud. No R9 old suite is repeated. Local kernel probe tests return only
metadata, never kernel-file bodies. These are engineering tests, not acceptance.

Mac is the existing consumer for exact fixed R10 closure qualification under
the same env-i/nonroot/cap0/seccomp/socket/strict-filesystem/masked-secret/SQLite
protection. Applicable independent review must evaluate both permitted and refused
sides. The actual installed editable origin/mappings, full R10 postconditions,
remaining warnings/denials and raw originals must be observed, not filled in.
Do not weaken the harness, copy accepted runtime to another Root, require this
candidate's future signature to construct/review it, or retry any paid probe.

Financial admission remains HELD; the two historical paid probe costs remain
UNKNOWN. Zero-provider qualification is not a financial budget. This delivery
does not sign, deploy, merge, mutate a queue/DB, release request002 or create a
new grant, Root, scheduler or task. Git custody is not Hermes acceptance.

Current SOP2.18 is the legal fixed 7483042 repository copy, 48365 bytes /
c664affee9b28ddb0887bb7d9f0ada3a57ef87aabb3dff2b620708e90db0b0d2.
The first local copy had one extra trailing LF; Shell482055 corrected only that
local byte and verified the original identity, reconfirmed by 65bdf0. Original
SOP2.16/2.17 receipt baselines are retained. No homepage/root-governance editing
or competition with the documentation follow-up is part of this code payload.

One optional hinted caller read at fixed SDK path security_audit_startup.py,
lines60-88, returned github.fetch_file isError=true. Its native error body was
not retained by the orchestrator; the reason is UNKNOWN, not guessed as 404 or
approval denial. That read was stopped without retry/other route and is not used
as verified source or a dependency of this candidate. The fixed runtime/config/
startup_fast sources and actual R9 paths suffice for this bounded repair.
