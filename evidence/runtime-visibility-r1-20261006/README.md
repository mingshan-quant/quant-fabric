# Runtime visibility r1 — bounded candidate, original task

This supplies a runnable sanitized state interface, not another scheduler or
report generator. The original deterministic observer/feedback consumer may
call `runtime_visibility.project(request, observations, generated_at=...)`.
The two-file runtime closure is `candidate/runtime_visibility.py` plus
`candidate/canonical_headers.py`; Python stdlib only. Git custody never executes
a received file or authorizes a business request. No production source, service,
Provider, Worker or account was accessed here.

Replay the synthetic example, after custody and code review:

```sh
python candidate/runtime_visibility.py < fixtures/synthetic-input.json
python test_visibility.py
```

The first command only validates stdin and emits JSON. It opens no path, runs no
command and loads no Git payload. `fixtures/synthetic-view.json` is its exact
deterministic output, not a production snapshot. Validation failure exits 2 with
a fixed reason, without echoing input bodies. One MiB input, bounded structure,
64 KiB output, 16 requested task IDs and six fixed source slots are enforced.

For an already qualified **dedicated** sqlite3 connection, call
`canonical_headers.read_headers(conn, database_path=..., task_ledger=...,
result_ledger=..., observed_at=..., collected_at=...)`. The original integrator
opens it with `mode=ro`, enables `PRAGMA query_only=ON`, qualifies the real
readonly OS/WAL profile, then closes it. The helper checks the actual database
filename, same-directory fixed ledger names, no attached database and no prior
transaction. It owns one read transaction, authorizer and deadline handler on
that connection. Only fixed `commits`/`outbox` metadata queries and JSON paths
run, with at most128 task headers, 256 total headers and two seconds. Timeout,
bad schema/JSON or cap failure yields UNKNOWN with empty rows and incomplete
coverage. Result fields are read only from commits containing a task with a
result reference; output retains task/result/claim/same-commit association.
Whole bodies, stdout, configs, strategy, amounts and credentials are not selected.

`query_only` cannot prove the caller's URI mode, SQL function origin, source
authorization or OS zero writes. The connection must have no application-defined
functions/extensions and use the original qualified SQLite backend. Pure
observation digests detect DTO drift; they do not authenticate a source or sign
acceptance. Source pin/mode/path/permissions remain original onsite checks.

The view distinguishes:

- Four allowlisted service probes: point-in-time health only, with observation
  time and freshness; not a task, claim, trading or money assertion.
- local-01 heartbeat: `last_seen`, declared PID and task/claim fields. Workload
  light/medium/heavy/cooldown is the existing LoadValve, never trading mode.
- Latest bounded canonical task headers and associated result headers:
  lifecycle history, reported engine state and independent execution acceptance
  remain separate. Conflicts/missing/truncation/unknown lifecycle or watermark
  cannot produce an active total of zero. Header count is scoped observed count.
- Program/supply state: their own generated/event time can be STALE even when
  collection is current. Naming Hermes as next consumer is not a claim or run.
  Research ceiling remains exposed development, not independent OOS/live.
- A covered, one-day report window ending06:00 Beijing: observed counts including
  zero apply only to that window. Missing or partial coverage yields null counts.
  No account order/trade source is bound: account_trades UNKNOWN, orders and net
  null, simulated-forward NOT_CONNECTED. Historical fees remain UNKNOWN.

Each source retains version, hash kind, SHA, projection SHA, source event,
observed, collection and optional received time. Request ID/identity is distinct
from custody identity. UNKNOWN, STALE, NOT_CONNECTED and NOT_APPLICABLE remain
visible; collection never refreshes an old source event. Display TTL1800s is
legacy observer convention, not the Worker dispatch eligibility rule.

`source-index.json` fixes the already verified69037-byte reporting reader and
local source-contract observations without copying historical bodies. Broad
`collect_snapshot`, `read_delivery_health` runtime exec loading, supply cron
probes, `observer.main` and report regeneration are not invoked. Exact source
paths are provided by the original integrator, never guessed Hub prefixes.

20 selected new tests passed; final raw output and actual tool/runtime identity
are in `tests-final.txt` and `verification.json`. Local real SQLite read-only
fixture bytes/directories stayed unchanged. Tests include stale/future times,
pin drift, status distinction, request rejection, result/claim/commit conflicts,
unknown lifecycle, duplicates, caps, deadline and authority separation.
They do not qualify live WAL, actual SQL cost, natural scheduling/return,
independent acceptance or production adoption. Those exact checks and the
unconnected actual readers are in `qualification-migration-definition.json`.

R4 delivery durability remains frozen pending original independent review.
R11 onsite GO only covers FRESH_HOME_EMPTY_SCRATCH_RECENT_MAINTENANCE_FIXTURE;
no full AIAgent/recovery or financial qualification is inferred. SOP2.18 is the
actual rule snapshot; SOP2.16 and PR4 remain separate historical identities.
No queue, Root, service, signature, budget, ledger,001 or002 was modified.
