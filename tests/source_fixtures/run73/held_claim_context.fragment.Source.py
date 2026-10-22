def _claim_context_standard_bindings():
    need(importlib is sys.modules.get('importlib') and
         Path is importlib.import_module('pathlib').Path and
         open is importlib.import_module('builtins').open and
         all(value is importlib.import_module(name) for name,value in
             (('os',os),('sys',sys),('io',io),('fcntl',fcntl),('stat',stat),
              ('threading',threading),('ast',ast))), 'claim_capability_stdlib_bindings')


def _claim_context_frame_binding():
    _claim_context_standard_bindings()
    need(types is importlib.import_module('types') and
         type(sys._getframe) is types.BuiltinFunctionType and
         sys._getframe.__name__=='_getframe' and sys._getframe.__self__ is sys and
         sys._getframe.__module__=='sys', 'claim_capability_native_frame_binding')


def _original_claim_fd_check(root, capability):
    """Verify the still-held original Linux flock; never acquire or convert it."""
    _claim_context_standard_bindings()
    need(type(capability) is tuple and len(capability)==6, 'claim_capability_shape')
    held, selected_root, pid, thread, device, inode = capability
    need(Path(root)==selected_root and selected_root.is_absolute() and
         selected_root.resolve(strict=True)==selected_root and
         all(type(v) is int for v in (pid,thread,device,inode)) and
         pid==os.getpid() and thread==threading.get_ident(), 'claim_capability_process_thread_root')
    need(type(held) in (io.BufferedRandom,io.BufferedReader,io.FileIO) and not held.closed,
         'claim_capability_original_file_object')
    fd=held.fileno()
    need(type(fd) is int and fd>=0, 'claim_capability_fd')
    path=selected_root/'14_ledgers/task_claim.lock'
    for item in (path,*path.parents):
        info=item.lstat()
        need(not stat.S_ISLNK(info.st_mode) and info.st_uid==0 and not info.st_mode&0o022,
             'claim_capability_path_protection')
    before=os.fstat(fd);physical=path.stat()
    need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and before.st_uid==0 and
         (before.st_dev,before.st_ino)==(physical.st_dev,physical.st_ino)==(device,inode),
         'claim_capability_inode')
    with open('/proc/self/fdinfo/'+str(fd),'rb') as stream:
        raw=stream.read(8193)
    need(len(raw)<=8192,'claim_capability_fdinfo_bound')
    lines=[line.split(b':',1)[1].strip().split() for line in raw.splitlines() if line.startswith(b'lock:')]
    need(len(lines)==1 and len(lines[0])==8,'claim_capability_live_flock')
    row=lines[0]
    need(row[1:4]==[b'FLOCK',b'ADVISORY',b'WRITE'] and row[4]==str(pid).encode() and
         row[6:]==[b'0',b'EOF'],'claim_capability_live_exclusive_owner')
    parts=row[5].split(b':')
    need(len(parts)==3 and (int(parts[0],16),int(parts[1],16),int(parts[2]))==
         (os.major(device),os.minor(device),inode),'claim_capability_fdinfo_inode')
    after=os.fstat(fd)
    need((after.st_dev,after.st_ino)==(device,inode) and held.fileno()==fd and not held.closed and
         (path.stat().st_dev,path.stat().st_ino)==(device,inode),'claim_capability_terminal_identity')
    return True


