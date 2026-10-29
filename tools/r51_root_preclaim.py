"""Root-only preclaim evidence candidate; no seed, claim, service or DB writes.

--check TASK prints freshly collected raw evidence without writing. --publish
TASK repeats collection while holding the SAME ledger mutex; only three fixed
observations and PRECLAIM_REVIEW may be replaced. Not a qfmain endpoint.
"""
import datetime,hashlib,importlib.util,json,os,re,secrets,select,stat,subprocess,sys,time
from pathlib import Path
CAS_SHA='18b623991655905271aa0f6ff53cbc85a203352a557e015acd710b01f22a6e38'
CAS_PATH=Path('/usr/local/libexec/quant-fabric/r51/main-cas-'+CAS_SHA+'.py')
EVENT=Path('/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1')
STAGE=EVENT/'R44_AF5_EXEC62_CONTROLLER17_NEXT_STAGES'
# Actual sources obtained through Workbench and fully hash-verified, not run.
PINS={
 'current_business_parent':('/opt/quant-fabric/10_scripts/r44_af6_exec62_fixed_controller_parent_once.py',1721,'079d747e58a82aec9b0b3ccbae5053d6048c03d41baa9e64de048ff08f061048'),
 'default_off_candidate':(str(STAGE/'driver.default.py'),2990,'938893b7e3a33e0c9c03ecf0f1f1ac4debf15d7289ad519d1e4cd9821b234d75'),
 'default_off_review':(str(STAGE/'MAIN_REVIEW.json'),1621,'88f6fdcd37863642e18d5b25a5241aeee734abfdd7978a9318878ea8f6f752a6'),
 'historical_control_audit':(str(EVENT/'R46_HANDOFF_SOURCE_CUSTODY/A0_20261028T121104Z/objects/aaf8df1083b905a1d035ecbb3b606c998aebceb635f5a73eaae940377c2608ec'),8871,'aaf8df1083b905a1d035ecbb3b606c998aebceb635f5a73eaae940377c2608ec'),
 'historical_760':(str(EVENT/'R46_HANDOFF_SOURCE_CUSTODY/A0_20261028T121104Z/objects/0c8df7d0bd5ebec39ad75cd79280ec11bcb02784385c353b5e2331f5be39f76a'),2067,'0c8df7d0bd5ebec39ad75cd79280ec11bcb02784385c353b5e2331f5be39f76a'),
 'historical_761':(str(EVENT/'R46_HANDOFF_SOURCE_CUSTODY/R44_LAST_CALL761.json'),506,'322f9acae685a8bd932b22f6f3787b3b695c26ba3b7c2380685888216496acde')}
PINS.update({
 'historical_original_main_driver':(str(EVENT/'R46_HANDOFF_SOURCE_CUSTODY/A0_20261028T121104Z/objects/08bcbcec948745e0af4c4becde7667e34c885bf9b2cc1b21485c89cc7f3ba355'),8179,'08bcbcec948745e0af4c4becde7667e34c885bf9b2cc1b21485c89cc7f3ba355'),
 'historical_control_supplement':(str(EVENT/'R46_HANDOFF_SOURCE_CUSTODY/SOURCE_AUDIT_SUPPLEMENT.json'),11177,'cb034b4eb12c1b452b84ef65be04caa5e163d743dbdb4ccc5387878df879dbd5')})

UNITS={
 'cloud-hub-worker-transport-mux.service':(982,794),
 'hermes-gateway-cloud-hub.service':(1424314,81703004),
 'cloud-hub-api.service':(1794531,109544807),
 'cloud-hub-api-tls.service':(3110709,169536168),
 'quant-fabric-self-operating-daemon.service':(2073130,128016315),
 'qf-native-supervisor.service':(3210301,173030584),
 'qf-native-dry-fa4f2ad1abc175d95d5e1c42e05223d7.service':(3209920,173023173)}


def load_cas():
    # Bootstrapping the already-reviewed module uses independent safe opens.
    fd=os.open('/',os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        for part in CAS_PATH.parts[1:-1]:
            child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd);os.close(fd);fd=child
            s=os.fstat(fd)
            if not(s.st_uid==0 and stat.S_ISDIR(s.st_mode) and not s.st_mode&0o022):raise ValueError('unsafe_CAS_parent')
        leaf=os.open(CAS_PATH.name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
        try:
            s=os.fstat(leaf)
            if not(s.st_uid==0 and stat.S_ISREG(s.st_mode) and s.st_nlink==1 and not s.st_mode&0o022 and s.st_size<=65536):raise ValueError('unsafe_CAS_source')
            raw=os.read(leaf,65537)
            if not(len(raw)==s.st_size and hashlib.sha256(raw).hexdigest()==CAS_SHA):raise ValueError('CAS_source_hash')
        finally:os.close(leaf)
    finally:os.close(fd)
    # Compile ONLY the exact independently verified CAS bytes, not historical code.
    import types
    c=types.ModuleType('r51_verified_cas');c.__file__=str(CAS_PATH);exec(compile(raw,str(CAS_PATH),'exec'),c.__dict__);return c


def pinned_read(c,path,limit=32768):
    path=Path(path);fd=c.open_directory(path.parent)
    try:return c.read_leaf(fd,path.name,limit,private=False)
    finally:os.close(fd)


def command(c,args):
    c.need(args[0]=='systemctl','fixed_systemctl_only')
    args=['/usr/bin/systemctl']+args[1:]
    p=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env={'PATH':'/usr/bin:/bin','LC_ALL':'C','LANG':'C','TZ':'UTC'})
    try:out,err=p.communicate(timeout=5)
    except subprocess.TimeoutExpired:p.kill();p.communicate();raise c.Denied('systemctl_timeout_UNKNOWN')
    c.need(p.returncode==0 and len(out)<=32768 and len(err)<=4096,'systemctl_failed_UNKNOWN');return out.decode()


# Fixed objects actually returned by Manager.GetUnit in the 07:04:02 native
# source. Only three readonly Service properties are queried; no bus methods.
SERVICE_ARRAY_OBJECTS={
 'quant-fabric-autonomy-sleep-wake.service':'/org/freedesktop/systemd1/unit/quant_2dfabric_2dautonomy_2dsleep_2dwake_2eservice',
 'quant-fabric-worker-immunity-monitor.service':'/org/freedesktop/systemd1/unit/quant_2dfabric_2dworker_2dimmunity_2dmonitor_2eservice'}
SERVICE_EMPTY_ARRAYS={'EnvironmentFiles':'a(sb) 0\n','ExecStartPre':'a(sasbttttuii) 0\n','ExecStartPost':'a(sasbttttuii) 0\n'}


def busctl_array(c,unit,key):
    c.need(unit in SERVICE_ARRAY_OBJECTS and key in SERVICE_EMPTY_ARRAYS,'fixed_bus_property_only_UNKNOWN')
    argv=['/usr/bin/busctl','--system','--no-pager','get-property','org.freedesktop.systemd1',
        SERVICE_ARRAY_OBJECTS[unit],'org.freedesktop.systemd1.Service',key]
    p=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
        env={'PATH':'/usr/bin:/bin','LC_ALL':'C','LANG':'C','TZ':'UTC'})
    deadline=time.monotonic()+5;out=bytearray();err=bytearray()
    streams={p.stdout.fileno():out,p.stderr.fileno():err}
    try:
        while streams:
            remaining=deadline-time.monotonic();c.need(remaining>0,'busctl_timeout_UNKNOWN')
            ready,_,_=select.select(list(streams),[],[],remaining);c.need(ready,'busctl_timeout_UNKNOWN')
            for fd in ready:
                raw=os.read(fd,min(4096,4097-len(out)-len(err)))
                if raw:streams[fd].extend(raw)
                else:del streams[fd]
                c.need(len(out)+len(err)<=4096,'busctl_output_bound_UNKNOWN')
        remaining=deadline-time.monotonic();c.need(remaining>0,'busctl_timeout_UNKNOWN')
        try:p.wait(timeout=remaining)
        except subprocess.TimeoutExpired:raise c.Denied('busctl_timeout_UNKNOWN')
        c.need(p.returncode==0 and not err,'busctl_failed_UNKNOWN')
        return {'argv':argv,'returncode':p.returncode,'stdout':bytes(out).decode('ascii'),
            'stderr':'','stdout_sha256':c.sha(bytes(out))}
    finally:
        if p.poll() is None:p.kill()
        try:p.wait(timeout=1)
        except subprocess.TimeoutExpired:raise c.Denied('busctl_cleanup_UNKNOWN')
        finally:p.stdout.close();p.stderr.close()


