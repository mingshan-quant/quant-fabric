# Canonical readonly availability — bounded analysis, same Source24 task

This is source analysis and an immutable feedback read, not a guard fix or a
new database query. Original r6/r7, material R2, failures and finance are unchanged.
Dot's control handoff produced an actual fixed partial feedback: commit
`825a479be85a769f9617328c8574f52936ffa6db`,
`states/d4854d0968320c8c436df7514c6d566040da3e6dfbd88e513fa8dbd680252ae4.json`,
9756B/SHA `ab25aba4c651bdfd5963b49c99048e6113bbe12eb85cad1fd2726e0518e0f9d7`.
Cloud fetched and hash-checked these existing bytes, without a new typed request,
DB read or resampling. Natural-trigger attribution remains the Dot/Mac report;
complete live timing and sixteen-target postcheck are not inferred from Git.

## Two different failures

The fixed response collected at 2026-10-06T14:30:24.767954Z (22:30:24 BJT) is
OBSERVED_WITH_GAPS. Its canonical diagnostic is a ValueError with
STRICT_READONLY_PROFILE_NOT_PRESENT; sqlite_error_code is null. Actual response
reader hashes match cached readonly_sources4b8c... and canonical_headersd2e1....

`readonly_sources.py:105-106` requires database readability, false database W_OK
and false directory W_OK. This is before header inspection and before connect at
line118, so this response is not a new SQLite1544. The feedback omits the individual
access booleans; it cannot identify which operand failed. Prior original wrapper
metadata reported DB/directory os.access writable while OS syscall writes were
forbidden. `os.access` is permission metadata, not evidence of the active seccomp
write filter; this extra precondition is not a SQLite read prerequisite. The code
itself notes at100-101 that its metadata cannot prove VFS open behavior. Merely
changing file modes to satisfy it is outside this task and not a sound diagnosis.

