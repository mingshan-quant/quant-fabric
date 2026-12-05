"""Unwired experimental witness fence; never used by live services."""
import re,sqlite3,uuid
from pathlib import Path

class Busy(Exception):pass
class Invalid(Exception):pass

def scope_key(run,pair,hour,revision):
    if (not isinstance(run,str) or not re.fullmatch(r'live-[0-9a-f]{32}',run)
        or not isinstance(pair,str) or not re.fullmatch(r'[A-Z0-9]{2,20}/USDT:USDT',pair)
        or type(hour) is not int or hour<0 or hour%3600000
        or not isinstance(revision,str) or not re.fullmatch(r'[0-9a-f]{64}',revision)):
        raise Invalid('scope')
    return run,pair,hour,revision

class Fence:
    def __init__(self,path):self.path=Path(path)
    def _connect(self,create=False):
        if not create and not self.path.is_file():return None
        db=sqlite3.connect(str(self.path),timeout=1,isolation_level=None)
        db.execute('PRAGMA synchronous=FULL')
        if create:
            db.execute('CREATE TABLE IF NOT EXISTS gate (run TEXT, pair TEXT, hour INTEGER, revision TEXT, state TEXT, token TEXT, PRIMARY KEY(run,pair,hour,revision))')
        return db
    def status(self,scope):
        scope=scope_key(*scope)
        try:
            db=self._connect()
            if db is None:return 'UNKNOWN'
            try:row=db.execute('SELECT state,token FROM gate WHERE run=? AND pair=? AND hour=? AND revision=?',scope).fetchone()
            finally:db.close()
            if not row:return 'UNKNOWN'
            state,token=row
            return state if state in ('PENDING','VERIFIED','QUARANTINE') and re.fullmatch(r'[0-9a-f]{32}',token or '') else 'UNKNOWN'
        except (sqlite3.Error,OSError):return 'UNKNOWN'
    def begin(self,scope):
        scope=scope_key(*scope);db=self._connect(create=True)
        try:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT state FROM gate WHERE run=? AND pair=? AND hour=? AND revision=?',scope).fetchone()
            if row and row[0] != 'VERIFIED':raise Busy(row[0])
            token=uuid.uuid4().hex
            db.execute('INSERT OR REPLACE INTO gate VALUES (?,?,?,?,?,?)',(*scope,'PENDING',token))
            db.commit();return token
        except BaseException:
            db.rollback();raise
        finally:db.close()
    def finish(self,scope,token,*,conflict):
        scope=scope_key(*scope)
        if type(conflict) is not bool or not isinstance(token,str) or not re.fullmatch(r'[0-9a-f]{32}',token):raise Invalid('result')
        db=self._connect()
        if db is None:raise Invalid('missing')
        try:
            db.execute('BEGIN IMMEDIATE')
            change=db.execute('UPDATE gate SET state=? WHERE run=? AND pair=? AND hour=? AND revision=? AND state=? AND token=?',
                              (('QUARANTINE' if conflict else 'VERIFIED'),*scope,'PENDING',token))
            if change.rowcount!=1:raise Invalid('stale')
            db.commit()
        except BaseException:
            db.rollback();raise
        finally:db.close()