def process_snapshot(c):
    ids=[x for x in os.listdir('/proc')if x.isdigit()];c.need(len(ids)<=4096,'proc_bound_UNKNOWN')
    rows={};kernels=0
    for n in ids:
        try:
            p='/proc/'+n;uid=os.stat(p).st_uid;s=open(p+'/stat').read(4096);t=s[s.rfind(')')+1:].split()
            if int(t[6])&0x200000:kernels+=1;continue
            # All root userspace, plus the actual nonroot native child/observer.
            if uid!=0 and int(n)!=3209920:continue
            rows[int(n)]={'pid':int(n),'uid':uid,'ppid':int(t[1]),'birth':int(t[19]),'comm':s[s.find('(')+1:s.rfind(')')],
                'exe':os.readlink(p+'/exe'),'cgroup':open(p+'/cgroup').read(4096).strip()}
            a=open(p+'/cmdline','rb').read(65537);c.need(len(a)<=65536,'argv_bound_UNKNOWN');rows[int(n)]['argv_sha256']=c.sha(a)
        except (OSError,ValueError,IndexError):raise c.Denied('proc_userspace_read_UNKNOWN')
    return {'observed_at':c.stamp(time.time()),'kernel_threads':kernels,'rows':rows}


# Fixed reviewed roles from complete Root Workbench evidence. This is a short
# preclaim identity check, not a demand to stop normal system/business work.
ROOT_IDENTITY_SOURCE_SHA='56ce5aa5ebaa3db29daa0c9dd53f7cb1302d6fd7ab8df9b36d42d8e268ed82de'
ROOT_IDENTITY_SOURCE_AT='2026-10-29T03:06:42.326549Z'
ROOT_IDENTITY_CGROUPS=[
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/\n10:memory:/\n9:freezer:/\n8:ioasids:/\n7:pids:/\n6:net_cls,net_prio:/\n5:devices:/\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/\n1:name=systemd:/init.scope',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/systemd-journald.service\n10:memory:/system.slice/systemd-journald.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/systemd-journald.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/systemd-journald.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice/systemd-journald.service\n1:name=systemd:/system.slice/systemd-journald.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/systemd-udevd.service\n10:memory:/system.slice/systemd-udevd.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/systemd-udevd.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/systemd-udevd.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice/systemd-udevd.service\n1:name=systemd:/system.slice/systemd-udevd.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/systemd-logind.service\n10:memory:/system.slice/systemd-logind.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/systemd-logind.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/systemd-logind.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice/systemd-logind.service\n1:name=systemd:/system.slice/systemd-logind.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/NetworkManager.service\n10:memory:/system.slice/NetworkManager.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/NetworkManager.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/NetworkManager.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice/NetworkManager.service\n1:name=systemd:/system.slice/NetworkManager.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/tuned.service\n10:memory:/system.slice/tuned.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/tuned.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/tuned.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice/tuned.service\n1:name=systemd:/system.slice/tuned.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/gssproxy.service\n10:memory:/system.slice/gssproxy.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/gssproxy.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/gssproxy.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice/gssproxy.service\n1:name=systemd:/system.slice/gssproxy.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/quant-fabric-sshd-443.service\n10:memory:/system.slice/quant-fabric-sshd-443.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/quant-fabric-sshd-443.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/quant-fabric-sshd-443.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice/quant-fabric-sshd-443.service\n1:name=systemd:/system.slice/quant-fabric-sshd-443.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/aegis.service\n10:memory:/system.slice/aegis.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/aegis.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/aegis.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice/aegis.service\n1:name=systemd:/system.slice/aegis.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/cloudmonitor.service\n10:memory:/system.slice/cloudmonitor.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/cloudmonitor.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/cloudmonitor.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice/cloudmonitor.service\n1:name=systemd:/system.slice/cloudmonitor.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/aegis\n10:memory:/system.slice/aegis.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/aegis.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/aegis.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice/aegis.service\n1:name=systemd:/system.slice/aegis.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/sshd.service\n10:memory:/system.slice/sshd.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/sshd.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/sshd.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice/sshd.service\n1:name=systemd:/system.slice/sshd.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/aliyun.service\n10:memory:/system.slice/aliyun.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/aliyun.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/aliyun.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice/aliyun.service\n1:name=systemd:/system.slice/aliyun.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/rsyslog.service\n10:memory:/system.slice/rsyslog.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/rsyslog.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/rsyslog.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice/rsyslog.service\n1:name=systemd:/system.slice/rsyslog.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/cloud-hub-worker-transport-mux.service\n10:memory:/system.slice/cloud-hub-worker-transport-mux.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/cloud-hub-worker-transport-mux.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/cloud-hub-worker-transport-mux.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice/cloud-hub-worker-transport-mux.service\n1:name=systemd:/system.slice/cloud-hub-worker-transport-mux.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/atd.service\n10:memory:/system.slice/atd.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/atd.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/atd.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice/atd.service\n1:name=systemd:/system.slice/atd.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/\n10:memory:/user.slice/user-0.slice/user@0.service\n9:freezer:/\n8:ioasids:/\n7:pids:/user.slice/user-0.slice/user@0.service\n6:net_cls,net_prio:/\n5:devices:/user.slice\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/\n1:name=systemd:/user.slice/user-0.slice/user@0.service/init.scope',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/system-serial\\x2dgetty.slice\n10:memory:/system.slice/system-serial\\x2dgetty.slice/serial-getty@ttyS0.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/system-serial\\x2dgetty.slice/serial-getty@ttyS0.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/system-serial\\x2dgetty.slice\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice\n1:name=systemd:/system.slice/system-serial\\x2dgetty.slice/serial-getty@ttyS0.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/system-getty.slice\n10:memory:/system.slice/system-getty.slice/getty@tty1.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/system-getty.slice/getty@tty1.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/system-getty.slice\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice\n1:name=systemd:/system.slice/system-getty.slice/getty@tty1.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/aegisMonitor\n10:memory:/system.slice/aegis.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/aegis.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/aegis.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice/aegis.service\n1:name=systemd:/system.slice/aegis.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/crond.service\n10:memory:/system.slice/crond.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/crond.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/crond.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice/crond.service\n1:name=systemd:/system.slice/crond.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/hermes-gateway-cloud-hub.service\n10:memory:/system.slice/hermes-gateway-cloud-hub.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/hermes-gateway-cloud-hub.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/hermes-gateway-cloud-hub.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice/hermes-gateway-cloud-hub.service\n1:name=systemd:/system.slice/hermes-gateway-cloud-hub.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/cloud-hub-api.service\n10:memory:/system.slice/cloud-hub-api.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/cloud-hub-api.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/cloud-hub-api.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice\n1:name=systemd:/system.slice/cloud-hub-api.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/quant-fabric-self-operating-daemon.service\n10:memory:/system.slice/quant-fabric-self-operating-daemon.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/quant-fabric-self-operating-daemon.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/quant-fabric-self-operating-daemon.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice\n1:name=systemd:/system.slice/quant-fabric-self-operating-daemon.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/cloud-hub-api-tls.service\n10:memory:/system.slice/cloud-hub-api-tls.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/cloud-hub-api-tls.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/cloud-hub-api-tls.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice\n1:name=systemd:/system.slice/cloud-hub-api-tls.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/qf-native-supervisor.service\n10:memory:/system.slice/qf-native-supervisor.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/qf-native-supervisor.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/qf-native-supervisor.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice\n1:name=systemd:/system.slice/qf-native-supervisor.service',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/user.slice\n10:memory:/user.slice/user-0.slice/session-55154.scope\n9:freezer:/\n8:ioasids:/\n7:pids:/user.slice/user-0.slice/session-55154.scope\n6:net_cls,net_prio:/\n5:devices:/user.slice\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice/sshd.service\n1:name=systemd:/user.slice/user-0.slice/session-55154.scope',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/user.slice\n10:memory:/user.slice/user-0.slice/session-55249.scope\n9:freezer:/\n8:ioasids:/\n7:pids:/user.slice/user-0.slice/session-55249.scope\n6:net_cls,net_prio:/\n5:devices:/user.slice\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice/sshd.service\n1:name=systemd:/user.slice/user-0.slice/session-55249.scope',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/user.slice\n10:memory:/user.slice/user-0.slice/session-55436.scope\n9:freezer:/\n8:ioasids:/\n7:pids:/user.slice/user-0.slice/session-55436.scope\n6:net_cls,net_prio:/\n5:devices:/user.slice\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice/sshd.service\n1:name=systemd:/user.slice/user-0.slice/session-55436.scope',
 '13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/user.slice\n10:memory:/user.slice/user-0.slice/session-55438.scope\n9:freezer:/\n8:ioasids:/\n7:pids:/user.slice/user-0.slice/session-55438.scope\n6:net_cls,net_prio:/\n5:devices:/user.slice\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice/sshd.service\n1:name=systemd:/user.slice/user-0.slice/session-55438.scope',
]
# Columns: pid,ppid,birth_ticks,comm,exe,cgroup_index,full_argv_sha256. Both
# historical collector 3705501 and exited transient 3705505 are excluded.
ROOT_IDENTITY_ROWS=[
 [1, 0, 5, 'systemd', '/usr/lib/systemd/systemd', 0, '1c2b122d0f9573e2700433b3c3158e7640d6cb32534b170d2b620e5da53a93de'],
 [487, 1, 310, 'systemd-journal', '/usr/lib/systemd/systemd-journald', 1, '65f388a1804eb5b5f4b1d349cb3c99a0d64a641104b044815a20ed0c72856527'],
 [533, 1, 321, 'systemd-udevd', '/usr/lib/systemd/systemd-udevd', 2, '57751e23d9848293d4c0f972c0776c582df083fdd0028f2657014ba500c4a00e'],
 [609, 1, 367, 'systemd-logind', '/usr/lib/systemd/systemd-logind', 3, '8b8c40f33a0599b43a323ab968e42c5eb6d8f0cb9a4dbd8cecb71e96cc757c3a'],
 [682, 1, 580, 'NetworkManager', '/usr/sbin/NetworkManager', 4, '2b511bf6f0cde47f2a441d051061437d5e3bfe09201bda481bb894ce93213e19'],
 [686, 1, 589, 'tuned', '/usr/libexec/platform-python3.6', 5, '4aa694d167ce07248b0c5adae069531c02d323ecaff741440f03a3989cbb878c'],
 [708, 1, 594, 'gssproxy', '/usr/sbin/gssproxy', 6, 'acf0032a26fc652d85cc465502b551619124ae7fe9d8c01d8ad9a8ea34e0f0c4'],
 [728, 1, 598, 'sshd', '/usr/sbin/sshd', 7, 'e0bde49fbee465b664a555eaa38603b8cf819550a25f2fc9f92af1fe40231f5c'],
 [731, 1, 598, 'AliYunDunUpdate', '/usr/local/aegis/aegis_update/AliYunDunUpdate', 8, '7edfd0ea6f80ca4ced6b91d2ccf404439bbe42b1286491cead2004ca66754f93'],
 [816, 1, 639, 'argusagent', '/usr/local/cloudmonitor/bin/argusagent', 9, 'c17e2d87bfcc0fed47f1e6b7baadca41eec16f1cb2d61d4f46e1d2678350318f'],
 [820, 816, 640, 'argusagent', '/usr/local/cloudmonitor/bin/argusagent', 9, '864fbae9af069a09140f27ac43b007f3fc5e1eaee27c2cb01e3dc7307e200f6f'],
 [872, 1, 655, 'AliYunDun', '/usr/local/aegis/aegis_client/aegis_12_93/AliYunDun', 10, 'a30c138f7fa4c1624d1394cc08b189f919184e959a3994ec9958146f3319a6b3'],
 [974, 1, 793, 'sshd', '/usr/sbin/sshd', 11, '211744bfe0e9d1e8fe635c8df5b9bedbc0cb8d6202e81adbf49423384fc4d623'],
 [976, 1, 793, 'aliyun-service.', '/usr/local/share/aliyun-assist/2.2.4.1097/aliyun-service', 12, '42cd4755ddfa6cd3a51dc76e12ad6f8614aeb0e0566639e6518dbab822edea59'],
 [981, 1, 794, 'rsyslogd', '/usr/sbin/rsyslogd', 13, 'b8efbc22a9a2aa7312783da4be430b284434b0bf5f438b98e1e15dd8d27e8698'],
 [982, 1, 794, 'python', '/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11', 14, '7c98c215a47b010875adfaa1c8e1adc11b2e5872590edd0607c8374f56653f77'],
 [994, 1, 797, 'atd', '/usr/sbin/atd', 15, 'e9c00154f834b332e2d2f8fa60210e02579bdfee03e3083f49932be516106e7d'],
 [1012, 1, 806, 'systemd', '/usr/lib/systemd/systemd', 16, '3127082f907652bfa48e38fddcaf16c3e73b2da5a2d64602eafe88869c222925'],
 [1018, 1, 806, 'agetty', '/usr/sbin/agetty', 17, '5979342a644fd90183d0a83e9963065adf4ed0ab922795335140d78efbd03969'],
 [1019, 1, 806, 'agetty', '/usr/sbin/agetty', 18, '9c3fb82dc15e452114594f38ba50e51de6b4c106a548c850aae621694c80b0e6'],
 [1075, 1012, 835, '(sd-pam)', '/usr/lib/systemd/systemd', 16, '971490059d839d27af3ded30a476216b92689d837b0236a700723fb13640e370'],
 [5284, 1, 1732, 'AliYunDunMonito', '/usr/local/aegis/aegis_client/aegis_12_93/AliYunDunMonitor', 19, '8e51593de2bb0c873b0b84eeea0cc88a6d1c2367c36cecea180fe2058c5bf967'],
 [6969, 1, 132711, 'crond', '/usr/sbin/crond', 20, '54ccb8cd28ed1bf0b4f92b735a5673d351109d09ca027199fb135b44f8696925'],
 [1424314, 1, 81703004, 'hermes', '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r10-r2-business-continuation-20261010/continuation-20261015/mandate-1qsr-actual-continuation-r1/hermes0221-upgrade-r1/candidate-linux-r1/synthetic-home/tools/python-3.14.7+20260901-linux-x64/bin/python3.14', 21, '751465610e5f6723884c0cc7ce912f7797f510a2381f32552b8f5fa9b7dc9fc7'],
 [1424316, 1424314, 81703005, 'bash', '/usr/bin/bash', 21, '58511baac48dbd36b711b7ed0ce0e2ac493da616c2532812a792c7b7ac0d9aaa'],
 [1424317, 1424314, 81703005, 'bash', '/usr/bin/bash', 21, '58511baac48dbd36b711b7ed0ce0e2ac493da616c2532812a792c7b7ac0d9aaa'],
 [1424318, 1424316, 81703006, 'tee', '/usr/bin/tee', 21, 'fe73ace4e0260d0c904bffb1ec9749fec99257cc44811cc73b5e9440e16bb516'],
 [1424319, 1424317, 81703006, 'tee', '/usr/bin/tee', 21, '6cd140ea0cac7f1124f6b888461a47166ff0dd4920f2c3b4f681f3740b4a95fa'],
 [1794531, 1, 109544807, 'python', '/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11', 22, '51e1dd1d06702ebc648ccc2a271619a9a594149e9af44584234e57d792ac33e9'],
 [2073130, 1, 128016315, 'python', '/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11', 23, 'a707093272cc259d89a55e288512deefa8a1880b584fa55fe0b5b5e8fe3e61cc'],
 [3110709, 1, 169536168, 'python', '/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11', 24, '74f752cf052b57d9b2b11f635a5cb6549f7fb7de9d08c64faf27c579eee0c17f'],
 [3210301, 1, 173030584, 'python', '/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11', 25, '9d93d0ecb34616d8e6c2c842ab7b7a432a7df47cab80631d41f8bdd936a4d946'],
 [3668469, 974, 187754261, 'sshd', '/usr/sbin/sshd', 26, 'ddf884ed58a92daf5cf129c3f4ccec8986841fbc029edf9f5ffdde680deb6797'],
 [3668485, 3668469, 187754323, 'sshd', '/usr/sbin/sshd', 26, 'ccbe44ca8b71a6ab02994052d62097772f8473cdbbd1d9eecaa445fe86c70040'],
 [3668486, 3668485, 187754332, 'bash', '/usr/bin/bash', 26, '70458f7ab64acaa2f17d502161ce831a64212cf7493447837f259e696b0f6cf1'],
 [3681218, 974, 188111925, 'sshd', '/usr/sbin/sshd', 27, 'ddf884ed58a92daf5cf129c3f4ccec8986841fbc029edf9f5ffdde680deb6797'],
 [3681231, 3681218, 188111984, 'sshd', '/usr/sbin/sshd', 27, 'dc5367bdf753359a959dd2254b942bccf05fa204f5d006ac099ccb4908587220'],
 [3681232, 3681231, 188111994, 'bash', '/usr/bin/bash', 27, '70458f7ab64acaa2f17d502161ce831a64212cf7493447837f259e696b0f6cf1'],
 [3704923, 974, 188835913, 'sshd', '/usr/sbin/sshd', 28, 'ddf884ed58a92daf5cf129c3f4ccec8986841fbc029edf9f5ffdde680deb6797'],
 [3704936, 3704923, 188835993, 'sshd', '/usr/sbin/sshd', 28, '4a056195c6b5e4ac7e73e7587ac869eab965adeb583a78a33986dcfa33b61eea'],
 [3705007, 974, 188836211, 'sshd', '/usr/sbin/sshd', 29, 'ddf884ed58a92daf5cf129c3f4ccec8986841fbc029edf9f5ffdde680deb6797'],
 [3705030, 3705007, 188836278, 'sshd', '/usr/sbin/sshd', 29, '548108993ee715e655b0b8b0a0c0fd87e072a7585511bc347163155bd8fdae32'],
 [3705031, 3705030, 188836288, 'bash', '/usr/bin/bash', 29, '70458f7ab64acaa2f17d502161ce831a64212cf7493447837f259e696b0f6cf1'],
]
ROOT_IDENTITIES={r[0]:dict(zip(('pid','ppid','birth','comm','exe','cgroup','argv_sha256'),
                r[:5]+[ROOT_IDENTITY_CGROUPS[r[5]],r[6]]),uid=0)for r in ROOT_IDENTITY_ROWS}
