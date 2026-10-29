"""Fixed R51 dispatcher. No shell, free path or root seed endpoint."""
import hashlib,json,os,re,stat,sys
from pathlib import Path

PYTHON='/usr/libexec/platform-python3.6'
READER='/usr/local/libexec/quant-fabric/r51/custody-reader-0c586c1e479cb17d20e001b61d5d985b1a1a97142b46ad41b1886ab9ac9a87b0.py'
READER_SHA='0c586c1e479cb17d20e001b61d5d985b1a1a97142b46ad41b1886ab9ac9a87b0'
CAS='/usr/local/libexec/quant-fabric/r51/main-cas-18b623991655905271aa0f6ff53cbc85a203352a557e015acd710b01f22a6e38.py'
CAS_SHA='18b623991655905271aa0f6ff53cbc85a203352a557e015acd710b01f22a6e38'

def checked_source(path,expected):
    parts=Path(path).parts
    fds=[]
    try:
        current=os.open('/',os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW);fds.append(current)
        for part in parts[1:-1]:
            current=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=current);fds.append(current)
            info=os.fstat(current)
            if not stat.S_ISDIR(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022:
                raise ValueError('unsafe_installed_ancestor')
        fd=os.open(parts[-1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=current);fds.append(fd)
        before=os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_uid!=0 or before.st_mode&0o022 or before.st_nlink!=1 or not 0<before.st_size<=1000000:
            raise ValueError('unsafe_installed_source')
        raw=b''
        while len(raw)<=1000000:
            chunk=os.read(fd,min(65536,1000001-len(raw)))
            if not chunk:break
            raw+=chunk
        after=os.fstat(fd)
        identity=lambda x:(x.st_dev,x.st_ino,x.st_size,x.st_mtime_ns,x.st_ctime_ns)
        if identity(before)!=identity(after) or len(raw)!=before.st_size or hashlib.sha256(raw).hexdigest()!=expected:
            raise ValueError('installed_source_changed')
    finally:
        for fd in reversed(fds):os.close(fd)

def main():
    try:
        if sys.argv[1:]!=['--serve'] or os.geteuid()!=0 or os.environ.get('SUDO_USER')!='qfmain':
            raise ValueError('caller_not_allowed')
        own=Path(__file__).absolute()
        for path in (own,*own.parents):
            info=path.lstat()
            if stat.S_ISLNK(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022:
                raise ValueError('unsafe_dispatcher_source')
        command=os.environ.get('SSH_ORIGINAL_COMMAND','')
        task=r'[a-z0-9][a-z0-9-]{7,63}'
        engineering=(command=='engineering ledger-read' or
                     re.fullmatch(r'engineering ledger-(?:status|claim) '+task,command) is not None)
        target,expected=(CAS,CAS_SHA) if engineering else (READER,READER_SHA)
        # Every other request reaches only the fixed reader's denial+audit path.
        # Its own parser accepts exactly read/stat plus the seven fixed IDs.
        checked_source(target,expected)
        environment={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','SUDO_USER':'qfmain',
                     'SSH_ORIGINAL_COMMAND':command}
        os.execve(PYTHON,[PYTHON,'-I',target,'--serve'],environment)
    except (ValueError,OSError) as error:
        reason=str(error) if isinstance(error,ValueError) else 'local_io_failure'
        sys.stderr.write(json.dumps({'error':reason})+'\n')
        return 2

if __name__=='__main__':
    raise SystemExit(main())
