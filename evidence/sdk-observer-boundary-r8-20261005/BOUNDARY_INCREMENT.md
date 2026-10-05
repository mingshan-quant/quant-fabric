# Source24 qualification boundary r8: three observed counterexamples

Same task and branch, current SOP2.17, engineering custody only. R7 originals, R6/FIFO code and old11 tests stay unchanged. This increment modifies only isolation_boundary.py, the qualifier's output predicate/status and the pins for the directly relevant official SQLite helper.

## Relative dir_fd opens

Independent R7 review showed a same-process os.open(relative, dir_fd=outside) escape, including when the allowed readonly outside directory descriptor is opened AFTER guard installation. CPython's open audit carries file/mode/flags, not dir_fd (official Python3.11 audit table and local3.12 observation indexed in audit-evidence.json). We therefore refuse ALL relative pathname opens instead of guessing cwd or patching only one os.open reference. The native posix.open alias also reaches the audit denial. Absolute home open and bound home fd remain allowed. Legitimate relative operations, even relative to a home fd, now fail closed with relative_open_base_unobservable; a future source-compatible need must be qualified, not silently allowed.

## SQLite ATTACH

Main connection audit does not observe the subsequent ATTACH filename. Boundary.install wraps the standard sqlite3.connect; a context-local controlled connect scope lets only that native constructor through the audit. Stale connect aliases/direct unguarded constructors fail closed. Custom connection factories are refused. A deny-all SQLITE_ATTACH authorizer is installed before the new connection is returned; its denial is latched even when SQL errors are caught. Main-home schema/query operations remain allowed. Attached home DBs are intentionally also unsupported, avoiding an unobservable relative/URI base. Official f97608f hermes_cli/sqlite_util.py uses the standard connect path with no custom factory and is newly source-pinned.

An attempted authorizer installation on sqlite3.connect/handle first failed locally because that event precedes completed Connection initialization. This failure is retained; final code installs only after controlled native connect returns. No SDK warning or failure is swallowed into a pass.

## Output-bound failure

BoundedOutput now latches exceeded before raising, and identity retains attempted-byte/exceeded metadata. The actual final qualifier expression requires both streams' flags clear plus bounded stdout.used; a swallowed stdout exception cannot produce software PASS. Two tests execute that actual AST success expression for exceeded and within-bound data.

## Software observation is not an OS sandbox

The software can observe the listed audit events, guarded standard SQLite operations and its own output streams. It cannot prove arbitrary native/direct syscalls, raw writes through existing descriptors, preexisting SQLite handles, or an authorizer subsequently replaced by native/SDK code. It does not certify complete read/write/network isolation. os-preconditions.json makes actual PrivateNetwork/strict filesystem, unique nonproduction writable area, excluded production state/credentials, fresh handles/environment and preserved finite limits externally verifiable execution/qualification prerequisites. Actual effective unit/namespace/access evidence is required; requested properties or a Builder boolean are insufficient. A synthetic outside canary must remain blocked by OS itself in the qualification namespace, without touching production data or making network/model requests.

Even successful software observations now return SOFTWARE_OBSERVATIONS_PASSED_OS_QUALIFICATION_PENDING; no OS/full-SDK/production acceptance is granted. Constructing and independently reviewing this candidate requires no future self-signature. No OS protections, file permissions, production DB, Provider, source authority or budget changed in Cloud.

## Exact validation and handoff

Final command: PYTHONDONTWRITEBYTECODE=1 python -m unittest -v test_dirfd_open test_attach_output,6 passed/0.160s/exit0/chunke40186. Tests only the new readonly-root dir_fd/native-alias negative and absolute-home positive, outside ATTACH refusal and standard main-home positive/stale-alias refusal, and swallowed output-limit failure/normal output. Fixtures are synthetic, in disposable local directories. No SDK/Provider/network/production path or old11 suite ran. Initial two dir_fd cases remain preserved separately; changed strengthened counterexample justifies the final rerun.

Runtime closure is this version's qualify_isolated_import.py + isolation_boundary.py + official-source-pins.json together; standalone tests/evidence require no production install. Existing R7/R6 packages stay referenced at their fixed payload/metadata identities. Next receiver is original Mac onsite integrator, Dot existing custody and applicable independent reviewer/Hermes acceptance. Real bound-venv compatibility, effective OS containment/access evidence, narrowed independent review and applicable Root/Registry/installation adoption are still pending. Financial HELD and spent two probes/cost UNKNOWN are unchanged; no grant, successor12/Jev borrowing, paid retry, queue, merge, deployment,001/002 or trade. Actual routing NOT_EXPOSED. Mission/live-trading readiness remains incomplete.
