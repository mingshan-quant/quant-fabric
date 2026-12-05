"""Research-only public fetch prototype. No account or order operations."""
import http.client,io,json,os,re,socket,ssl,threading,time
from pathlib import Path

class Resolver:
    def __init__(self,lookup=None,ttl=1):
        self.lookup=lookup or socket.getaddrinfo;self.ttl=ttl
        self.lock=threading.Lock();self.records={};self.calls={}
    def resolve(self,host,port,deadline):
        key=(host,port)
        with self.lock:
            rec=self.records.get(key)
            if rec is None or (rec['event'].is_set() and time.monotonic()-rec['at']>=self.ttl):
                rec={'event':threading.Event(),'value':None,'error':None,'at':0}
                self.records[key]=rec;self.calls[key]=self.calls.get(key,0)+1
                def work(target=rec):
                    try:target['value']=self.lookup(host,port,type=socket.SOCK_STREAM)
                    except Exception as exc:target['error']=type(exc).__name__
                    finally:target['at']=time.monotonic();target['event'].set()
                try:threading.Thread(target=work,daemon=True).start()
                except Exception as exc:
                    rec['error']=type(exc).__name__;rec['at']=time.monotonic();rec['event'].set()
        wait=max(0,min(.75,deadline-time.monotonic()))
        if not rec['event'].wait(wait):return None,'DNS_PENDING'
        if rec['error']:return None,'DNS_FAILED'
        if time.monotonic()-rec['at']>=self.ttl:return None,'DNS_EXPIRED'
        return rec['value'],None

class DeadlineReader(io.RawIOBase):
    def __init__(self,sock,deadline):self.sock=sock;self.deadline=deadline
    def readable(self):return True
    def readinto(self,buf):
        remaining=self.deadline-time.monotonic()
        if remaining<=0:raise TimeoutError('deadline')
        self.sock.settimeout(min(2,remaining));return self.sock.recv_into(buf)

class SocketAdapter:
    def __init__(self,sock,deadline):self.sock=sock;self.deadline=deadline
    def makefile(self,mode):return io.BufferedReader(DeadlineReader(self.sock,self.deadline))

def strict_chunks(raw,limit):
    wire_limit=4_100_000 if limit==2_000_000 else 131_072
    total=0;body=bytearray()
    def read(n):
        nonlocal total
        if total>=wire_limit:raise ValueError('wire_limit')
        part=raw.read1(min(n,wire_limit-total))
        if not part:raise EOFError('truncated')
        total+=len(part);return part
    def exact(n):
        out=bytearray()
        while len(out)<n:out.extend(read(n-len(out)))
        return bytes(out)
    def line():
        out=bytearray()
        while len(out)<=8192:
            out.extend(read(1))
            if out.endswith(b'\r\n'):return bytes(out[:-2])
            if out[-1:]==b'\n':raise ValueError('line')
        raise ValueError('line_limit')
    while True:
        header=line()
        if len(header)>8 or not re.fullmatch(b'[0-9A-Fa-f]+',header):raise ValueError('size')
        size=int(header,16)
        if size>limit-len(body):raise ValueError('body_limit')
        if size==0:
            while True:
                trailer=line()
                if not trailer:return bytes(body)
                name,sep,value=trailer.partition(b':')
                if not sep or not re.fullmatch(rb"[!#$%&'*+.^_`|~0-9A-Za-z-]+",name) or any((b<32 and b!=9) or b==127 for b in value):
                    raise ValueError('trailer')
        body.extend(exact(size))
        if exact(2)!=b'\r\n':raise ValueError('separator')

def write_intent(path,identity):
    data=json.dumps(identity,sort_keys=True).encode()
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        if os.write(fd,data)!=len(data):raise OSError('short_intent_write')
        os.fsync(fd)
    finally:os.close(fd)
    directory=os.open(str(Path(path).parent),os.O_RDONLY)
    try:os.fsync(directory)
    finally:os.close(directory)

