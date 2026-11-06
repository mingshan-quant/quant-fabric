"""Read one protected environment selection; OFF still manages LIVE positions."""
from pathlib import Path
from contextlib import contextmanager
import os
import sqlite3
from executor.account_native_client import read_fixed


def environment(root):
    path=Path(root)/'09_configs/research_executor_v1/live_switch.json'
    if not path.exists():return 'TEST'
    value=read_fixed(path,0)
    if (value.get('schema_version')!=1 or type(value.get('enabled'))is not bool
            or type(value.get('manage_existing'))is not bool
            or value['enabled']and not value['manage_existing']):
        raise ValueError('live_switch_invalid')
    return 'LIVE'if value['manage_existing']else'TEST'


def paths(root):
    root=Path(root);mode=environment(root)
    return (root/('09_configs/research_executor_v1/native_live_runtime.json'if mode=='LIVE'
                 else'09_configs/research_executor_v1/native_runtime.json'),
            root/'14_ledgers'/('research_live_consumer_v1'if mode=='LIVE'else'research_consumer_v1')/'consumer.sqlite3')


@contextmanager
def selection_lock(root):
    """Same original consumer-before-intake lock used by payload retirement."""
    path=Path(root)/'14_ledgers/research_consumer_v1/consumer.sqlite3'
    info=path.lstat()
    if(path.resolve()!=path or info.st_uid!=0 or info.st_nlink!=1 or info.st_mode&0o022):
        raise ValueError('live_original_selection_lock')
    c=sqlite3.connect(path.as_uri()+'?mode=rw',uri=True,timeout=5,isolation_level=None)
    try:
        c.execute('PRAGMA trusted_schema=OFF');c.execute('BEGIN IMMEDIATE')
        yield
    finally:c.rollback();c.close()