# Root observed this nonroot business master separately at 03:09:27Z. Its exact
# cgroup was separately received in c5ac5633…10acf, observed 03:12:15Z.
NATIVE_CGROUP='13:rdma:/\n12:perf_event:/\n11:cpu,cpuacct:/system.slice/qf-native-dry-fa4f2ad1abc175d95d5e1c42e05223d7.service\n10:memory:/system.slice/qf-native-dry-fa4f2ad1abc175d95d5e1c42e05223d7.service\n9:freezer:/\n8:ioasids:/\n7:pids:/system.slice/qf-native-dry-fa4f2ad1abc175d95d5e1c42e05223d7.service\n6:net_cls,net_prio:/\n5:devices:/system.slice/qf-native-dry-fa4f2ad1abc175d95d5e1c42e05223d7.service\n4:cpuset:/\n3:hugetlb:/\n2:blkio:/system.slice\n1:name=systemd:/system.slice/qf-native-dry-fa4f2ad1abc175d95d5e1c42e05223d7.service'
ROOT_IDENTITIES[3209920]={'pid':3209920,'uid':65532,'ppid':1,'birth':173023173,
    'comm':'bwrap','exe':'/usr/bin/bwrap','cgroup':NATIVE_CGROUP,
    'argv_sha256':'23550641a855f0388058f1e223b23a50dab972428702d53578f1922614987b82'}
