# Runtime state consumer r3 — same task, bounded candidate

This adds runnable typed collection and state return on the **existing** observer
poll, receiver lock/state/Git backend and private codex/hub-receipts branch.
Nothing is installed or scheduled here. The accepted communication-r4 custody
event reported by the parent stays separate; no queue-r4 rehearsal or reinstall.
Actual site SQLITE_READONLY_DIRECTORY1544 and old failures remain preserved.

## Reader and WAL route

readonly_sources.py uses explicit original project-root configuration and fixed
14_ledgers roles: canonical DB, latest_node_state, program and supply state. It
never accepts a request-selected root, path, SQL or command. Public projections
drop node auth/private bodies. Source event/generated, observed and collection
times remain distinct; stale program/supply cannot be refreshed by read time.

The canonical opener reuses mode=ro with cache=private, query_only ON and one
original fixed SQL transaction; temp_store MEMORY is connection-local. Modern
SQLite supports live WAL on readonly media with existing readable WAL/SHM. Here
the DB, sidecars and directory must also be nonwritable for the reading process;
missing/unreadable or changed identity stays UNKNOWN. Zero-length checkpointed
WAL is supported; no extra nonzero-size gate. No immutable/nolock URI, database
copy, sidecar creation, recovery, checkpoint or permission change is attempted.
The original fields/authorizer/row/time caps stay unchanged; native error code
and name are now retained without error text or private paths.

Official contracts are fixed by links in official-sqlite-contract.json:
[readonly WAL](https://www.sqlite.org/wal.html#read_only_databases),
[URI flags](https://www.sqlite.org/uri.html), and
[1544](https://www.sqlite.org/rescode.html#readonly_directory).
The code alone does not prove the onsite cause or a fix. No corruption inference.
OS protection and actual VFS/guard behavior still need the original qualification;
Python checks do not prove absence of an attempted O_RDWR before native fallback.

## Typed operation and bounded child

typed-query-example.json shows the fixed schema, cloud-hub-01 target, project
private audience and original Mission request. Only readonly status projection
and at most16 task IDs are supported. No received payload can choose executable
code, module, file/SQL path, shell, credentials or another recipient. The exact
r2 projector retains malformed counts UNKNOWN/null and explicit query_scope.
Claimed/running and PID observations remain separate from engine/acceptance.
Account orders/trades/net and actual fees remain UNKNOWN, never default0.

reader_process.py validates the actual four-role source directory and Python
binary pin, preserves the configured venv invocation spelling, launches an
isolated stdlib interpreter (-B -I -S) through the ORIGINAL bounded runner, and
checks all actually loaded role paths/hashes after return. The directory contains
only runtime_visibility.py, canonical_headers.py, readonly_sources.py and
state_consumer.py; no cached bytecode or shadow modules. Child stdin is a fixed
typed query plus trusted parent service/report DTOs, not executable Git bytes.
All source code/path/OS qualification is original onsite responsibility; a
binding object is not a grant or automatic acceptance.

assemble_reader.py can construct only a **NEW isolated** four-role directory
from these three new reader files plus fixed r2 projector11d9cabc... from
b73d4ae8. It refuses existing output and altered r2 bytes; emits a candidate
binding, not an installation/qualification or write to any live config/DB.

## Original poll and feedback integration

The derivative hub_github_delivery.py only adds the optional state hook shown
in receiver_state_delta.patch. Original custody algorithms, old entries,
history/marker handling, auth, lock, interval and remote are unchanged. Parent
companions use state_gateway.py/state_feedback.py/reader_process.py. Original
integrator must bind their actual load paths/SHA, config CAS/restore and independent
acceptance before adoption; this task does not supply its own future signature.

The existing queue MAY carry one optional state_request object using the fixed
typed schema. Existing requests list/schema remain. Root/Dot remains sole queue
writer; this task never writes a queue. Existing configured request_branch and
request_path supply the control provenance; no second queue/service/scheduler.
readonly_state in the original receiver config is the explicit reader binding
emitted by assembly. Absent binding produces HELD. No configuration is changed.

At each original poll, already-fetched control data is validated, then one typed
request is handled under the existing receiver lock. Services reuse the original
is-active semantics for four fixed units, probed only for a new observation. Report
window DTO is optional from the original qualified getter; absent means NOT_CONNECTED,
not report regeneration. This candidate does not exec-load a broad report reader.

State return is a DATA envelope under states/<business_identity>.json on the
same original private feedback branch; custody receipts/ and their validator
are not repurposed. It binds request identity, actual control commit/path/raw SHA,
typed field SHA, response/snapshot SHA, collection and prepare times. The original
Git commit and unique creation history prove publication; the envelope does not
pretend to know its own future commit or formal acceptance.

Response freezes in the existing state directory before push. Push UNKNOWN or
ACK failure is preserved; next original poll finds the immutable remote witness
before any new snapshot/service probe. Changed bytes for a reused request ID,
wrong source/target/audience/time/hash, changed remote history or unknown push
cannot become success. New live information needs a new business request identity,
not a new Cloud task. Old snapshots retain original collection time on recovery.

## Evidence and remaining real qualification

16 distinct new tests passed; first14 plus affected3/2/3 outputs are preserved.
Actual separate-process readonly WAL fixture saw committed WAL data with all
three hashes unchanged; concurrent synthetic writer changed WAL while the old
reader transaction stayed at commit1 and a fresh reader saw commit2. Missing
sidecar/schema, writable profile, source/Python drift and request/response schema,
identity/hash/time/authority failures were exercised. Real LOCAL bare Git tests
proved same-branch state return, old custody bytes unchanged, applied-push UNKNOWN
and marker ACK recovery without a new read/push. Gateway lazy probing was exercised.
No old20+1/9, live SQL/service/network, Provider/Worker/QQ or production writes.

The parent reported a different turn's unidentified platform safety failure.
Own tools had no rejection/block; progress-checkpoint.json preserves UNKNOWN
action identity and the last successful Shell checkpoint. This did not justify
retries, another route or actor. Native r3 publication is recorded separately.

Exact onsite1544 URI/uri flag, runtime/guard identity, DB/WAL/SHM/-journal
read/mount/open metadata and failing first SQL are still **NOT SUPPLIED** in this
Cloud turn. See diagnostic-request.json. Source collection and natural no-Mac
return are NOT_RUN_NO_REAL_BINDING, not GO. Actual original queue producer support,
readonly child profile, module/config/observer binding and feedback natural return
remain qualification inputs. Financial status HELD; historical fees UNKNOWN.
No Root/key/budget/signature/grant,001/002, merge, deployment or production adoption.
