def existing_task(db):
    """Complete canonical snapshot; bounded metadata pages then exact-key payload reads."""
    import time

    # The original common.database BEGIN and preceding ceiling read own this snapshot.
    need(db.in_transaction, 'task_history_snapshot_required')
    page_size, max_pages = 128, 128
    total_end = time.monotonic() + 30.0
    index = 'sqlite_autoindex_outbox_2'
    ledger = str(ROOT / '14_ledgers/tasks.jsonl')

    def query(sql, parameters=()):
        end = min(total_end, time.monotonic() + 5.0)
        need(time.monotonic() < end, 'task_history_total_deadline')
        db.set_progress_handler(lambda: int(time.monotonic() >= end), 10000)
        rows = db.execute(sql, parameters).fetchall()
        # SQLite's VM callback alone cannot bound a slow I/O wait or a short query.
        need(time.monotonic() < end, 'task_history_read_deadline')
        return rows

    try:
        columns = query("PRAGMA index_info('sqlite_autoindex_outbox_2')")
        need([row[2] for row in columns] == ['commit_seq', 'ordinal'], 'task_history_index_contract')
        last = None
        for _ in range(max_pages):
            sql = 'SELECT commit_seq, ordinal, ledger_path FROM outbox INDEXED BY ' + index
            parameters = ()
            if last is not None:
                sql += ' WHERE (commit_seq, ordinal) > (?, ?)'
                parameters = last
            sql += ' ORDER BY commit_seq, ordinal LIMIT ?'
            rows = query(sql, (*parameters, page_size))
            keys = []
            for seq, ordinal, path in rows:
                need(type(seq) is int and type(ordinal) is int and isinstance(path, str),
                     'task_history_invalid_metadata')
                key = (seq, ordinal)
                need(last is None or key > last, 'task_history_key_order')
                last = key
                if path == ledger:
                    keys.append(key)
            if keys:
                # CROSS JOIN fixes wanted keys as the outer loop; unique-key SEARCH is
                # independent of large unrelated payloads. Never filter status/projection.
                values = ','.join('(?, ?)' for _ in keys)
                sql = ('WITH wanted(commit_seq, ordinal) AS (VALUES ' + values + ') '
                    'SELECT 1 FROM wanted CROSS JOIN outbox AS o INDEXED BY ' + index + ' '
                    'WHERE o.commit_seq = wanted.commit_seq AND o.ordinal = wanted.ordinal '
                    "AND CASE WHEN o.ledger_path = ? THEN json_extract(o.payload_json, '$.task_id') END = ?")
                parameters = tuple(value for key in keys for value in key) + (ledger, TASK)
                if query(sql, parameters):
                    return True
            if len(rows) < page_size:
                return False
        # A full last page is not evidence that no more history exists.
        raise ValueError('task_history_page_budget_exhausted')
    finally:
        # invoke() closes this connection next. Do not leave an extended watchdog behind.
        db.set_progress_handler(lambda: 1, 1)