IDENTITY_FIELDS=('uid','ppid','birth','comm','exe','cgroup','argv_sha256')
WORKBENCH_CHAINS={3705031:(3705031,3705030,3705007,974,1),
    3681232:(3681232,3681231,3681218,974,1),3668486:(3668486,3668485,3668469,974,1)}
WORKBENCH_SHELLS=set(WORKBENCH_CHAINS)
OBSERVER_EXE='/usr/libexec/platform-python3.6'
# Root reviewed these current trigger sources as existing business entries,
# not Main engineering execution. The three unrelated business version
# differences stay recorded; their full dependency audit is outside this gate.
MAIN_TRIGGER_POLICY={'active_timers': ['dnf-makecache.timer',
                   'fstrim.timer',
                   'quant-fabric-autonomy-sleep-wake.timer',
                   'quant-fabric-worker-immunity-monitor.timer',
                   'systemd-tmpfiles-clean.timer'],
 'business_version_differences_not_engineering_gate': [{'deployed_path': '/opt/quant-fabric/10_scripts/hub_cognitive_observer.py',
                                                        'sha256': '59ba85faf193d8a1996bb60417b8d2852b31151c1348c806450fb3f6c21c62b4'},
                                                       {'deployed_path': '/opt/quant-fabric/10_scripts/durable_worker_autonomy_monitor.py',
                                                        'sha256': '309a0b932abe80b8b0da79f85503b7290541f30e0c188022a6d671579df6a8d6'},
                                                       {'deployed_path': '/opt/quant-fabric/10_scripts/canonical_delivery_registry.py',
                                                        'sha256': 'e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff'}],
 'cron_directories': {'/etc/cron.d': ['0hourly',
                                      'quant-fabric-canonical-delivery-registry',
                                      'quant-fabric-durable-worker-autonomy',
                                      'quant-fabric-jsonl-integrity',
                                      'quant-fabric-research-observer',
                                      'quant-fabric-self-operating-watchdog',
                                      'quant-fabric-worker-security-cutover',
                                      'raid-check',
                                      'update-motd'],
                      '/etc/cron.daily': ['logrotate'],
                      '/etc/cron.hourly': ['0anacron'],
                      '/etc/cron.monthly': [],
                      '/etc/cron.weekly': [],
                      '/var/spool/cron': ['root']},
 'directory_source_at': '2026-10-29T03:19:58.350244Z',
 'files': [('/etc/crontab', 451, '59e73f3778332c2270a16544dd1333725bf9d01213119b6d50e05bdd5db31cba'),
           ('/etc/anacrontab', 541, 'bb6371d86936214cabbfc5e70d71375a8ab0b71e45e2c34db08e61f94da8efc7'),
           ('/var/spool/cron/root', 1241, '00028728231a332fd053d83e7f76c08de1728561ea6d5dbc45470fcd7f0b8ea3'),
           ('/etc/cron.d/0hourly', 128, 'ad03f0fdb025e5b5a1c7f83cce837bb3ef8acfc8276efec6a17d39ec5a34756e'),
           ('/etc/cron.d/quant-fabric-canonical-delivery-registry',
            230,
            'e0c2fbb805e929d6d45ee09bb3918fb799ff2ddea87a38003fc7f9b64bdeefa2'),
           ('/etc/cron.d/quant-fabric-durable-worker-autonomy',
            235,
            '1fa2cd71cdedaeaad6381e3ab565b87c0d6d3390c1defb2db12de941a933f8d4'),
           ('/etc/cron.d/quant-fabric-jsonl-integrity',
            247,
            'f02f30d9b3b42ea5fab604a7600a8ce8d6076c12710569b88dcb898c945e342c'),
           ('/etc/cron.d/quant-fabric-research-observer',
            364,
            '375274517d7dd062177fab66038e041b71d6b999e8e37d9a67ebef48b722bdab'),
           ('/etc/cron.d/quant-fabric-self-operating-watchdog',
            207,
            '2c63ef2593a8ebd4a59fc77c53021e52f040ffcd90613f34f3a5a1a5890013fd'),
           ('/etc/cron.d/quant-fabric-worker-security-cutover',
            196,
            '79776c1dd72855855438366ee2d474eb165e50c28942a81a09a181708c4dda96'),
           ('/etc/cron.d/raid-check', 108, '956a26928fc240bc49ea9c6ddacf775193998a1c10ef00b858f0c7d51bb6f10a'),
           ('/etc/cron.d/update-motd', 191, 'db1058131c77d6d877b6263970820f07691274d18cfacfeb25d762f9819cd867'),
           ('/etc/cron.hourly/0anacron', 575, '1d0005fe0496baaa54a56ab242a84d5007f5596ec585ea03a0125f708ad8582e'),
           ('/etc/cron.daily/logrotate', 189, 'a2b9806ef76e901d9d19173acc13cbead3ce816d726f2736b34f4381f4d28106'),
           ('/etc/systemd/system/quant-fabric-autonomy-sleep-wake.timer',
            213,
            '8bd23d20f1ce4fced77bb6c2ff450e1597769d80c06b2d9dcc78c025a6a2863d'),
           ('/etc/systemd/system/quant-fabric-autonomy-sleep-wake.service',
            387,
            '3489a4577ceeda34bec9045222c51af4d26d7da55e5d49908f9cf0719ca82515'),
           ('/etc/systemd/system/quant-fabric-worker-immunity-monitor.timer',
            221,
            '053650e69bfe00068be9744feb8ff1afe8cd65865f037a5f48036a3fc005c676'),
           ('/etc/systemd/system/quant-fabric-worker-immunity-monitor.service',
            491,
            '7def734750c57aa7b4b6706f68c0c53fb35a098fb65448d9151b56102b438978'),
           ('/etc/systemd/system/quant-fabric-worker-immunity-monitor.service.d/v7-hardening.conf',
            51,
            '9a263acfb35c28e33b6e1fdecba06af186eb40c26278c00aea66866f9998fa94'),
           ('/etc/systemd/system/quant-fabric-worker-immunity-monitor.timer.d/v7-schedule.conf',
            69,
            '0a74ba374f201932025196b62b4ea4d591a9824ec295285847d0f836186efc05'),
           ('/opt/quant-fabric/04_reports/r19-held-claim-original-cron-budgeted-bridge-r7/Main_original_cron_budgeted_bridge_R2.py',
            28115,
            'fd2eb3a314a836a1b92ace751283538d8a967afde693bc2a0b27971629c672a4'),
           ('/opt/quant-fabric/10_scripts/autonomy_sleep_wake.py',
            24106,
            'c156d51b0f0f824eb87b0f43c97861175df1824053e78f10a3446f12142c3e74'),
           ('/opt/quant-fabric/10_scripts/worker_identity_selfupdate_immunity.py',
            23488,
            '351f78a2b9fd81a0116bbf08f7601acc45bb9b2c0b53ad8c10b7a1281c5e2610')],
 'loaded_units': {'quant-fabric-autonomy-sleep-wake.service': {'DropInPaths': '',
                                                               'Environment': '',
                                                               'EnvironmentFiles': '',
                                                               'ExecStartPost': '',
                                                               'ExecStartPre': '',
                                                               'FragmentPath': '/etc/systemd/system/quant-fabric-autonomy-sleep-wake.service',
                                                               'NeedDaemonReload': 'no'},
                  'quant-fabric-autonomy-sleep-wake.timer': {'DropInPaths': '',
                                                             'FragmentPath': '/etc/systemd/system/quant-fabric-autonomy-sleep-wake.timer',
                                                             'NeedDaemonReload': 'no'},
                  'quant-fabric-worker-immunity-monitor.service': {'DropInPaths': '/etc/systemd/system/quant-fabric-worker-immunity-monitor.service.d/v7-hardening.conf',
                                                                   'Environment': '',
                                                                   'EnvironmentFiles': '',
                                                                   'ExecStartPost': '',
                                                                   'ExecStartPre': '',
                                                                   'FragmentPath': '/etc/systemd/system/quant-fabric-worker-immunity-monitor.service',
                                                                   'NeedDaemonReload': 'no'},
                  'quant-fabric-worker-immunity-monitor.timer': {'DropInPaths': '/etc/systemd/system/quant-fabric-worker-immunity-monitor.timer.d/v7-schedule.conf',
                                                                 'FragmentPath': '/etc/systemd/system/quant-fabric-worker-immunity-monitor.timer',
                                                                 'NeedDaemonReload': 'no'}},
 'source_at': ['2026-10-29T03:12:15.754406Z', '2026-10-29T03:18:57.976105Z',
               '2026-10-29T07:00:18.829289+00:00', '2026-10-29T07:02:28.008206+00:00',
               '2026-10-29T07:04:02.580890+00:00'],
 'source_sha256': ['c5ac5633fff0ebab72efda8ce875a3bc18a82d5c8a223f5574f7a0f879610acf',
                   'c35c6be89ee856fce45587dce5da79d0c1e8f9ec22749518ab19701ea5424479',
                   '5479525f07468da61bb74a160279ce81c3e1d9950255683f21ca8546a6862b43',
                   '6390dde88d781451048953edb2f83d545f401b5643181d10b561b9942ae01ade',
                   '4bce8a91f2fecb1cc9bb8192955444517c8e7a1cea1652228a5c45b53ea82f52'],
 'timer_unit_files': {'chrony-dnssrv@.timer': 'disabled',
                      'dnf-makecache.timer': 'enabled',
                      'fstrim.timer': 'enabled',
                      'fwupd-refresh.timer': 'disabled',
                      'mdadm-last-resort@.timer': 'static',
                      'mdcheck_continue.timer': 'disabled',
                      'mdcheck_start.timer': 'disabled',
                      'mdmonitor-oneshot.timer': 'disabled',
                      'podman-auto-update.timer': 'disabled',
                      'quant-fabric-autonomy-sleep-wake.timer': 'enabled',
                      'quant-fabric-worker-immunity-monitor.timer': 'enabled',
                      'sysstat-collect.timer': 'disabled',
                      'sysstat-summary.timer': 'disabled',
                      'systemd-tmpfiles-clean.timer': 'static',
                      'unbound-anchor.timer': 'disabled'}}


