"""Main-only bounded readonly collection from already installed RUN sources.

No main.py import, .env, credentials, publisher, task/lease/grant, DB mutation,
new lock or ledger. stdout is the only output; missing/changed inputs refuse.
"""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import time
import types

import qf_d_hub_commitment_cut_v1 as cut

ROOT = Path('/opt/quant-fabric')
RUNTIME = ROOT / '11_packages/research_supply/run-source-9a152f07f962ffd6508dbf4919ad2622a195528685b66100a166499af0843267/runtime'
READER = 'deterministic_preengine_snapshot.py'
READER_SHA = 'd58801e89a7d04a8cf70221c3002f572dc1549d91037c8beb019629e9dca94cc'
CUT_SHA = '25811bbefbaffeb9c9b23ef72139452babab44387df2ceebe20318485a74247a'
PINS = {
    READER: READER_SHA,
    'deterministic_snapshot_query.py': '50fd542ea3ae7d10256cce936407d7358962e769a85080545aa385c0ac5f171b',
    'deterministic_snapshot_sandbox.py': '0ce4e6940cabbd168c96268c71c32167cf8b9fbbd3c15ddc0339057c301b8e8e',
}


def regular(path, limit):
    cut.need(path.is_absolute() and path.resolve() == path, 'PHYSICAL_SOURCE_PATH')
    before = path.lstat()
    cut.need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
        and before.st_size <= limit, 'SOURCE_TYPE_OR_BOUND')
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        raw = stream.read(limit+1)
        after = os.fstat(stream.fileno())
    shape = lambda st: (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    cut.need(shape(before) == shape(opened) == shape(after) == shape(path.lstat())
        and len(raw) == before.st_size, 'SOURCE_CHANGED')
    return raw


STAGE = 'COLLECTOR_SOURCE'
DIAGNOSTIC_READER_SHA = 'a07cf805a463e1aa0d745618ba95a647104f9d33728bf67a9b3cd0cf6dc92964'
DIAGNOSTIC_PINS = {
    'deterministic_preengine_snapshot_diagnostic_v2.py': DIAGNOSTIC_READER_SHA,
    'deterministic_snapshot_query_diagnostic_v2.py':'24604cf9f24fb7f703eae87d42885d0a966c42ce512d88a9febfbbf06f99c4f5',
    'deterministic_snapshot_sandbox.py':PINS['deterministic_snapshot_sandbox.py'],
}
ORIGINAL_MODULE = None

def collect(generation, worker_source_sha256, retained_task_ids=()):
    global STAGE, ORIGINAL_MODULE
    tick = time.monotonic()
    started = datetime.now(timezone.utc)
    cut_path = Path(cut.__file__).absolute()
    cut.need(cut_path == Path(__file__).absolute().with_name('qf_d_hub_commitment_cut_v1.py')
        and hashlib.sha256(regular(cut_path, 524288)).hexdigest() == CUT_SHA,
        'CUT_SOURCE_CHANGED')
    STAGE='INSTALLED_ORIGINAL_SOURCE'
    sources = {name: regular(RUNTIME/name, 524288) for name in PINS}
    cut.need(all(hashlib.sha256(sources[name]).hexdigest() == pin
        for name, pin in PINS.items()), 'INSTALLED_RUN_READER_PIN')
    # Compile only mechanically pinned original bytes; importing API main would
    # initialize product state and is deliberately outside this collector.
    stage_dir=Path(__file__).absolute().parent
    STAGE='DIAGNOSTIC_SOURCE'
    diagnostic_sources={name:regular(stage_dir/name,524288) for name in DIAGNOSTIC_PINS}
    cut.need(all(hashlib.sha256(raw).hexdigest()==DIAGNOSTIC_PINS[name]
        for name,raw in diagnostic_sources.items()),'DIAGNOSTIC_SOURCE_CHANGED')
    module = types.ModuleType('_fixed_diagnostic_D_Hub_snapshot_v2')
    ORIGINAL_MODULE=module
    module.__file__ = str(stage_dir/'deterministic_preengine_snapshot_diagnostic_v2.py')
    exec(compile(diagnostic_sources[Path(module.__file__).name], module.__file__, 'exec'), vars(module))
    STAGE='CLAIM_LOCK_SOURCE'
    lock_path = ROOT / '14_ledgers/task_claim.lock'
    regular(lock_path, 1048576)
    with lock_path.open('rb') as handle:
        STAGE='CLAIM_LOCK'
        fcntl.flock(handle.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
        # Both exact task ledgers. A missing legacy file is UNKNOWN, not empty.
        STAGE='TASK_SNAPSHOT'
        states = module.task_snapshot(ROOT, include_legacy=True)
        STAGE='NODE_PROJECTION'
        node = module.node_snapshot(ROOT, 'local-01')
        observed = datetime.now(timezone.utc)
        STAGE='COMMITMENT_PROJECT'
        result = cut.project(states, node, node_id='local-01', generation=generation,
            worker_source_sha256=worker_source_sha256, reader_source_sha256=DIAGNOSTIC_READER_SHA,
            checked_at=observed.isoformat(), retained_task_ids=retained_task_ids)
        STAGE='TERMINAL_SNAPSHOT'
        cut.need(module.task_snapshot(ROOT, include_legacy=True) == states
            and module.node_snapshot(ROOT, 'local-01') == node, 'TERMINAL_SNAPSHOT_CHANGED')
        STAGE='TERMINAL_SOURCE'
        cut.need(all(regular(stage_dir/name,524288)==raw for name,raw in diagnostic_sources.items()),'DIAGNOSTIC_SOURCE_CHANGED')
        cut.need(all(regular(RUNTIME/name, 524288) == raw
            for name, raw in sources.items()), 'TERMINAL_SOURCE_CHANGED')
        cut.need(hashlib.sha256(regular(cut_path, 524288)).hexdigest() == CUT_SHA,
            'CUT_SOURCE_CHANGED')
        finished = datetime.now(timezone.utc)
        result['sampling_started_at'] = started.isoformat()
        result['sampling_finished_at'] = finished.isoformat()
        result['source_files_sha256'] = dict(PINS)
        result['diagnostic_source_files_sha256']=dict(DIAGNOSTIC_PINS)
        result['projection_source_sha256'] = CUT_SHA
        result['task_read_route']='COMPLETE_EOF_STREAMED_LATEST_STATE_FOLD_V2'
        result['task_read_bounds']=dict(history_bytes_per_ledger=module.MAX_HISTORY_SCAN_BYTES,
            retained_current_state_bytes=module.MAX_CURRENT_STATE_BYTES,
            row_bytes=module.MAX_ROW_BYTES,rows_per_ledger=module.MAX_ROWS,
            scan_seconds_per_ledger=module.MAX_LEDGER_SCAN_SECONDS,
            terminal_complete_rescan=True,legacy_then_canonical=True)
        result['original_task_claim_lock_held'] = True
        result['legacy_task_ledger_included'] = True
        result['terminal_clock_after_complete_payload_encoding'] = True
        STAGE='REPLY_ENCODING'
        payload = cut.encoded(result)
        cut.need(len(payload)+1 <= cut.MAX_REPLY, 'REPLY_BOUND_NO_TRUNCATION')
        # Encoding the complete bounded payload also costs time. No fallible
        # source I/O, hashing, projection or serialization follows this clock.
        STAGE='TERMINAL_CLOCK'
        terminal = datetime.now(timezone.utc)
        cut.need(started <= observed <= finished <= terminal
            and 0 <= time.monotonic()-tick <= 10
            and (terminal-observed).total_seconds() <= 5, 'TERMINAL_SAMPLE_AGE')
        cut.check_node(node, generation, worker_source_sha256, terminal.isoformat())
        return payload


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--worker-generation', required=True)
    parser.add_argument('--worker-source-sha256', required=True)
    parser.add_argument('--retained-task-id', action='append', default=[])
    args = parser.parse_args()
    try:
        result = collect(args.worker_generation, args.worker_source_sha256,
            args.retained_task_id)
    except (ValueError, OSError, KeyError, TypeError, ImportError, AttributeError) as error:
        code = error.args[0] if type(error) is ValueError and len(error.args) == 1 else None
        allowed = {'PHYSICAL_SOURCE_PATH', 'SOURCE_TYPE_OR_BOUND', 'SOURCE_CHANGED',
            'INSTALLED_RUN_READER_PIN', 'TERMINAL_SNAPSHOT_CHANGED',
            'TERMINAL_SOURCE_CHANGED', 'TERMINAL_SAMPLE_AGE', 'CANONICAL_STATE_BOUND',
            'SOURCE_IDENTITY', 'RETAINED_QUERY_BOUND', 'ACTUAL_GENERATION', 'CUT_SOURCE_CHANGED',
            'HEARTBEAT_AGE', 'TASK_IDENTITY', 'TASK_NODE_IDENTITY', 'TASK_STATUS',
            'TASK_PARAMS_OR_TYPE', 'CLAIM_IDENTITY', 'ROW_BOUND_NO_TRUNCATION',
            'REPLY_BOUND_NO_TRUNCATION'}
        allowed.add('DIAGNOSTIC_SOURCE_CHANGED')
        if not isinstance(code,str):code=None
        process=None;stage=STAGE
        if ORIGINAL_MODULE is not None and isinstance(error,getattr(ORIGINAL_MODULE,'RoutedFailure',())):
            stage=error.stage;code=error.predicate;process=error.process
        elif ORIGINAL_MODULE is not None and hasattr(ORIGINAL_MODULE,'classify') and code not in allowed:
            code=ORIGINAL_MODULE.classify(error)
        elif isinstance(error,BlockingIOError):code='LOCK_BUSY'
        elif isinstance(error,FileNotFoundError):code='FILE_ABSENT'
        elif isinstance(error,PermissionError):code='ACCESS_DENIED'
        elif isinstance(error,OSError):code='OS_UNPROVEN'
        if code not in allowed and (ORIGINAL_MODULE is None or code not in
            ORIGINAL_MODULE.READ_CODES | {'LOCK_BUSY','FILE_ABSENT','ACCESS_DENIED','JSON_INVALID',
                'OS_UNPROVEN','READER_UNMAPPED','QUERY_TIMEOUT','QUERY_LAUNCH_UNPROVEN',
                'QUERY_REPLY_BOUND','QUERY_REPLY_INVALID','QUERY_NONZERO','QUERY_STDERR_PRESENT'}):code='READER_UNMAPPED'
        reply=dict(schema=cut.SCHEMA,status='UNKNOWN_NO_WRITE_NO_RETRY',predicate=code,
            diagnostic_schema='bounded_Hub_commitment_first_failure_v2',stage=stage,
            first_failure_preserved=True,query_process=process,
            source_dependencies_sha256=dict(PINS),diagnostic_sources_sha256=dict(DIAGNOSTIC_PINS),
            external_pending_growth_bytes=None,external_pending_peak_bytes=None,
            full_external_pending_coverage=False,arbitrary_error_text_exported=False,
            admission_issued=False,execution_eligible=False,automatic_retry=False)
        sys.stdout.buffer.write(cut.encoded(reply)+b'\n')
        return 2
    sys.stdout.buffer.write(result+b'\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