def original_api_claim_capability(root):
    """Only an actual Source-qualified original API frame may supply its lock."""
    _claim_context_frame_binding()
    frame=sys._getframe(1)
    selected=None
    for _ in range(8):
        if frame is None:break
        need(type(frame) is types.FrameType,'claim_capability_real_frame')
        if frame.f_globals.get('__file__')==str(dispatch.API_SOURCE_PATH) and frame.f_code.co_name in {
                'claim_task_atomically','replay_active_claim_reply','renew_worker_task_lease'}:
            need(selected is None,'claim_capability_ambiguous_API_frame');selected=frame
        frame=frame.f_back
    if selected is None:return None
    api=selector.loaded_api(dispatch.API_SOURCE_PATH)
    raw=dispatch.read_API_source(dispatch.API_SOURCE_PATH)
    checker=dispatch.api_function_factory(api,raw)
    fn=checker(api,raw,selected.f_code.co_name)
    need(selected.f_globals is vars(api) and selected.f_code is fn.__code__ and
         Path(root)==api.PROJECT_ROOT==Path('/opt/quant-fabric') and
         api.TASK_CLAIM_LOCK==Path(root)/'14_ledgers/task_claim.lock',
         'claim_capability_original_API_Code_and_root')
    name='lifecycle_lock' if selected.f_code.co_name=='renew_worker_task_lease' else 'lock'
    held=selected.f_locals.get(name)
    need(type(held) in (io.BufferedRandom,io.BufferedReader,io.FileIO) and not held.closed,
         'claim_capability_API_local_lock')
    info=os.fstat(held.fileno())
    capability=(held,Path(root),os.getpid(),threading.get_ident(),info.st_dev,info.st_ino)
    _original_claim_fd_check(root,capability)
    return capability


def validate_original_claim_capability(root, capability):
    if capability is None:return False
    return _original_claim_fd_check(root,capability)


def _original_claim_recheck_capability(root):
    """Dynamic state stays in the original g recheck closure, never module IO."""
    _claim_context_frame_binding()
    issuer=sys.modules.get('research_deterministic_grant')
    if issuer is None:return None
    frame=sys._getframe(1);selected=None
    for _ in range(8):
        if frame is None:break
        need(type(frame) is types.FrameType,'claim_capability_real_frame')
        if frame.f_globals is vars(issuer) and frame.f_code.co_name=='recheck':
            need(selected is None,'claim_capability_ambiguous_recheck_frame');selected=frame
        frame=frame.f_back
    if selected is None:return None
    raw=read_source(issuer.__file__,ISSUER_SHA)
    compiled=compile(raw,issuer.__file__,'exec',dont_inherit=True)
    declaration=next(n for n in ast.parse(raw).body if isinstance(n,ast.FunctionDef) and n.name=='claim_guard')
    loaded.function(issuer.claim_guard,nested(compiled,'claim_guard'),declaration,issuer,compiled)
    need(selected.f_code==nested(compiled,'claim_guard','recheck'), 'claim_capability_original_recheck_Code')
    capability=selected.f_locals.get('claim_capability')
    validate_original_claim_capability(root,capability)
    return capability


@contextmanager
def _original_claim_resource_lock(root):
    capability=_original_claim_recheck_capability(root)
    if capability is None:
        issuer=sys.modules['research_deterministic_grant']
        with issuer.physical(root,'14_ledgers/task_claim.lock').open('rb') as lock:
            fcntl.flock(lock.fileno(),fcntl.LOCK_SH|fcntl.LOCK_NB)
            yield
    else:
        _original_claim_fd_check(root,capability)
        try:yield
        finally:_original_claim_fd_check(root,capability)


@contextmanager
def original_resource_writer_claim_guard(root):
    """Original issuer writers use claim SH before supply/admission EX_NB."""
    issuer=sys.modules['research_deterministic_grant']
    with issuer.physical(root,'14_ledgers/task_claim.lock').open('rb') as lock:
        before=os.fstat(lock.fileno());path=Path(root)/'14_ledgers/task_claim.lock'
        need((before.st_dev,before.st_ino)==(path.stat().st_dev,path.stat().st_ino),'writer_claim_inode')
        fcntl.flock(lock.fileno(),fcntl.LOCK_SH|fcntl.LOCK_NB)
        try:yield
        finally:
            after=os.fstat(lock.fileno())
            need((before.st_dev,before.st_ino)==(after.st_dev,after.st_ino)==
                 (path.stat().st_dev,path.stat().st_ino),'writer_claim_terminal_inode')