# Normal invocation of the two reviewed periodic business entries may appear
# with fresh PIDs. Only their fixed full argv, trusted exe, UID/PPID and exact
# unit cgroup are accepted; a same-cgroup arbitrary Python is never accepted.
BUSINESS_DYNAMIC_ROLES={
 'quant-fabric-autonomy-sleep-wake.service':('/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11','/opt/quant-fabric/10_scripts/autonomy_sleep_wake.py'),
 'quant-fabric-worker-immunity-monitor.service':('/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python','/opt/quant-fabric/10_scripts/worker_identity_selfupdate_immunity.py')}


def dynamic_business_role(c,row):
    for unit,argv in BUSINESS_DYNAMIC_ROLES.items():
        if(row['uid']==0 and row['ppid']==1 and row['exe']==os.path.realpath(argv[0])
           and row['argv_sha256']==c.sha(b'\0'.join(x.encode()for x in argv)+b'\0')
           and '1:name=systemd:/system.slice/'+unit in row['cgroup'].splitlines()):
            return unit
    return None


SSH_PROC=Path('/proc')
SSH_PRIVSEP_EXE='/usr/sbin/sshd'
SSH_PRIVSEP_MASTERS=(728,974)
SSH_PRIVSEP_SOURCE_SHA='6bd809c60f7c931c3e0cb773d5d16da529a832f549e5d5d3b92988efed9b40a5'