The legacy error is **1544 SQLITE_READONLY_DIRECTORY**, distinct from
1288 SQLITE_READONLY_CANTINIT. Official documentation classifies1544 as inability
to create a required journal in the database directory. This is not proof of a
corrupt DB, nor proof that SHM specifically was the failed file.
[SQLite result-code contract](https://sqlite.org/rescode.html#readonly_directory).
Known old metadata, retained in r4 verification, is Python3.11.15/SQLite3.53.1,
DB392421376B with WAL format2 and absent WAL/SHM; open/pragma/BEGIN succeeded before
the first watermark SELECT failed. Those are earlier observations, not fresh stats.

Current upstream Unix VFS source includes WAL in its journal-create classification
and can return1544 after a new journal/WAL open fails EACCES. This explains how a
SELECT requiring first pager/WAL initialization could meet this error without a
SQL UPDATE. It is a consistent hypothesis, **not** proof of this installed build's
exact denied file/open flags. Actual VFS/source-id and original denied-event evidence
remain necessary for that attribution.
[Official Unix VFS source](https://sqlite.org/src/doc/trunk/src/os_unix.c).

## SQLite condition versus our profile

SQLite3.22+ documents live readonly WAL support with readable existing WAL/SHM,
permission to create them, or immutable mode. The last two options conflict with
this reader's no-source-writes/live-file contract. Existing readable coherent
sidecars are therefore the applicable documented route for this strict reader;
reader-side creation/recovery remains forbidden. Absent sidecars with WAL header2
do not establish corruption, an empty database, or absence of accepted tasks.
[Official readonly WAL contract](https://sqlite.org/wal.html#read_only_databases).

query_only rejects SQL data changes but is not a full readonly VFS guarantee and
does not itself preclude checkpoint behavior.
[Official query_only contract](https://sqlite.org/pragma.html#pragma_query_only).
Keep the actual protected child, mode=ro, source/path bindings, fixed authorizer,
row/time budgets and UNKNOWN-on-failure semantics. A future reviewed profile
revision could use the already verified actual child protection/source witness
instead of making os.access nonwritability a hard prerequisite. No guard is edited
here, and that revision alone would not repair known missing-WAL availability.
Immutable/nolock on a live DB, raw main-file copying, or synthesized sidecars are
not recovery routes.
[Official URI contract](https://sqlite.org/uri.html).

## Existing reusable source contracts

- `runtime/hub/reporting_snapshot.py:562-584` already has a mode=ro/query_only/BEGIN
  canonical getter with watermark. At711-741 it retries only the bounded timeout
  class; a directory/availability failure is not retried. This is source reuse,
  not a qualified standalone service. The complete reporter is broader than the
  typed128-row/2-second fixed metadata query, so importing it wholesale is not a
  minimal no-write repair.
- Fixed cached `qf-daily-20261004-bj0600` revision1 (477572d original delegation)
  reports canonical READ, watermark5609/ac23e972..., writer epoch6caf7b13..., observed
  2026-10-03T22:00:02.969013Z. This proves an existing historical published projection
  under its report contract. It does not supply current raw task/result headers or
  authorize changing its frozen observation time. Reuse as historical/report context
  only; report_summary is currently SOURCE_NOT_CONNECTED and remains a separate gap.
- `runtime/hub/qf_snapshot_db.sh:12` invokes SQLite `.backup` from a mode=ro source.
  Its comment mentions VACUUM INTO, but the executable line is .backup. It creates a
  destination file and requires a readable source. It is not an already published
  snapshot nor a remedy when source opening itself fails. This turn does not execute
  it or copy the392MB DB. The underlying backup API supports a consistent destination,
  which would still need source/watermark/coverage/publication binding if later used.
  [Official backup contract](https://sqlite.org/backup.html).
- `runtime/hub/v8_canonical_kernel.py:416-421` status calls `_connect`, which at55-63
  creates the parent directory, opens rw and sets journal_mode=WAL. Its name does not
  make it a no-write query service. Do not use it in this protected child.

These three cached Hub-source snapshots have explicit original source-manifest
bindings and SHA in source-index.json, but current installed hashes were not freshly
verified. No qualified canonical readonly API/service contract was established in
this bounded cache analysis; this does not assert global absence or invent an endpoint.

## Minimal next action, owned by original Mac/source owner

Reuse any same-item onsite work already active. First consume existing failure and
postcheck originals, not another query or resampling. Needed fields are:

1. Original1544 unit/PID/time, failing stage, wrapper/guard and SQLite library/source-id/
   VFS identity; same-event denied filename, syscall/open flags and errno if retained.
   Current profile's individual R_OK/W_OK booleans only if already in the postcheck.
   If an event was never captured, retain NOT_OBSERVED rather than guess.
2. If reusing the original reporter or backup tool, fresh **source-only** identity for
   `/opt/quant-fabric/10_scripts/reporting_snapshot.py` and
   `/opt/quant-fabric/10_scripts/qf_snapshot_db.sh`. No secret config or DB bodies.
3. If the original source owner already publishes a suitable bounded canonical
   projection or service, supply its actual implementation path/SHA, existing output
   path/schema, source watermark, observation time, coverage and consumer mapping.
   No guessed production filename or nonexistent interface is a prerequisite.

An applicable existing source-side projection is preferable to a full DB copy.
For direct live access, source owner must supply a coherent already-readable WAL
exposure that works under the unchanged no-write protection. Source maintenance,
persistence/checkpoint policy or publication implementation is the original owner's
separate production action; this report does not authorize or perform it. A future
narrow candidate-only profile repair can remove the unnecessary access-metadata gate
while preserving the actual protective contract. Full current canonical visibility
still needs source availability and qualification. Technical observation need not
wait for a research fee grant; Provider/Worker/001002 remain zero, finance HELD and
historical probe costs UNKNOWN. This analysis does not claim the problem is fixed.
