"""Bounded original-consumer pipe custody; overflow/timeout cannot become success."""
import hashlib,os,selectors,signal,subprocess,time
from pathlib import Path

def capture(argv,directory,name,*,cwd,stdout_limit,stderr_limit,timeout):
    import shared_peak_send as g
    g.check(type(stdout_limit) is int and 1<=stdout_limit<=2097152 and type(stderr_limit) is int and 1<=stderr_limit<=524288 and 0<timeout<=120,'consumer_bounds')
    g.exclusive(directory,name+'.intent.json',{'argv':argv,'status':'STARTING','automatic_retry':False,
        'stdout_limit':stdout_limit,'stderr_limit':stderr_limit,'timeout_seconds':timeout})
    started=time.monotonic();process=None;primary=None;secondary=[];rc=None;reason=None
    counts={'stdout':0,'stderr':0};hashes={k:hashlib.sha256() for k in counts};streams={};eof=set();complete=False
    try:
        for k in counts:
            fd=os.open(directory/(name+'.'+k+'.private'),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            streams[k]=os.fdopen(fd,'wb')
        process=subprocess.Popen(argv,shell=False,cwd=cwd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
            start_new_session=True,env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'})
        with selectors.DefaultSelector() as sel:
            for k,p in [('stdout',process.stdout),('stderr',process.stderr)]:
                os.set_blocking(p.fileno(),False);sel.register(p,selectors.EVENT_READ,k)
            while sel.get_map():
                if time.monotonic()-started>=timeout:reason='TIMEOUT';raise TimeoutError('consumer_timeout')
                for key,_ in sel.select(min(.05,max(0,timeout-(time.monotonic()-started)))):
                    raw=os.read(key.fileobj.fileno(),65536)
                    if not raw:sel.unregister(key.fileobj);eof.add(key.data);continue
                    k=key.data;streams[k].write(raw);hashes[k].update(raw);counts[k]+=len(raw)
                    if counts[k]>(stdout_limit if k=='stdout' else stderr_limit):
                        reason='OUTPUT_BOUND';raise ValueError('consumer_output_bound')
            rc=process.wait(timeout=max(.001,timeout-(time.monotonic()-started)))
            complete=eof=={'stdout','stderr'}
    except BaseException as exc:
        primary=exc
    finally:
        if process is not None and process.poll() is None:
            try:
                os.killpg(process.pid,signal.SIGTERM);process.wait(timeout=1)
            except BaseException as exc:
                secondary.append(type(exc).__name__)
                try:os.killpg(process.pid,signal.SIGKILL);process.wait(timeout=1)
                except BaseException as e:secondary.append(type(e).__name__)
        for f in streams.values():
            try:f.flush();os.fsync(f.fileno())
            except BaseException as exc:secondary.append(type(exc).__name__);complete=False
            finally:
                try:f.close()
                except BaseException as exc:secondary.append(type(exc).__name__);complete=False
        if process is not None:
            for pipe in (process.stdout,process.stderr):
                try:
                    if pipe is not None:pipe.close()
                except BaseException as exc:secondary.append(type(exc).__name__)
        result={'schema':'qf_original_consumer_capture_v2','status':'EXITED' if complete and rc is not None and primary is None and not secondary else 'UNKNOWN_SIDE_EFFECTS',
            'exit_code':rc,'process_id':process.pid if process is not None else None,
            'local_process_exit_observed':process is not None and process.poll() is not None,
            'tree_exit_confirmed':None,'capture_complete':complete and primary is None and not secondary,
            'reason':reason,'exception_type':type(primary).__name__ if primary else None,'secondary_failures':secondary,
            'elapsed_seconds':time.monotonic()-started,'automatic_retry':False,
            'outputs':{k:{'captured_bytes':counts[k],'captured_sha256':hashes[k].hexdigest(),
                'original_complete':complete and primary is None,'eof_observed':k in eof} for k in counts},
            'overflow_capture_policy':'Preserve through first overflowing 64KiB chunk; unread remainder UNKNOWN, never complete JSON',
            'consumer_side_effects_unknown':primary is not None or bool(secondary) or not complete or rc!=0}
        try:g.exclusive(directory,name+'.terminal.json',result)
        except BaseException as exc:
            if primary is None:primary=exc
            else:secondary.append(type(exc).__name__)
    if primary is not None:raise primary
    return result