def ssh_proc_bytes(c,path,cap):
    with open(str(path),'rb')as stream:raw=stream.read(cap+1)
    c.need(len(raw)<=cap,'ssh_privsep_proc_bound_UNKNOWN')
    return raw


def ssh_live_identity(c,pid):
    c.need(type(pid)is int and pid>1,'ssh_privsep_pid_UNKNOWN');base=SSH_PROC/str(pid)
    def identity():
        raw=ssh_proc_bytes(c,base/'stat',4096).decode('ascii');end=raw.rfind(')');fields=raw[end+1:].split()
        c.need(raw.startswith(str(pid)+' (')and end>0 and len(fields)>19,'ssh_privsep_stat_UNKNOWN')
        return {'pid':pid,'comm':raw[raw.find('(')+1:end],'ppid':int(fields[1]),'birth':int(fields[19])}
    before=identity();status=ssh_proc_bytes(c,base/'status',16384).decode('ascii').splitlines()
    def credentials(name):
        found=[line.split()[1:]for line in status if line.startswith(name+':')]
        c.need(len(found)==1 and len(found[0])==4 and all(x.isdigit()for x in found[0]),'ssh_privsep_credentials_UNKNOWN')
        return [int(x)for x in found[0]]
    uids=credentials('Uid');gids=credentials('Gid');argv=ssh_proc_bytes(c,base/'cmdline',65536)
    row=dict(before,uid=uids[0],uid_fields=uids,gid_fields=gids,exe=os.readlink(str(base/'exe')),
        cgroup=ssh_proc_bytes(c,base/'cgroup',4096).decode('ascii').strip(),
        argv_sha256=c.sha(argv),sshd_title=argv.rstrip(b'\0').decode('ascii'))
    c.need(identity()==before,'ssh_privsep_identity_race_UNKNOWN')
    return row


def ssh_all_children(c,pid):
    base=SSH_PROC/str(pid)/'task';names=os.listdir(str(base))
    c.need(0<len(names)<=128 and all(x.isdigit()for x in names),'ssh_privsep_tasks_UNKNOWN')
    tasks={};children=[]
    for name in sorted(names,key=int):
        values=ssh_proc_bytes(c,base/name/'children',4096).split()
        c.need(len(values)<=128 and all(x.isdigit()for x in values),'ssh_privsep_children_UNKNOWN')
        ids=[int(x)for x in values];c.need(all(x>1 for x in ids),'ssh_privsep_child_pid_UNKNOWN')
        tasks[name]=ids;children.extend(ids)
    c.need(len(children)<=128 and len(set(children))==len(children),'ssh_privsep_child_inventory_UNKNOWN')
    return {'task_children':tasks,'all_children':sorted(children)}


def exact_root_privsep_pair(c,row,master):
    reason='ssh_privsep_pair_CHANGED_UNKNOWN_pid_'+str(row['pid'])
    try:
        c.need(row['ppid']in SSH_PRIVSEP_MASTERS and master['pid']==row['ppid'],reason)
        mb=ssh_live_identity(c,master['pid']);pb=ssh_live_identity(c,row['pid'])
        c.need(all(mb.get(k)==master.get(k)for k in IDENTITY_FIELDS),reason)
        c.need(all(pb.get(k)==row.get(k)for k in IDENTITY_FIELDS),reason)
        c.need(mb['uid_fields']==[0]*4 and mb['exe']==SSH_PRIVSEP_EXE and mb['comm']=='sshd',reason)
        c.need(pb['uid_fields']==[0]*4 and pb['exe']==SSH_PRIVSEP_EXE and pb['comm']=='sshd'
            and pb['sshd_title']=='sshd: root [priv]'and pb['cgroup']==mb['cgroup'],reason)
        pc=ssh_all_children(c,pb['pid']);c.need(len(pc['all_children'])==1,reason)
        child=pc['all_children'][0];c.need(child not in (pb['pid'],mb['pid']),reason)
        nb=ssh_live_identity(c,child);nc=ssh_all_children(c,child)
        c.need(nb['uid_fields']==[74]*4 and nb['ppid']==pb['pid']and nb['exe']==SSH_PRIVSEP_EXE
            and nb['comm']=='sshd'and nb['sshd_title']=='sshd: root [net]'and nb['cgroup']==pb['cgroup']
            and mb['birth']<=pb['birth']<=nb['birth']and not nc['all_children'],reason)
        before={'master':mb,'parent':pb,'parent_children':pc,'net_child':nb,'net_child_children':nc}
        after={'master':ssh_live_identity(c,master['pid']),'parent':ssh_live_identity(c,row['pid']),
            'parent_children':ssh_all_children(c,row['pid']),'net_child':ssh_live_identity(c,child),
            'net_child_children':ssh_all_children(c,child)}
        c.need(before==after,reason)
        return {'classification':'EXACT_ROOT_UNAUTHENTICATED_PRIVSEP_PAIR','source_sha256':SSH_PRIVSEP_SOURCE_SHA,
            'before':before,'after':after}
    except c.Denied:raise
    except (OSError,ValueError,IndexError,UnicodeError)as error:
        raise c.Denied(reason+':'+type(error).__name__)


