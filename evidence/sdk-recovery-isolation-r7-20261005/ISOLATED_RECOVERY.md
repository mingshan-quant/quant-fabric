# Source24 isolated import/recovery candidate r7

Same original Cloud task and branch, current SOP2.17; historical SOP2.16 retained. Financial admission remains HELD. R5 code and original R6 payload stay unchanged. No grant, issuer, queue, scheduler, Root or production replacement is created.

## Fixed source and root cause

Official NousResearch/hermes-agent f97608f178d1ffeca59860195ab7da295f7c8e5f run_agent.py was independently read:90983B/SHA244da863d3c21591a3b5326dc14c2962d4e31131dda52df628502cd9fcbfea33/blob83f121f968468ec0a58466e1ef4121a7cf2ccb40, matching installed identity. Source-index.json identifies bounded official helpers; their full bodies are not copied into delivery.

run_agent.py:135 imports model_tools. model_tools:148 calls discover_builtin_tools. tools/registry.py:96-142 scans/imports self-registering modules, including tools/process_registry.py (registry.register at2626). ProcessRegistry() at2443 runs __init__:618-624, calling restore_undelivered_completions and catching exceptions into the observed warning. tools/async_delegation.py:308 invokes recover_abandoned_delegations and a write transaction; _connect:101-114 creates/secures/migrates state.db. Empty results do not make the import read-only. Ignoring the warning cannot qualify recovery.

The supported DB path is native get_hermes_home()/state.db. hermes_constants.get_hermes_home follows context override then HERMES_HOME; get_process_hermes_home follows HERMES_HOME. Process checkpoints also follow that home. No separate DB override is invented.

## Qualification-only entry

qualify_isolated_import.py is one-shot, for the actual bound venv. It checks fixed interpreter/venv, cold SDK process, official source pins, final loaded source and dependency origin/version. It creates a fresh private home under the explicitly supplied writable qualification parent (restricted to /tmp or the exact previously observed R5 report qualification area), writes a tiny synthetic no-secret config, sets native HERMES_HOME before imports, filters inherited credentials/proxies/plugin environment, disables bytecode writes and imports original run_agent. It constructs no AIAgent and requests no run/Provider/native capture or real acceptance.

No production config, dotenv, auth, DB, history or queue is copied. R5's actual production-config qualification stays separate; this synthetic config cannot replace it. Original run_agent loads project dotenv, so any attempted .env/.op.env/auth access is refused and latched. If actual installation needs it, return HELD; do not patch the loader or enable credentials to obtain a pass.

isolation_boundary.py installs an irreversible per-process audit guard. Only the new home permits file/SQLite writes; reads require bound source/runtime roots. SQLite URI, symlink/unbound fd/dirfd, outside files, network, subprocess and process-kill attempts fail closed. Bound descriptors use /proc/self/fd. Denials remain latched when SDK catches exceptions. Restoration warnings, Python warnings or stderr also prevent a pass. Post-import checks bind actual native DB path, observed SQLite connection, empty new async ledger and actual loaded source/dependency identity. Output evidence retains hashes/counts, not secret/config bodies.

The audit guard supplements OS containment; it does not replace it or certify C-extension behavior. Mac must retain PrivateNetwork=yes, ProtectSystem=strict and finite CPU/memory/time caps, with only an explicitly owned new qualification area writable. The program does not assert these systemd properties; an independent fixed OS receipt is required. Its successful status is only ISOLATED_IMPORT_RECOVERY_CHECK_PASSED, never full SDK execution/production qualification. No future signature is required to construct or inspect it.

Invocation ABI: actual venv Python qualify_isolated_import.py --installation <actual Hermes installation> --sandbox-parent <explicitly writable owned qualification directory>. Use a fresh process, never an active service or production home. Cloud did not execute this on Hub. qualification.json persists in the new home; its DB/SDK output is not a production export.

## Direct FIFO correction

hub_canonical_accept.py is the R6 candidate plus O_NONBLOCK in its existing O_RDONLY|O_NOFOLLOW open. Immediate fstat rejects FIFO/non-regular before read on the opened inode; no lstat-only check. All other code, no-overwrite and content-version semantics are unchanged, recorded in fifo-delta.json. Dot's R6 review is not rewritten.

## Offline evidence and next step

Initial test_fifo_boundary + test_isolation_boundary:8 tests/0.334s exit0 (chunk0b3747). After adding exact native-home source routing, test_isolation_boundary only:7 tests/0.324s exit0 (chunkeb5248); the2 unchanged FIFO cases were not rerun. One additional preflight-only case passes (tests-preflight-final.txt): a wrong/unavailable installed environment returns a durable stdout HELD_PREFLIGHT_FAILED/exit2 without SDK import or creating state. A separate fixed-parent negative case also passes (tests-parent-bound.txt): outside-root parents refuse before any SDK/state creation. There are11 distinct new checks. Original R5/R6 eight-case and historical suites were not rerun. Tests cover FIFO/regular descriptors, native home/DB-path functions in synthetic homes, isolated SQLite/cache writes, outside read/write/SQLite rejection, swallowed denial latching, credential/symlink refusal, bound fd publication and environment/pin filtering. No installed SDK, Provider/network or production mutation executes. Original recovery SQL/schema and full SDK startup were not exercised; fixtures are not onsite qualification.

Next receiver: original Mac onsite integrator; Dot custody; applicable independent reviewer/Hermes acceptance. Required next evidence is actual bound-venv zero-network/strict-filesystem isolated import receipt, including failures/warnings/denials; actual helper source drift check; scoped independent review of this entry and two FIFO cases. Financial authority/inventory/allocation/finite cost, Root/Registry/independence/installation acceptance and full SDK startup/production adoption remain HELD. Old two probes stay spent/incomplete, cost UNKNOWN. No successor12/Jev borrowing, grant, paid retry, live DB operation, key/security change, deployment, merge, queue,001/002 or trade occurred. Actual routing NOT_EXPOSED; Mission/live-trading readiness incomplete.
