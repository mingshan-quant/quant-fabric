def _r9_need(ok, code):
    if not ok:
        raise ValueError('fixed_r9_tick:' + code)

def _r9_bounded_child(proc, deadline):
    """Bound both pipes of this newly owned, unreaped Popen/session only.

    Never poll/reap while pipes are open: the leader PID remains allocated,
    including as a zombie, so its verified session/group cannot be a reused PID.
    An overflow probe retains at most cap bytes and reads at most one extra byte.
    """
    import selectors, signal
    _r9_need(signal.getsignal(signal.SIGCHLD)==signal.SIG_DFL,'DEFAULT_CHILD_REAPER_REQUIRED')
    pid=proc.pid
    _r9_need(type(pid) is int and pid>0 and proc.returncode is None and
             os.getpgid(pid)==pid and os.getsid(pid)==pid,'NEW_CHILD_SESSION_REQUIRED')
    owned_session=(pid,pid)
    selector=selectors.DefaultSelector();buffers={'stdout':bytearray(),'stderr':bytearray()}
    caps={'stdout':32768,'stderr':16384};reason=None;killed=False
    try:
        for name in ('stdout','stderr'):
            stream=getattr(proc,name)
            _r9_need(stream is not None,'NEW_CHILD_PIPE_REQUIRED')
            os.set_blocking(stream.fileno(),False)
            selector.register(stream,selectors.EVENT_READ,name)
        while selector.get_map():
            remaining=deadline-time.monotonic()
            if remaining<=0:
                reason='CHILD_WALL_LIMIT';break
            for entry,_ in selector.select(min(.25,remaining)):
                name=entry.data;left=caps[name]-len(buffers[name])
                try:chunk=os.read(entry.fd,min(4096,left+1))
                except BlockingIOError:continue
                if not chunk:
                    selector.unregister(entry.fileobj);entry.fileobj.close();continue
                buffers[name].extend(chunk[:left])
                if len(chunk)>left:
                    reason='CHILD_'+name.upper()+'_LIMIT';break
            if reason is not None:break
        if reason is None:
            while proc.returncode is None:
                remaining=deadline-time.monotonic()
                if remaining<=0:
                    reason='CHILD_WALL_LIMIT';break
                try:proc.wait(timeout=min(.1,remaining))
                except subprocess.TimeoutExpired:pass
        if reason is not None:
            # No caller supplied PID, no service or old process lookup. Only this
            # function's un-reaped session leader may identify the kill group.
            _r9_need(proc.pid==pid and proc.returncode is None,'OWN_CHILD_SESSION_CHANGED')
            try:current_session=(os.getpgid(pid),os.getsid(pid))
            except ProcessLookupError:
                # Some Unix kernels hide a zombie leader from getpgid/getsid.
                # We have never reaped it while its pipes remain open; this
                # Popen still owns the allocated PID and initially verified group.
                current_session=owned_session
            _r9_need(current_session==owned_session,'OWN_CHILD_SESSION_CHANGED')
            try:os.killpg(pid,signal.SIGKILL);killed=True
            except ProcessLookupError:pass  # The owned group already ended.
            try:proc.wait(timeout=2)
            except subprocess.TimeoutExpired:reason='CHILD_KILL_NOT_REAPED_UNKNOWN'
        return dict(stdout=bytes(buffers['stdout']),stderr=bytes(buffers['stderr']),
                    returncode=proc.returncode,status=reason or 'CHILD_RETURNED',
                    terminated_own_session=killed,owned_pid=pid)
    except Exception:
        reason='CHILD_CAPTURE_EXCEPTION_UNKNOWN'
        try:
            _r9_need(proc.pid==pid and proc.returncode is None,'OWN_CHILD_SESSION_CHANGED')
            try:current_session=(os.getpgid(pid),os.getsid(pid))
            except ProcessLookupError:current_session=owned_session
            _r9_need(current_session==owned_session,'OWN_CHILD_SESSION_CHANGED')
            try:os.killpg(pid,signal.SIGKILL);killed=True
            except ProcessLookupError:pass
            try:proc.wait(timeout=2)
            except subprocess.TimeoutExpired:reason='CHILD_KILL_NOT_REAPED_UNKNOWN'
        except Exception:reason='CHILD_IDENTITY_OR_KILL_UNKNOWN'
        return dict(stdout=bytes(buffers['stdout']),stderr=bytes(buffers['stderr']),
                    returncode=proc.returncode,status=reason,
                    terminated_own_session=killed,owned_pid=pid)
    finally:
        for entry in list(selector.get_map().values()):
            selector.unregister(entry.fileobj);entry.fileobj.close()
        selector.close()

def _r9_spawn_bounded(args, limits):
    """Custody from successful new Popen through every local exception/cleanup.

    The original durable intent is written before calling this function. There
    is no persistence or other fallible callback between spawn and this guard.
    """
    import signal
    _r9_need(signal.getsignal(signal.SIGCHLD)==signal.SIG_DFL,'DEFAULT_CHILD_REAPER_REQUIRED')
    proc=None;owned_pid=None;deadline=time.monotonic()+90
    captured=dict(stdout=b'',stderr=b'',returncode=None,
                  status='CHILD_CUSTODY_EXCEPTION_UNKNOWN',terminated_own_session=False,owned_pid=None)
    try:
        proc=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE,preexec_fn=limits,start_new_session=True,
                              cwd=ROOT,env={'PATH':'/usr/bin:/bin','PYTHONNOUSERSITE':'1'})
        owned_pid=proc.pid;captured['owned_pid']=owned_pid
        captured=_r9_bounded_child(proc,deadline)
    except Exception:
        captured=dict(stdout=b'',stderr=b'',returncode=None,
                      status='CHILD_CUSTODY_EXCEPTION_UNKNOWN',terminated_own_session=False,
                      owned_pid=owned_pid)
    finally:
        if proc is not None:
            if proc.returncode is None and not (captured or {}).get('terminated_own_session'):
                try:
                    _r9_need(proc.pid==owned_pid and type(owned_pid) is int and owned_pid>0 and
                             signal.getsignal(signal.SIGCHLD)==signal.SIG_DFL,'OWN_CHILD_SESSION_CHANGED')
                    try:session=(os.getpgid(owned_pid),os.getsid(owned_pid))
                    except ProcessLookupError:session=(owned_pid,owned_pid)
                    _r9_need(session==(owned_pid,owned_pid),'OWN_CHILD_SESSION_CHANGED')
                    try:os.killpg(owned_pid,signal.SIGKILL);captured['terminated_own_session']=True
                    except ProcessLookupError:pass
                    try:proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:captured['status']='CHILD_KILL_NOT_REAPED_UNKNOWN'
                    captured['returncode']=proc.returncode
                except Exception:captured['status']='CHILD_IDENTITY_OR_KILL_UNKNOWN'
            for stream in (proc.stdout,proc.stderr):
                if stream is not None and not stream.closed:stream.close()
    return captured
