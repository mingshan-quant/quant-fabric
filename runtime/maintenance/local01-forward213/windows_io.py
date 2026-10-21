"""Native IO for exactly one original local-01 pointer protocol transition."""
import ctypes as C
from ctypes import wintypes as W
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import time
from urllib.request import Request,build_opener,ProxyHandler,HTTPSHandler,HTTPRedirectHandler

_core_path = Path(__file__).absolute().with_name('fixed_forward213.py')
_core_spec = importlib.util.spec_from_file_location('fixed_forward213',_core_path)
f = importlib.util.module_from_spec(_core_spec)
_core_spec.loader.exec_module(f)

ROOT = Path('C:/Users/v1784/AppData/Local/QuantFabric/fixed-forward213-r1')
BASE = Path('C:/quant-fabric/workers/local-01')
WORK = BASE/'work'
POINTER = WORK/'active_worker_release.json'
HOST = WORK/'worker_releases/V1.1.23.193/WorkerHost.ps1'
GUARD = BASE/'worker_watchdog_local-01.ps1'
HOSTLOG = BASE/'logs/worker_host_local-01.log'
MARKER = WORK/'worker_host_stop_requested.json'
SSH = Path('C:/Windows/System32/OpenSSH/ssh-keygen.exe')
SSH_SHA = 'c9dc170cd161db87e75eb6cf282f1325005b9e35628b9a36cb19883a8be1a34f'
HOST_SHA = '58ef7f1c993365525c6d5c4e1851e6cb611c80ad4cbd90374b86ed14d78d6d32'
GUARD_SHA = '0d86bdd2e28ed4f0cb1bfad9fb242c53b0a928e923010d06b8095e7cfb427609'

# Source-time AST allowlist; runtime never prints an arbitrary exception argument.
PUBLIC_HELD_CODES = frozenset(('ACTUAL_BOUND_ORIGINAL_GUARD', 'ACTUAL_BOUND_ORIGINAL_HOST', 'ACTUAL_HOST_LOG_IDENTITY_MISSING', 'ACTUAL_LOADED_PROTECTED_PROGRAM_PATH', 'ACTUAL_UTC_REQUIRED', 'ALL_MEMBER_PINS', 'AUTHORIZED_SSHSIG_VERIFY', 'BASELINE_HOST_ANCHOR_LOST_OR_AMBIGUOUS', 'BOUNDED_READER', 'BOUNDED_RESPONSE', 'CANONICAL_KNOWN_PID_OBSERVATION', 'COMMITTED_NODE_TOKEN', 'CURRENT212_WHOLE_PREIMAGE', 'CURRENT_EXACT_FAILED212_TUPLE', 'DUPLICATE_KEY', 'EXACT212_RESTORABLE_PREIMAGE', 'EXACT_BAD212_PREIMAGE', 'EXACT_STAGED_NAMESPACE', 'EXACT_ZIP_MEMBER_SET', 'EXISTING_OPENSSH_BINARY', 'EXPIRED_BEFORE_POINTER', 'EXPIRED_OR_FUTURE', 'FINITE_MEMBERS', 'FINITE_SAFE_MEMBER', 'FIXED_ACTION_ID', 'FIXED_CONFIG_NODE_ORIGIN', 'FIXED_HOST_CHILD_BOUND', 'FIXED_HOST_CHILD_DEPTH', 'FIXED_ONE_ACTION', 'FIXED_PAYLOAD_FIELDS', 'FIXED_PROGRAM_SET', 'FIXED_SIGNED_SOURCE_BUNDLE', 'FOREIGN_MARKER_DO_NOT_REMOVE', 'FOREIGN_MARKER_OR_RIGHTS_REFUSAL', 'GET_DEADLINE', 'GET_OVERFLOW', 'GET_WHOLE_HASH', 'HOST_ACTIVITY_AFTER_QUIESCENCE', 'HOST_CLOCK_OFFSET', 'HOST_FUTURE_CLOCK', 'HOST_LOG_BOUND', 'HOST_LOG_IDENTITY_CHANGED', 'HOST_LOG_REPLACED_OR_TRUNCATED', 'INDEPENDENT_ROOT_ANCHOR', 'KNOWN_WORKER_OBSERVATION_REQUIRED', 'KNOWN_WORKER_PID', 'LIFECYCLE_PIN', 'MAIN_EXACT_FORWARD213_SCOPE', 'MANIFEST213_TUPLE', 'MANIFEST_WHOLE_PIN', 'MARKER_CHANGED_AFTER_HANDLE_CLOSE', 'NATIVE_CLOSE_FAILED', 'NATIVE_PID_BOUND', 'NATIVE_PROCESS_ACCESS_UNKNOWN', 'NATIVE_PROCESS_CREATION_UNKNOWN', 'NATIVE_SNAPSHOT_INCOMPLETE', 'NATIVE_SNAPSHOT_UNKNOWN', 'NONFINITE', 'NO_REDIRECT', 'ONLY_FINAL_APPROVED213', 'ONLY_FIXED_EXECUTE_NO_OTHER_ARGS', 'ORIGINAL_POINTER_ALGORITHM', 'OWN_MARKER_DRIFT', 'OWN_MARKER_REPLACED', 'OWN_MARKER_WRITE', 'PATH_ALIAS', 'PID_REUSED_AFTER_BOUND_OBSERVATION', 'PID_REUSE_OR_LOG_IDENTITY_CONFLICT', 'POINTER_POSTIMAGE', 'PRIVATE_EXISTING_ROUTE', 'PROGRAM_PIN', 'PROGRAM_WHOLE_PIN', 'PROTECTED_PROFILE_ACL', 'PUBLIC_OBJECT_BOUND', 'REAL_HOST_QUIESCENCE_TIMEOUT', 'REAL_PROTOCOL_QUIESCENCE_REQUIRED', 'SAFE_REGULAR_MEMBER', 'SEMANTIC_IDENTITY', 'SIGNED_BOOTSTRAP_SOURCE_PIN', 'SIGNED_MAIN_SCOPE_MISSING', 'SIGNED_MAIN_SCOPE_WHOLE_REF', 'SINGLE_NONCE', 'SOURCE_TUPLE', 'STABLE_REGULAR_FILE', 'STAGED_WHOLE_MEMBER', 'STRICT_TARGET_TYPES', 'WINDOWS_ONLY', 'ZIP_WHOLE_PIN'))