def check_processes(c,snapshot):
    rows=snapshot['rows'];me=os.getpid()
    c.need(isinstance(ROOT_IDENTITIES,dict) and ROOT_IDENTITIES and c.is_hash(ROOT_IDENTITY_SOURCE_SHA),'root_identity_policy_NOT_READY')
    c.need(all(isinstance(r.get('cgroup'),str) and c.is_hash(r.get('argv_sha256'))for r in ROOT_IDENTITIES.values()),'identity_policy_NOT_READY')
    c.need(me in rows and rows[me]['uid']==0 and rows[me]['exe']==OBSERVER_EXE,'observer_identity_UNKNOWN')
    shell=rows[me]['ppid'];c.need(shell in WORKBENCH_CHAINS,'unreviewed_observer_parent_UNKNOWN')
    chain=WORKBENCH_CHAINS[shell]
    # Validate fixed shell/sshd identity BEFORE any observer exemption.
    for pid in chain:
        c.need(pid in rows and pid in ROOT_IDENTITIES,'Workbench_chain_missing_UNKNOWN')
        c.need(all(rows[pid].get(k)==ROOT_IDENTITIES[pid].get(k)for k in IDENTITY_FIELDS),'Workbench_identity_CHANGED_UNKNOWN')
    for child,parent in zip(chain,chain[1:]):c.need(rows[child]['ppid']==parent,'Workbench_parent_changed_UNKNOWN')
    for u,(pid,birth)in UNITS.items():
        c.need(pid in rows and rows[pid]['birth']==birth and u in rows[pid]['cgroup'],'business_binding_CHANGED_UNKNOWN')
    privsep=[]
    for pid,row in rows.items():
        if pid in ROOT_IDENTITIES:
            c.need(all(row.get(k)==ROOT_IDENTITIES[pid].get(k)for k in IDENTITY_FIELDS),'approved_role_exec_or_identity_CHANGED_UNKNOWN')
            continue
        if pid==me:continue
        if dynamic_business_role(c,row):continue
        # Dynamic unauthenticated OpenSSH only; no fake title/name exception.
        if(row['uid']==0 and row['comm']=='sshd'and row['exe']=='/usr/sbin/sshd'and row['ppid']in(728,974)
           and row['ppid']in rows and row['cgroup']==rows[row['ppid']]['cgroup']):
            title=open('/proc/'+str(pid)+'/cmdline','rb').read(512).strip(b'\0 ').decode('ascii','replace')
            if title in('sshd: [accepted]','sshd: [preauth]')and not any(r['ppid']==pid for r in rows.values()):continue
            if title=='sshd: root [priv]':
                privsep.append(exact_root_privsep_pair(c,row,rows[row['ppid']]))
                continue
        # Closed world: native aliases, renamed Python/bash and unknown OS
        # workers are UNKNOWN until their actual role is reviewed.
        raise c.Denied('unclassified_root_userspace_UNKNOWN_pid_'+str(pid))
    for wb in WORKBENCH_SHELLS:
        if wb in rows:c.need(all(pid==me for pid,r in rows.items()if r['ppid']==wb),'Workbench_has_other_child_UNKNOWN')
    return {'observer_chain':[me]+list(chain),'approved_identity_source_sha256':ROOT_IDENTITY_SOURCE_SHA,'identity_source_at':ROOT_IDENTITY_SOURCE_AT,
            'native_identity_source_sha256':'c5ac5633fff0ebab72efda8ce875a3bc18a82d5c8a223f5574f7a0f879610acf',
            'known_role_pids':sorted(set(rows)&set(ROOT_IDENTITIES)),'exact_ssh_privsep_pairs':privsep}


def read_properties(c,unit,keys):
    arrays=[key for key in keys if unit in SERVICE_ARRAY_OBJECTS and key in SERVICE_EMPTY_ARRAYS]
    scalar=[key for key in keys if key not in arrays];row={};proof={}
    raw=command(c,['systemctl','show',unit]+sum((['-p',k]for k in scalar),[]))
    reason='loaded_business_trigger_definition_CHANGED_UNKNOWN_'+unit
    for line in raw.splitlines():
        c.need('='in line,reason);key,value=line.split('=',1)
        c.need(key in scalar and key not in row,reason);row[key]=value
    c.need(set(row)==set(scalar),reason)
    for key in arrays:
        evidence=busctl_array(c,unit,key)
        c.need(evidence['returncode']==0 and evidence['stderr']==''
            and evidence['stdout']==SERVICE_EMPTY_ARRAYS[key],reason+':'+key)
        row[key]='';proof[key]=evidence  # API-proven empty, never missing-default.
    return row,proof


def check_main_triggers(c):
    policy=MAIN_TRIGGER_POLICY
    c.need(isinstance(policy,dict) and policy,'current_Main_trigger_sources_NOT_READY')
    configs={}
    for path,size,want in policy['files']:
        raw=pinned_read(c,path)
        c.need(len(raw)==size and c.sha(raw)==want,'current_Main_trigger_source_CHANGED_UNKNOWN_'+path)
        configs[path]={'bytes':size,'sha256':want}
    for path,want in policy['cron_directories'].items():
        fd=c.open_directory(path)
        try:names=os.listdir(fd)
        finally:os.close(fd)
        c.need(len(names)<=128 and sorted(names)==want,'current_cron_inventory_CHANGED_UNKNOWN_'+path)
    raw=command(c,['systemctl','list-unit-files','--type=timer','--no-pager','--no-legend'])
    units={}
    for line in raw.splitlines():
        columns=line.split();c.need(len(columns)==2,'timer_inventory_shape_UNKNOWN');units[columns[0]]=columns[1]
    c.need(units==policy['timer_unit_files'],'timer_inventory_CHANGED_UNKNOWN')
    raw=command(c,['systemctl','list-timers','--all','--no-pager','--no-legend']);active=[]
    for line in raw.splitlines():
        columns=line.split();c.need(len(columns)>=2 and columns[-2].endswith('.timer'),'active_timer_shape_UNKNOWN');active.append(columns[-2])
    c.need(sorted(active)==policy['active_timers'],'active_timer_inventory_CHANGED_UNKNOWN')
    loaded={};loaded_arrays={}
    for name,want in policy['loaded_units'].items():
        row,arrays=read_properties(c,name,sorted(want))
        c.need(row==want,'loaded_business_trigger_definition_CHANGED_UNKNOWN_'+name);loaded[name]=row
        if arrays:loaded_arrays[name]=arrays
    return {'source_sha256':policy['source_sha256'],'source_at':policy['source_at'],
        'directory_source_at':policy['directory_source_at'],'observed_at':c.stamp(time.time()),
        'files':configs,'cron_directories':policy['cron_directories'],'timer_unit_files':units,
        'active_timers':sorted(active),'loaded_units':loaded,'loaded_array_api':loaded_arrays,
        'classification':'EXISTING_BUSINESS_TRIGGERS_CONTINUE_NO_ORIGINAL_MAIN_ENGINEERING_TRIGGER',
        'business_version_differences_not_engineering_gate':policy['business_version_differences_not_engineering_gate']}


def classify_jobs(c,raw):
    known=set(UNITS)|{name[:-6]+'.service'for name in MAIN_TRIGGER_POLICY['timer_unit_files']}
    found=[]
    for line in raw.splitlines():
        cols=line.split()
        c.need(len(cols)==4 and cols[0].isdigit() and cols[1]in known and cols[2]=='start'
            and cols[3]in('waiting','running'),'unclassified_systemd_job_UNKNOWN')
        found.append({'job':cols[0],'unit':cols[1],'type':cols[2],'state':cols[3]})
    return found


def collect(c):
    triggers=check_main_triggers(c)
    pins={}
    for key,(path,size,want)in PINS.items():
        raw=pinned_read(c,path);c.need(len(raw)==size and c.sha(raw)==want,'source_pin_CHANGED_UNKNOWN');pins[key]={'path':path,'bytes':size,'sha256':want}
    # MAIN_REVIEW/driver are reviewed DEFAULT_OFF artifacts. Their presence is
    # not a queued request. A new top-level artifact requires classification.
    entries=set(os.listdir(str(STAGE)));c.need(entries=={'MAIN_REVIEW.json','evidence','driver.default.py','source'},'NEXT_STAGES_changed_UNKNOWN')
    properties={}
    for unit,(pid,birth)in UNITS.items():
        raw=command(c,['systemctl','show',unit,'-p','LoadState','-p','ActiveState','-p','SubState','-p','MainPID','-p','ControlPID'])
        row=dict(x.split('=',1)for x in raw.splitlines()if'='in x)
        c.need(row=={'LoadState':'loaded','ActiveState':'active','SubState':'running','MainPID':str(pid),'ControlPID':'0'},'unit_changed_or_control_inflight_UNKNOWN');properties[unit]=row
    jobs=classify_jobs(c,command(c,['systemctl','list-jobs','--no-legend','--no-pager']))
    first=process_snapshot(c);a=check_processes(c,first);time.sleep(.2);second=process_snapshot(c);b=check_processes(c,second)
    return {'schema':'qf.r51.root-preclaim-raw-inputs.v1','scope':'ORIGINAL_MAIN_ENGINEERING_CONTROL_ONLY_NOT_BUSINESS_ACCEPTANCE',
            'current_Main_triggers':triggers,'source_pins':pins,'NEXT_STAGES_entries':sorted(entries),'units':properties,'systemd_jobs':jobs,
            'samples':[first,second],'sample_classification':[a,b],
            'engineering_outbox_basis':'Historical Main channel is synchronous SSH one-shot, no generic Hub engineering queue in the reviewed driver; NEXT_STAGES exact DEFAULT_OFF artifacts, no active control request or unclassified worker observed. Business queues are not cleared or queried.',
            'historical_source_time_not_refreshed':True,'observed_at':c.stamp(time.time())}


