# Worker165 Caller R3: SQLite Exact Task Match

Status: **LOCAL_SQL_DELTA_WITH_MAIN_MEASUREMENT_PENDING_INDEPENDENT_REVIEW**.
R2 remains frozen. No SSH, production DB query/write, dryrun, ingest or paid call
was performed here. Main has supplied one actual measurement of the new SQL.

## Evidence And Choice

Main's `D165_TASK_DOMAIN_ACTUAL.json`, SHA256
`7013e7cacb86bed3f1b7c424442819eb145fc115a70737b5a968980dae369679`,
records 5496 rows / 38174142 payload bytes returned to Python in4.966806484s,
matches empty, SCAN outbox and the original5s deadline. That single completion
leaves about0.033s; it is not accepted here as robust performance closure.

R3 retains R2's source-backed canonical tasks identity domain but moves exact
top-level task_id extraction/comparison into SQLite. Only matching payloads
cross into Python; the38MB of nonmatching task payloads do not. SQLite still
reads/parses authoritative task JSON, and still scans outbox core pages. This
is a concrete reduction in Python transfer/parsing, not an indexed lookup or a
promise of permanent production speed.

Main's exact-query original `D165_EXACT_TASK_DOMAIN_ACTUAL.json`, SHA256
`5369844a30434ec5e13556f1a6f728d8bda6cde45c2f9408052fc5906b8cab73`,
records0.081940s under the unchanged5s guard, ceiling6843 and0 matching rows /
0 matching payloads returned. This is not scan_count0, a cold-read benchmark or
an assurance of that speed on every run. No duplicate measurement is requested.

```sql
SELECT payload_json FROM outbox
WHERE ledger_path = ? AND json_extract(payload_json, '$.task_id') = ?
```

Parameters are exactly `/opt/quant-fabric/14_ledgers/tasks.jsonl` and
`qf-worker165-D-readonly-20261009-001`. This is the exact SQL measured by Main,
not the initially considered CASE variant. No LIMIT, task status/projection filter, new index,
secondary authority, timeout increase or reset. `fetchone()` only short-circuits
after an exact match, as the prior loop did; absence requires exhausting the
qualified task domain. A scan error still propagates before intent/entry.

## Semantics And Narrow Tests

The original pinned CLI still owns task creation and repeats its exact-ID
check inside admission_guard. Committed-but-unprojected task rows remain checked.
Result/evidence-only orphans do not allocate an ID under this original contract;
R2's documented alignment is unchanged. Different statuses or task types with
the same exact task ID still block. Current generation, package, owner, scope,
seed, Main Hub BASE, collector and once/UNKNOWN protections are unchanged.

Tests reuse14 caller groups plus6 SQL groups. They preserve500 prefix/nested
collisions before a later exact ID, unprojected conflicts, orphan-only references,
path/case distinctions, escaped IDs, nonstring IDs, Unicode/replacement-character
data, malformed authoritative JSON refusal, a14MiB non-task record and interrupted
scan without intent. No payload reaches Python's json.loads in the SQL precheck.
Fixture EXPLAIN verifies path comparison skips payload/JSON work for other ledgers.
Fixture results are not substituted for Main's actual SQLite timing. Optimizer
behavior is observed through EXPLAIN, not asserted as an indexed or universal plan.

SQLite JSON1 is required; unavailable JSON functions or malformed authoritative
JSON fail closed, with no fallback to the old expensive scan. This operates on
canonical task object records emitted from dictionaries by the original writer,
not arbitrary hand-inserted duplicate-key JSON. No custom JSON parser is added.

## Handoff

`SQL_DELTA.patch` is the sole runtime change; `QUERY.json` gives exact SQL/params.
`prepare_r3.py` verifies R2 manifest/all bytes and creates this separate closure.
`measure_query.py` is retained as the same minimal optional one-query helper,
with only its caller hash/version label changed. Main's supplied exact-query
measurement already provides the onsite evidence; do not rerun it or old LIKE.

Local reproduction: `python3 -I -B prepare_r3.py`, `test_once.py`,
`test_sql_delta.py`; `freeze.py` records20 local tests and the fixed manifest.
Faraday should review this affected SQL delta with the prior source/identity
reviews, not reopen full165/010. No executable REVIEW is authored here.

After independent review of this fixed delta and Main's supplied measurement, Main alone controls
the original destination update and freshgate. Preserve all original failed
observations, no-intent evidence, task ID and invocation.lock. No deployment
path change, automatic retry, new task or future grant is introduced. Readonly
diagnosis is not a2GB/first06/business qualification. Third-party paid calls are
zero here; no whole-system subscription/token cost claim is made.