def fetch(host,port,path,cafile,resolver,state_dir,identity,*,timeout=3):
    """Research-only: fixed marker, exact identity; no automatic resolution."""
    keys={'pair','boundary','revision_sha256','required','since','request_id'}
    if (type(identity) is not dict or set(identity)!=keys or type(identity['pair']) is not str
            or type(identity['boundary']) is not int or identity['boundary']<=0
            or identity['boundary']%3600000 or type(identity['required']) is not int
            or identity['required']<=0 or type(identity['since']) is not int
            or identity['since']!=identity['boundary']-(identity['required']+1)*3600000
            or type(identity['revision_sha256']) is not str
            or not re.fullmatch('[0-9a-f]{64}',identity['revision_sha256'])
            or type(identity['request_id']) is not str
            or not re.fullmatch('[0-9a-f]{32}',identity['request_id'])):
        return {'state':'INVALID_IDENTITY','sent':False}
    intent_path=str(Path(state_dir)/'closed_history_uncertain.json')
    if os.path.lexists(intent_path):return {'state':'INTENT_UNRESOLVED','sent':False}
    if (not re.fullmatch(r'[A-Za-z0-9.-]{1,253}',host) or not path.startswith('/')
            or any(ord(c)<33 or ord(c)>126 for c in path)):
        return {'state':'INVALID_INPUT','sent':False}
    deadline=time.monotonic()+timeout
    addresses,problem=resolver.resolve(host,port,deadline)
    if problem:return {'state':problem,'sent':False}
    sock=None;sent=False;status=None;retry=[]
    try:
        for family,kind,proto,_,address in addresses:
            remaining=deadline-time.monotonic()
            if remaining<=0:raise TimeoutError('connect_deadline')
            candidate=socket.socket(family,kind,proto)
            try:
                candidate.settimeout(min(2,remaining));candidate.connect(address);sock=candidate;break
            except OSError:candidate.close()
        if sock is None:raise ConnectionError('no_address')
        remaining=deadline-time.monotonic()
        if remaining<=0:raise TimeoutError('handshake_deadline')
        sock.settimeout(min(2,remaining))
        sock=ssl.create_default_context(cafile=cafile).wrap_socket(sock,server_hostname=host)
        if time.monotonic()>=deadline:raise TimeoutError('send_deadline')
        write_intent(intent_path,identity)
        remaining=deadline-time.monotonic()
        if remaining<=0:raise TimeoutError('send_deadline')
        sock.settimeout(min(2,remaining))
        request=('GET '+path+' HTTP/1.1\r\nHost: '+host+'\r\nConnection: close\r\n\r\n').encode('ascii')
        sent=True;sock.sendall(request)
        response=http.client.HTTPResponse(SocketAdapter(sock,deadline));response.begin()
        status=response.status
        retry=response.headers.get_all('Retry-After',[])
        if status in (403,418,429):
            return {'state':'GUARD_REQUIRED','sent':True,'status':status,'retry_after':retry}
        limit=2_000_000 if status==200 else 65_536
        lengths=response.headers.get_all('Content-Length',[])
        encodings=response.headers.get_all('Transfer-Encoding',[])
        if encodings:
            if lengths or len(encodings)!=1 or encodings[0].strip().lower()!='chunked' or response.version!=11 or not response.chunked:
                raise ValueError('framing')
            body=strict_chunks(response.fp,limit)
        else:
            if len(lengths)!=1 or not lengths[0].isascii() or not lengths[0].isdecimal():
                raise ValueError('framing')
            declared=int(lengths[0])
            if declared>limit:
                return {'state':'BODY_REJECTED','sent':True,'status':status,'retry_after':retry,'reason':'length_limit'}
            body=response.read(limit+1)
            if len(body)!=declared or response.length!=0:raise ValueError('truncated')
        return {'state':'COMPLETE','sent':True,'status':status,'retry_after':retry,'body':body}
    except Exception as exc:
        state='UNKNOWN' if sent else ('INTENT_UNRESOLVED' if os.path.lexists(intent_path) else 'NOT_SENT')
        return {'state':state,'sent':sent,'status':status,'retry_after':retry,'error':type(exc).__name__}
    finally:
        if sock is not None:sock.close()