def documents(c,task,bundle,now):
    nonce=secrets.token_hex(32);stamp=c.stamp(now);body_sha=c.sha(c.canonical(bundle));sources={};docs={}
    for key,(name,schema,checks)in c.OBSERVATIONS.items():
        proof={'schema':schema,'task_id':task,'nonce':nonce,'expected_revision':231,'expected_sha256':c.ORIGINAL_SHA,
               'observed_at':stamp,'checks':dict(checks),'source_refs':[{'source_id':'root-current-raw-inputs','sha256':body_sha,'json_pointer':'/source_pins' if key=='last_call'else'/samples' if key=='inflight'else'/NEXT_STAGES_entries'}]}
        docs[name]=c.canonical(proof);sources[key]={'file':name,'sha256':c.sha(docs[name]),'json_pointer':'/checks'}
    review={'schema':c.REVIEW_SCHEMA,'task_id':task,'nonce':nonce,'expected_revision':231,'expected_sha256':c.ORIGINAL_SHA,
            'issued_at':stamp,'expires_at':c.stamp(now+300),'writer':dict(c.WRITER),'decision':'ALLOW_CLAIM',
            'historical_freeze':{'object_id':'checkpoint231','sha256':c.CHECKPOINT_SHA,'json_pointer':'/Main_engineering'},'sources':sources}
    docs[c.PREFLIGHT]=c.canonical(review)
    req={'schema':c.REQUEST_SCHEMA,'expected_revision':231,'expected_sha256':c.ORIGINAL_SHA,'preflight_sha256':c.sha(docs[c.PREFLIGHT]),'nonce':nonce}
    return docs,req


def put_document(c,directory,name,raw,attempt):
    c.read_leaf(directory,name,c.MAX_PROOF,optional=True)
    tmp='.preclaim-'+attempt+'-'+name+'.tmp'
    fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=directory)
    try:c.safe_stat(os.fstat(fd),0,private=True);c.write_all(fd,raw);os.fsync(fd)
    finally:os.close(fd)
    os.replace(tmp,name,src_dir_fd=directory,dst_dir_fd=directory);os.fsync(directory)


def invalidate(c,directory,task,attempt,decision):
    old=c.read_leaf(directory,c.PREFLIGHT,c.MAX_PROOF,optional=True)
    if old is not None:
        archive='.preclaim-'+attempt+'-previous-review.json'
        c.need(c.read_leaf(directory,archive,c.MAX_PROOF,optional=True)is None,'archive_nonce_collision')
        # Atomic move revokes the fixed-path capability AND preserves evidence.
        os.rename(c.PREFLIGHT,archive,src_dir_fd=directory,dst_dir_fd=directory);os.fsync(directory)
    raw=c.canonical({'schema':c.REVIEW_SCHEMA,'task_id':task,'decision':decision,
                     'attempt_nonce':attempt,'at':c.stamp(time.time()),
                     'reason':'Root publication attempt; not an ALLOW or a claim'})
    put_document(c,directory,c.PREFLIGHT,raw,attempt)


def leftovers(c,directory):
    names=os.listdir(directory);c.need(len(names)<=128,'state_entry_bound_UNKNOWN');out=[]
    for name in names:
        if not name.startswith('.preclaim-'):continue
        c.need(len(out)<32,'publication_artifact_bound_requires_root_reconciliation')
        raw=c.read_leaf(directory,name,c.MAX_PROOF,allow_empty=True)
        out.append({'name':name,'bytes':len(raw),'sha256':c.sha(raw)})
    # Never apply or delete these by a phase label. Unique nonce filenames let
    # a fresh attempt proceed while preserving bounded interrupted evidence.
    return sorted(out,key=lambda x:x['name'])


def run(c,task,publish=False,collector=collect,state=None,output=None):
    c.need(re.fullmatch(c.TASK_RE,task)is not None,'task_shape')
    directory=c.open_directory(state or c.STATE,private=True);lock=None;revoked=False;attempt=secrets.token_hex(16)
    try:
        lock=c.lock_state(directory)
        if publish:
            invalidate(c,directory,task,attempt,'IN_PROGRESS');revoked=True
        raw=c.read_leaf(directory,c.LEDGER,c.MAX_LEDGER)
        c.need(c.sha(raw)==c.ORIGINAL_SHA and c.decode(raw)['revision']==231,'authority_changed_no_preclaim')
        c.need(c.read_leaf(directory,c.PENDING,c.MAX_LEDGER,optional=True,allow_empty=True)is None,'pending_ledger_write_UNKNOWN')
        checkpoint=c.decode(c.custody_object(c.CUSTODY,c.CHECKPOINT,c.CHECKPOINT_SHA))
        c.need(checkpoint['Main_engineering']=='QUIESCENT_RE_FROZEN_AFTER_A0','historical_freeze_mismatch')
        # Current Main trigger configuration must be independently collected;
        # historical triggerable_engineering_timers=0 is NOT accepted as current.
        prior=leftovers(c,directory)
        bundle=collector(c);bundle['prior_publication_artifacts']=prior
        bundle=c.decode(c.canonical(bundle))
        now=time.time();docs,req=documents(c,task,bundle,now)
        if publish:
            for name in [c.OBSERVATIONS[k][0]for k in sorted(c.OBSERVATIONS)]+[c.PREFLIGHT]:
                put_document(c,directory,name,docs[name],secrets.token_hex(16))
            c.validate_preflight(directory,task,req,c.CUSTODY,0,time.time())
        result={'state':'PUBLISHED_FOUR_EVIDENCE_FILES_NOT_CLAIMED'if publish else'CHECK_ONLY_NOT_PUBLISHED',
                'raw_inputs':bundle,'raw_inputs_sha256':c.sha(c.canonical(bundle)),
                'claim_request':req if publish else None,'evidence_sha256':{n:c.sha(v)for n,v in docs.items()}}
        # Keep the same transaction locked through bounded stdout transfer. A
        # failed/partial transfer revokes this new ALLOW before releasing it.
        if output is not None:output(result)
        return result
    except BaseException:
        if publish and revoked:
            # The previous ALLOW was already durably moved away. A failed
            # UNKNOWN update still leaves IN_PROGRESS/missing, never old ALLOW.
            try:invalidate(c,directory,task,secrets.token_hex(16),'UNKNOWN')
            except BaseException:pass
        raise
    finally:
        if lock is not None:os.close(lock)
        os.close(directory)


def main():
    if os.geteuid()!=0 or os.environ.get('SUDO_USER')=='qfmain':raise SystemExit('root_operator_only')
    if len(sys.argv)!=3 or sys.argv[1]not in('--check','--publish'):raise SystemExit('fixed_check_or_publish_task_only')
    c=load_cas()
    c.need(sys.flags.isolated and sys.dont_write_bytecode,'isolated_no_bytecode_required')
    for own in (Path(__file__).absolute(),)+tuple(Path(__file__).absolute().parents):
        st=own.lstat();c.need(not stat.S_ISLNK(st.st_mode),'publisher_symlink');c.safe_stat(st,0,directory=own!=Path(__file__).absolute())
    try:run(c,sys.argv[2],sys.argv[1]=='--publish',output=lambda r:c.write_output(c.canonical(r)))
    except (c.Denied,OSError,ValueError,KeyError)as e:
        
        try:c.write_output(c.canonical({'state':'UNKNOWN_NOT_ALLOWED_TO_CLAIM','reason':str(e)if isinstance(e,c.Denied)else type(e).__name__}),fd=2)
        except (c.Denied,OSError):pass
        raise SystemExit(2)
if __name__=='__main__':main()