def plain(path,cap):
    path = Path(path)
    for parent in (path,*path.parents):
        info = parent.lstat()
        f.need(not parent.is_symlink() and not getattr(info,'st_file_attributes',0)&0x400,
               'PATH_ALIAS')
    before = path.stat();raw = path.read_bytes();after = path.stat()
    shape = lambda s:(s.st_dev,s.st_ino,s.st_mode,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
    f.need(shape(before) == shape(after) and before.st_nlink == (2 if path == SSH else 1) and
           len(raw) == before.st_size <= cap,'STABLE_REGULAR_FILE')
    if path == SSH:
        f.need(f.stat.S_ISREG(before.st_mode) and f.digest(raw) == SSH_SHA,
               'EXISTING_OPENSSH_BINARY')
    return raw


def public_error_code(error):
    if (type(error) is f.Held and len(error.args) == 1 and
            type(error.args[0]) is str and error.args[0] in PUBLIC_HELD_CODES):
        return error.args[0]
    return 'UNKNOWN'


class Entry(C.Structure):
    _fields_ = [('dwSize',W.DWORD),('cntUsage',W.DWORD),('pid',W.DWORD),
        ('heap',C.c_size_t),('module',W.DWORD),('threads',W.DWORD),
        ('parent',W.DWORD),('priority',W.LONG),('flags',W.DWORD),('name',W.WCHAR*260)]


class WindowsIO:
    def __init__(self):
        f.need(os.name == 'nt','WINDOWS_ONLY')
        self.k = C.WinDLL('kernel32',use_last_error=True)
        self.k.CreateFileW.argtypes = [W.LPCWSTR,W.DWORD,W.DWORD,C.c_void_p,W.DWORD,W.DWORD,W.HANDLE]
        self.k.CreateFileW.restype = W.HANDLE
        self.k.CloseHandle.argtypes = [W.HANDLE];self.k.CloseHandle.restype = W.BOOL
        self.k.WriteFile.argtypes = [W.HANDLE,C.c_void_p,W.DWORD,C.POINTER(W.DWORD),C.c_void_p]
        self.k.WriteFile.restype = W.BOOL
        self.k.FlushFileBuffers.argtypes = [W.HANDLE];self.k.FlushFileBuffers.restype = W.BOOL
        self.k.OpenProcess.argtypes = [W.DWORD,W.BOOL,W.DWORD];self.k.OpenProcess.restype = W.HANDLE
        self.k.WaitForSingleObject.argtypes = [W.HANDLE,W.DWORD];self.k.WaitForSingleObject.restype = W.DWORD
        self.k.GetProcessTimes.argtypes = [W.HANDLE]+[C.POINTER(W.FILETIME)]*4
        self.k.GetProcessTimes.restype = W.BOOL
        self.k.CreateToolhelp32Snapshot.argtypes = [W.DWORD,W.DWORD]
        self.k.CreateToolhelp32Snapshot.restype = W.HANDLE
        for name in ('Process32FirstW','Process32NextW'):
            getattr(self.k,name).argtypes = [W.HANDLE,C.POINTER(Entry)]
            getattr(self.k,name).restype = W.BOOL
        self.journal = None;self.processes = {};self.process_identities = {};self.marker = None

    def now(self):
        return datetime.now(timezone.utc)

    def protected_profile(self):
        # Closed command, no supplied argv/path, no Task/UAC or secret access.
        command = "$ErrorActionPreference='Stop';$p='C:\\Users\\v1784\\AppData\\Local\\QuantFabric\\fixed-forward213-r1';$s=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value;$a=Get-Acl -LiteralPath $p;$ok=@($s,'S-1-5-18','S-1-5-32-544');if($ok -notcontains $a.GetOwner([Security.Principal.SecurityIdentifier]).Value){exit 2};foreach($e in $a.Access){$i=$e.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value;if($e.AccessControlType -eq 'Allow' -and ($e.FileSystemRights -band 852310) -and $ok -notcontains $i){exit 3}};[Console]::Write('PROTECTED')"
        p = subprocess.run(['C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe',
            '-NoProfile','-NonInteractive','-Command',command],capture_output=True,timeout=10,
            creationflags=0x08000000)
        f.need(p.returncode == 0 and p.stdout == b'PROTECTED' and not p.stderr,'PROTECTED_PROFILE_ACL')

    def read_payload(self):
        self.protected_profile()
        return plain(ROOT/'approved213.json',8192)

    def read_main_scope(self):
        return plain(ROOT/'Root-approved-forward213.Main.json',8192)

    def verify_signature(self,raw):
        f.need(f.digest(plain(SSH,2*1024**2)) == SSH_SHA,'EXISTING_OPENSSH_BINARY')
        allowed = (f.PRINCIPAL+' namespaces="'+f.NAMESPACE+'" '+f.ROOT_PUBLIC_KEY+'\n').encode()
        f.need(plain(ROOT/'allowed_signers',1024) == allowed,'INDEPENDENT_ROOT_ANCHOR')
        plain(ROOT/'approved213.json.sig',4096)
        p = subprocess.run([str(SSH),'-Y','verify','-f',str(ROOT/'allowed_signers'),
            '-I',f.PRINCIPAL,'-n',f.NAMESPACE,'-s',str(ROOT/'approved213.json.sig')],
            input=raw,capture_output=True,timeout=10,creationflags=0x08000000)
        f.need(p.returncode == 0 and len(p.stdout)+len(p.stderr) <= 4096,'AUTHORIZED_SSHSIG_VERIFY')

    def protected_programs(self,pins):
        self.protected_profile()
        f.need(Path(__file__).absolute() == ROOT/'windows_io.py' and
               Path(f.__file__).absolute() == ROOT/'fixed_forward213.py',
               'ACTUAL_LOADED_PROTECTED_PROGRAM_PATH')
        for name,pin in pins.items():
            body = plain(ROOT/name,65536)
            f.need(len(body) == pin['bytes'] and f.digest(body) == pin['sha256'],'PROGRAM_PIN')

    def source_protocol_pins(self):
        f.need(f.digest(plain(HOST,65536)) == HOST_SHA,'ACTUAL_BOUND_ORIGINAL_HOST')
        f.need(f.digest(plain(GUARD,65536)) == GUARD_SHA,'ACTUAL_BOUND_ORIGINAL_GUARD')

    def pointer_preimage(self,pin):
        raw = plain(POINTER,65536)
        f.need(len(raw) == pin['bytes'] and f.digest(raw) == pin['sha256'],'CURRENT212_WHOLE_PREIMAGE')
        value = f.decode(raw,65536)
        f.need(value.get('worker_version') in ('1.1.23.212','V1.1.23.212') and
            value.get('package_hash') == '9d8bbff7645ad10d7af551913e6c833c535a5acfce7ac3e7f32c80fd6eb1d584' and
            value.get('source_hash') == '5992b2caf40c5298e1ad2f020529d4bc1ebbd70771c45f28bc39b47e94c8dd04' and
            value.get('manifest_identity_hash') == '4e0518ccf2cb82cf9fd018c255c64fa81b780e0117932b91922e407c0dd02747',
            'CURRENT_EXACT_FAILED212_TUPLE')
        return raw

    def begin_once(self,p,raw):
        self.journal = ROOT/('once-'+p['nonce'])
        self.journal.mkdir(exist_ok=False)
        self._new(self.journal/'BEGIN.json',f.encoded({'payload_sha256':f.digest(raw),
            'action_id':p['action_id'],'actual_UTC':self.now().isoformat()}))

    def _new(self,path,raw):
        with path.open('xb') as stream:
            stream.write(raw);stream.flush();os.fsync(stream.fileno())

    def download(self,target):
        cfg = f.decode(plain(BASE/'worker_config.local-01.json',524288),524288)
        f.need(cfg.get('node_id') == 'local-01' and
               cfg.get('hub_api_url','').rstrip('/') == 'https://47.239.19.85:18080','FIXED_CONFIG_NODE_ORIGIN')
        token = cfg.get('worker_api_token');f.need(type(token) is str and bool(token),'COMMITTED_NODE_TOKEN')
        ca = Path(cfg.get('hub_ca_file') or str(HOST.parent/'cloud_hub_worker_ca.pem'))
        plain(ca,65536);context = ssl.create_default_context(cafile=str(ca))
        class DenyRedirect(HTTPRedirectHandler):
            def redirect_request(self,*args,**kwargs):
                raise f.Held('NO_REDIRECT')
        opener = build_opener(ProxyHandler({}),HTTPSHandler(context=context),DenyRedirect())
        def get(name,cap):
            url = 'https://47.239.19.85:18080/api/package/'+name
            request = Request(url,headers={'Authorization':'Bearer '+token,'Accept-Encoding':'identity'})
            began = time.monotonic()
            with opener.open(request,timeout=10) as response:
                h = response.headers
                f.need(response.status == 200 and response.geturl() == url and
                       h.get('X-QF-Package-Access') == 'node-bound-v1','PRIVATE_EXISTING_ROUTE')
                n = h.get('Content-Length','')
                f.need(n.isdigit() and 0 < int(n) <= cap and not h.get('Transfer-Encoding') and
                       h.get('Content-Encoding','identity') == 'identity','BOUNDED_RESPONSE')
                read = getattr(response,'read1',None);f.need(callable(read),'BOUNDED_READER')
                parts = [];size = 0
                while True:
                    f.need(time.monotonic()-began < 90,'GET_DEADLINE')
                    part = read(min(65536,int(n)+1-size))
                    if not part:break
                    parts.append(part);size += len(part);f.need(size <= int(n),'GET_OVERFLOW')
                body = b''.join(parts)
                f.need(size == int(n) and f.digest(body) == h.get('X-Content-SHA256'),'GET_WHOLE_HASH')
                return body
        # Original authenticated route exposes only this canonical JSON name;
        # the signed final213 bytes/hash and whole tuple are still mandatory.
        return get('local-worker-client_windows_v1_manifest.json',1024**2),get(target['zip_name'],4*1024**2)

    def stage_create_only(self,target,manifest_raw,members):
        self.release = WORK/'worker_releases/V1.1.23.213'
        self.release.mkdir(exist_ok=False)
        for name,body in sorted(members.items()):
            path = self.release/name;path.parent.mkdir(parents=True,exist_ok=True)
            self._new(path,body)
        self._new(self.release/'worker_release_manifest.json',manifest_raw)
        self.verify_staged(target,members,manifest_raw)
        return self.release

    def verify_staged(self,target,members,manifest_raw):
        actual = {str(p.relative_to(self.release)).replace('\\','/')
                  for p in self.release.rglob('*') if p.is_file()}
        f.need(actual == set(members)|{'worker_release_manifest.json'},'EXACT_STAGED_NAMESPACE')
        for name,raw in {**members,'worker_release_manifest.json':manifest_raw}.items():
            f.need(plain(self.release/name,1048576) == raw,'STAGED_WHOLE_MEMBER')

    def _close(self,handle):
        f.need(bool(self.k.CloseHandle(handle)),'NATIVE_CLOSE_FAILED')

    def own_marker(self,nonce):
        raw = f.encoded({'schema':'local01_fixed_forward213_owned_stop_v1','nonce':nonce})
        self.baseline_log = self._log()
        handle = self.k.CreateFileW(str(MARKER),0xC0000000,1,None,1,0x00200000,None)
        f.need(handle not in (None,C.c_void_p(-1).value),'FOREIGN_MARKER_OR_RIGHTS_REFUSAL')
        try:
            count = W.DWORD();buf = C.create_string_buffer(raw)
            f.need(self.k.WriteFile(handle,buf,len(raw),C.byref(count),None) and
                   count.value == len(raw) and self.k.FlushFileBuffers(handle),'OWN_MARKER_WRITE')
        except BaseException as error:
            try:self._close(handle)
            except BaseException as close_error:error.add_note('marker close UNKNOWN:'+type(close_error).__name__)
            raise
        self.marker = {'handle':handle,'raw':raw}
        self.marker_at = self.now()  # Never label a prior stop as post-marker.
        return self.marker

    def _log(self):
        before = HOSTLOG.stat()
        f.need(0 < before.st_size <= 4*1024**2 and before.st_nlink == 1,'HOST_LOG_BOUND')
        with HOSTLOG.open('rb') as stream:
            start = max(0,before.st_size-65536);stream.seek(start);raw = stream.read(before.st_size-start)
        after = HOSTLOG.stat()
        f.need((before.st_dev,before.st_ino)==(after.st_dev,after.st_ino) and
               after.st_size >= before.st_size,'HOST_LOG_REPLACED_OR_TRUNCATED')
        text = raw.decode('utf-8-sig')
        if start:text = text.partition('\n')[2]
        events = []
        for line in text.splitlines():
            match = re.fullmatch(r'(\S+) (host_started pid=([0-9]+) config=.+|host_stopped|worker_start .+|worker_exit .+)',line)
            if match:
                dt = datetime.fromisoformat(match[1]);f.need(dt.tzinfo is not None,'HOST_CLOCK_OFFSET')
                events.append((dt.astimezone(timezone.utc),match[2].split(' ')[0],
                               int(match[3]) if match[3] else None))
        return {'size':before.st_size,'identity':(before.st_dev,before.st_ino),'events':events}

    def _track(self,pid,observed_by=None):
        if pid in self.processes:
            if observed_by is None:return
            prior = self.processes[pid]
            if prior is not None and self.k.WaitForSingleObject(prior,0) == 258:
                raw = self.process_identities[pid]['birth_100ns']
                born = datetime.fromtimestamp(raw/10000000-11644473600,timezone.utc)
                f.need(born <= observed_by,'PID_REUSE_OR_LOG_IDENTITY_CONFLICT')
                return
            # A new same-number Host log event requires a fresh native query;
            # a cached missing/exited handle is never its generation proof.
            if prior is not None:self._close(prior)
            del self.processes[pid]
        handle = self.k.OpenProcess(0x100000|0x1000,False,pid)
        if not handle:
            f.need(C.get_last_error() == 87,'NATIVE_PROCESS_ACCESS_UNKNOWN')
            self.processes[pid] = None
            self.process_identities[pid] = {'pid':pid,'status':'NATIVE_MISSING_ERROR87',
                'birth_100ns':None,'actual_observed_UTC':self.now().isoformat()}
            return
        try:
            birth,exit_at,kernel,user = (W.FILETIME() for _ in range(4))
            f.need(self.k.GetProcessTimes(handle,C.byref(birth),C.byref(exit_at),
                       C.byref(kernel),C.byref(user)),'NATIVE_PROCESS_CREATION_UNKNOWN')
            ticks = (int(birth.dwHighDateTime)<<32)|int(birth.dwLowDateTime)
            born = datetime.fromtimestamp(ticks/10000000-11644473600,timezone.utc)
            f.need(ticks > 0 and (observed_by is None or born <= observed_by),
                   'PID_REUSED_AFTER_BOUND_OBSERVATION')
        except BaseException as error:
            try:self._close(handle)
            except BaseException as close_error:error.add_note('process close UNKNOWN:'+type(close_error).__name__)
            raise
        self.processes[pid] = handle
        self.process_identities[pid] = {'pid':pid,'status':'NATIVE_HANDLE_CREATION_BOUND',
            'birth_100ns':ticks,'actual_observed_UTC':self.now().isoformat()}

    def _descendants(self,roots):
        snap = self.k.CreateToolhelp32Snapshot(2,0)
        f.need(snap not in (None,C.c_void_p(-1).value),'NATIVE_SNAPSHOT_UNKNOWN')
        try:
            row = Entry();row.dwSize = C.sizeof(row);rows = []
            ok = self.k.Process32FirstW(snap,C.byref(row))
            while ok:
                rows.append((int(row.pid),int(row.parent)));f.need(len(rows)<=4096,'NATIVE_PID_BOUND')
                ok = self.k.Process32NextW(snap,C.byref(row))
            f.need(C.get_last_error() == 18,'NATIVE_SNAPSHOT_INCOMPLETE')
        finally:
            import sys
            primary = sys.exc_info()[1]
            try:self._close(snap)
            except BaseException as close_error:
                if primary is None:raise
                primary.add_note('snapshot close UNKNOWN:'+type(close_error).__name__)
        selected = set(roots)
        for _ in range(8):
            newer = selected|{pid for pid,parent in rows if parent in selected}
            f.need(len(newer)<=32,'FIXED_HOST_CHILD_BOUND')
            if newer == selected:break
            selected = newer
        else:raise f.Held('FIXED_HOST_CHILD_DEPTH')
        for pid in selected:self._track(pid)

    def _exited(self):
        return all(handle is None or self.k.WaitForSingleObject(handle,0) == 0
                   for handle in self.processes.values())

    def quiesce(self,marker,known_worker_pid,known_worker_observed_utc=None):
        f.need(plain(MARKER,1024) == marker['raw'],'OWN_MARKER_REPLACED')
        initial = [e for e in self.baseline_log['events'] if e[1]=='host_started']
        f.need(initial,'ACTUAL_HOST_LOG_IDENTITY_MISSING')
        f.need(known_worker_observed_utc is not None,'KNOWN_WORKER_OBSERVATION_REQUIRED')
        self._track(known_worker_pid,known_worker_observed_utc);roots = {initial[-1][2]}
        self._track(initial[-1][2],initial[-1][0])
        seen_host_events = {initial[-1]}
        began = time.monotonic();stable_at = None;previous = None
        while time.monotonic()-began < 120:
            observed = self._log()
            f.need(observed['identity'] == self.baseline_log['identity'] and
                   observed['size'] >= self.baseline_log['size'],'HOST_LOG_IDENTITY_CHANGED')
            new = [e for e in observed['events'] if e[0] >= self.marker_at]
            f.need(all(e[0] <= self.now() for e in new),'HOST_FUTURE_CLOCK')
            # The file read and marker publication are separate operations.
            # Track every Host generation from the immutable baseline anchor,
            # including starts in that gap, in append order rather than clock
            # comparisons. Missing/ambiguous anchor is not quiescence proof.
            anchors = [i for i,e in enumerate(observed['events']) if e == initial[-1]]
            f.need(len(anchors) == 1,'BASELINE_HOST_ANCHOR_LOST_OR_AMBIGUOUS')
            for event in observed['events'][anchors[0]:]:
                if event[1]=='host_started' and event not in seen_host_events:
                    roots.add(event[2]);self._track(event[2],event[0])
                    seen_host_events.add(event)
            self._descendants(roots)
            stopped = [e for e in new if e[1]=='host_stopped']
            starts = [e for e in new if e[1]=='worker_start']
            ended = bool(stopped) and (not starts or starts[-1][0] < stopped[-1][0])
            kind = 'HOST_EXIT_OBSERVED_AFTER_MARKER'
            if not ended:
                # A marker prevents Guard from relaunching an already-stopped
                # Host. Prove a fresh native stopped cut, without fabricating a
                # later host_stopped log row or forcing a new process to start.
                events = observed['events']
                last_start = [e for e in events if e[1]=='host_started']
                prior = events[-1] if events else None
                ended = bool(last_start and prior and prior[1]=='host_stopped' and
                    last_start[-1][0] < prior[0] <= self.marker_at and
                    0 <= (self.marker_at-prior[0]).total_seconds() <= 90 and not starts)
                kind = 'FRESH_NATIVE_ALREADY_STOPPED_CUT'
            state = (observed['size'],tuple(sorted(roots)))
            if ended and self._exited():
                if state != previous:stable_at = time.monotonic()
                if stable_at is not None and time.monotonic()-stable_at >= 2:
                    return {'fresh_host_stopped':True,'known_processes_exited':True,
                        'no_later_worker_start':True,'log_identity':observed['identity'],
                        'log_size':observed['size'],'marker_visible':True,
                        'host_exit_observation_kind':kind,
                        'native_process_creation_or_missing':dict(self.process_identities),
                        'tracked_pids':sorted(self.processes),'actual_UTC':self.now().isoformat()}
            else:stable_at = None
            previous = state;time.sleep(.2)
        raise f.Held('REAL_HOST_QUIESCENCE_TIMEOUT')

    def byte_lock(self):
        import msvcrt
        path = WORK/'local-01.worker.instance.lock'
        plain(path,4096);handle = path.open('r+b');handle.seek(0)
        try:msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        except BaseException:handle.close();raise
        return handle

    def recheck_quiescence(self,proof):
        observed = self._log()
        f.need(observed['identity'] == proof['log_identity'] and
               observed['size'] == proof['log_size'] and self._exited(),
               'HOST_ACTIVITY_AFTER_QUIESCENCE')
        f.need(plain(MARKER,1024) == self.marker['raw'],'OWN_MARKER_DRIFT')

    def activate_original(self,pending,preimage):
        path = ROOT/'lifecycle.original.py'
        f.need(f.digest(plain(path,65536)) == f.LIFECYCLE_SHA,'LIFECYCLE_PIN')
        spec = importlib.util.spec_from_file_location('fixed_original_pointer_lifecycle',path)
        module = importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        self.pointer_preimage(preimage)
        self._new(self.journal/'pointer.before.bin',plain(POINTER,65536))
        return module.activate_pointer(WORK,pending,{},self.now().isoformat())

    def verify_commit(self,result,p,quiescence):
        raw = plain(POINTER,65536)
        f.need(json.loads(raw) == result and result['package_hash'] == p['target']['zip_sha256']
               and result['activation_nonce'] == p['nonce'],'POINTER_POSTIMAGE')
        ref = result['previous_release_ref']
        # Original selector already validates archive; independently preserve the
        # exact failed212 bytes before declaring the local file transaction done.
        f.need(f.digest(plain(self.journal/'pointer.before.bin',65536)) ==
               p['current_pointer']['sha256'],'EXACT212_RESTORABLE_PREIMAGE')
        self._new(self.journal/'COMMIT.json',f.encoded({'schema':'fixed_forward213_pointer_commit_v1',
            'actual_UTC':self.now().isoformat(),'pointer_bytes':len(raw),'pointer_sha256':f.digest(raw),
            'previous_release_ref':ref,'quiescence':quiescence,'HB_verified':False,
            'task_lease_outbox_modified':False}))

    def remove_own_marker(self,marker):
        f.need(plain(MARKER,1024) == marker['raw'],'FOREIGN_MARKER_DO_NOT_REMOVE')
        self._close(marker['handle']);marker['handle'] = None
        f.need(plain(MARKER,1024) == marker['raw'],'MARKER_CHANGED_AFTER_HANDLE_CLOSE')
        MARKER.unlink()

    def close_marker_retaining_file(self,marker):
        if marker['handle'] is not None:
            self._close(marker['handle']);marker['handle'] = None

    def release_byte_lock(self,handle):
        import msvcrt
        try:handle.seek(0);msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
        finally:handle.close()

    def hold(self,p,code):
        if self.journal is not None and not (self.journal/'HELD.json').exists():
            self._new(self.journal/'HELD.json',f.encoded({'actual_UTC':self.now().isoformat(),
                'error_class':code,'automatic_retry':False,'marker_retained':self.marker is not None}))

    def close_process_handles(self):
        failed = []
        for pid,handle in list(self.processes.items()):
            if handle is not None:
                try:self._close(handle);self.processes[pid] = None
                except BaseException as error:failed.append(error)
        if failed:raise failed[0]


if __name__ == '__main__':
    import sys
    f.need(sys.argv[1:] == ['--execute'],'ONLY_FIXED_EXECUTE_NO_OTHER_ARGS')
    actual = WindowsIO()
    try:
        result = f.run(actual)
        print(json.dumps(result,separators=(',',':')))
    except BaseException as error:
        print(json.dumps({'status':'HELD','error_class':type(error).__name__,
                         'error_code':public_error_code(error),
                         'raw_error_exported':False,'automatic_retry':False}))
        raise SystemExit(2)
