# Extractable read function

`existing_task_replacement.py` contains only the candidate function definition. Its only supplied globals are `ROOT` (the original `/opt/quant-fabric` Path), `TASK` (unchanged exact Worker168 task ID), and the original `need` function. Standard-library `time` is imported inside the function. No caller import, CLI main, snapshot discovery, SDK or task submission is required to extract it.

Use the existing pinned common read-only connection, its original `BEGIN`, and original ceiling read before calling this function once; close the connection in `finally`. Do not wrap pages in new connections or release the transaction. The result applies only to that snapshot. This document authorizes no operation; Main owns actual read-only measurements and all later original intake actions.

Core metadata query (first page omits WHERE entirely):

```sql
SELECT commit_seq, ordinal, ledger_path
FROM outbox INDEXED BY sqlite_autoindex_outbox_2
WHERE (commit_seq, ordinal) > (?, ?)
ORDER BY commit_seq, ordinal LIMIT 128;
```

Canonical-task payload point reads use at most 128 literal-bound key pairs per page:

```sql
WITH wanted(commit_seq, ordinal) AS (VALUES (?, ?))
SELECT 1 FROM wanted
CROSS JOIN outbox AS o INDEXED BY sqlite_autoindex_outbox_2
WHERE o.commit_seq = wanted.commit_seq AND o.ordinal = wanted.ordinal
  AND CASE WHEN o.ledger_path = ?
           THEN json_extract(o.payload_json, '$.task_id') END = ?;
```

The metadata LIMIT is pagination, not history truncation. A short/empty final page establishes coverage; reaching the finite page budget without it raises. The metadata query is an index-ordered traversal with table lookups for ledger_path, not a claimed covering ledger index. Payload reads are forced-index exact-key searches, not a claim of zero physical I/O on unrelated SQLite pages.
