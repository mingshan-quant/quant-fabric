"""Actual original durable queue read; no historical release or global ledger."""
import importlib
from pathlib import Path
from qf_typed_engine_r1.source import checked_function, need, read_source

SOURCE_SHA='5b35ff33551802d3317f45703db4fbb955b1c686d026e1420932d1c85325f7f6'

def capture(worker,io,state):
    module=importlib.import_module('qf_d_current_owner_domain')
    for name in ('scan','method_source'):
        checked_function(module,SOURCE_SHA,name)
    pins=module.method_source(io,'outbox_dirs')
    pins.update(module.method_source(io,'paths'))
    records=[dict(task_id=task,claim_id=row.get('claim_id'),generation=row.get('generation'),
        input_sha256=row['request'].get('input_sha256')) for task,row in state['reservations'].items()]
    paths=[('result',Path(worker.result_outbox_dir).absolute()),
           ('evidence',Path(worker.evidence_outbox_dir).absolute())]
    for kind in ('result','evidence'):
        paths += [(kind,Path(path).absolute()) for path in io.outbox_dirs(kind)]
    value=module.scan(paths,records)
    for path,sha in pins.items():read_source(path,sha)
    read_source(module.__file__,SOURCE_SHA)
    need(value['queue_path_interval_complete'] is True,'resource_actual_durable_queue_read_incomplete')
    # scan preserves each unknown raw/legacy queue; no task-only de-dup or
    # terminal status clears it. Zero occurs only from actual complete reads.
    return value
