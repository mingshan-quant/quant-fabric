"""Only dedicated new220 unit v1 leaves. No global controller/boot/swapoff changes."""
import errno
import os
from pathlib import Path
import stat

MEMORY_MAX=1073741824
PIDS_MAX=96

class MemswNodeAbsent(Exception):
    """Only ENOENT from opening the verified own memsw control node."""

def need(ok,code):
    if not ok:raise ValueError(code)

def memberships(text,action):
    wanted={'memory','cpu','pids'};result={}
    unit='qf-hermes220-'+action+'-v1-r3.service'
    for row in text.splitlines():
        hierarchy,controllers,path=row.split(':',2)
        need(not (hierarchy=='0' and controllers==''),'cgroup_v2_not_this_reviewed_v1_scheme')
        for controller in controllers.split(','):
            if controller not in wanted:continue
            need(controller not in result,'duplicate_v1_controller')
            need(path.startswith('/') and '..' not in Path(path).parts and path.endswith('/'+unit),
                 'dedicated_owned_v1_unit_required:'+controller)
            result[controller]=path
    need(set(result)==wanted,'actual_v1_memory_cpu_pids_memberships_required')
    return result

def mount_bindings(text,members):
    result={};mounts=[];ids=set()
    for row in text.splitlines():
        left,right=row.split(' - ',1);fields=left.split();post=right.split()
        need(len(fields)>=6 and len(post)>=3,'complete_mountinfo_required')
        mount_id=int(fields[0]);major,minor=map(int,fields[2].split(':'))
        need(mount_id not in ids,'duplicate_mount_id');ids.add(mount_id)
        root,mount=fields[3],fields[4]
        need(mount.startswith('/') and '\\' not in mount and '..' not in Path(mount).parts,
             'plain_mountinfo_path_required')
        mounts.append((mount_id,Path(mount),post[0],os.makedev(major,minor)))
        if post[0]!='cgroup':continue
        for controller in members:
            if controller not in post[2].split(','):continue
            need(root=='/' and mount.startswith('/sys/fs/cgroup/') and '\\' not in mount and '..' not in Path(mount).parts,
                 'plain_standard_v1_controller_mount_required')
            need(controller not in result,'ambiguous_v1_controller_mount')
            result[controller]={'path':Path(mount)/members[controller].lstrip('/'),
                                'mount':Path(mount),'mount_id':mount_id,'device':os.makedev(major,minor)}
    need(set(result)==set(members),'v1_controller_mount_binding_missing')
    for binding in result.values():
        base,leaf=binding['mount'],binding['path']
        for ident,mount,kind,device in mounts:
            if ident==binding['mount_id']:continue
            need(not (mount==base or (base in mount.parents and
                 (mount==leaf or mount in leaf.parents or leaf in mount.parents))),
                 'shadowed_or_ambiguous_cgroup_mount')
    return result

def mount_paths(text,members):
    return {key:value['path'] for key,value in mount_bindings(text,members).items()}

def fd_identity(fd,binding,directory=False):
    item=os.fstat(fd)
    raw=Path('/proc/self/fdinfo/'+str(fd)).read_text()
    ids=[int(line.split(':',1)[1]) for line in raw.splitlines() if line.startswith('mnt_id:')]
    need(ids==[binding['mount_id']] and item.st_dev==binding['device'],
         'opened_fd_not_verified_cgroup_mount')
    need(item.st_uid==0 and (stat.S_ISDIR(item.st_mode) if directory else stat.S_ISREG(item.st_mode)),
         'kernel_owned_cgroup_node_required')
    return (item.st_dev,item.st_ino,ids[0])

def open_directory(path):
    need(path.is_absolute() and '..' not in path.parts,'absolute_plain_cgroup_leaf_required')
    fd=os.open('/',os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        for part in path.parts[1:]:
            child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
            os.close(fd);fd=child
        return fd
    except BaseException:
        os.close(fd);raise

def caps_v1(paths,reader,set_memsw):
    memory=int(reader(paths['memory']/'memory.limit_in_bytes'))
    quota=int(reader(paths['cpu']/'cpu.cfs_quota_us'));period=int(reader(paths['cpu']/'cpu.cfs_period_us'))
    pids=reader(paths['pids']/'pids.max').strip()
    need(0<memory<=MEMORY_MAX,'finite_v1_memory_limit_1GiB_required')
    need(0<quota and 0<period and quota<=period//2,'finite_v1_CPU_quota50percent_required')
    need(pids!='max' and 0<int(pids)<=PIDS_MAX,'finite_v1_pids96_required')
    result={'scheme':'CGROUP_V1_OWN_UNIT','memory_limit_in_bytes':memory,'cpu_quota_us':quota,'cpu_period_us':period,
            'pids_max':int(pids),'leaf_paths':{k:str(v) for k,v in paths.items()},'swap_zero_claim':False}
    try:old=int(reader(paths['memory']/'memory.memsw.limit_in_bytes'))
    except MemswNodeAbsent as exc:
        need(exc.args==(str(paths['memory']/'memory.memsw.limit_in_bytes'),),
             'exact_own_memsw_absence_required')
        swappiness=reader(paths['memory']/'memory.swappiness').strip()
        need(swappiness=='0','v1_missing_memsw_requires_observed_own_swappiness0_policy')
        result.update(swap_policy='EXPLICIT_MEMORY_ONLY_MEMSW_UNAVAILABLE_NOT_SWAP0',
                      memory_memsw_limit_in_bytes=None,memory_swappiness=0,
                      meaning='Resident-memory/CFS/pids hard caps only; no per-unit swap cap or zero-swap proof. Global LRU may still swap.')
    else:
        need(old>=memory,'v1_memsw_cannot_be_below_memory_limit')
        if old>MEMORY_MAX:set_memsw(paths['memory'],MEMORY_MAX)
        actual=int(reader(paths['memory']/'memory.memsw.limit_in_bytes'))
        need(memory<=actual<=MEMORY_MAX,'actual_v1_memsw_readback_not_bounded')
        result.update(swap_policy='COMBINED_MEMORY_PLUS_SWAP_CAPPED_NOT_SWAP0',
                      memory_memsw_limit_before=old,memory_memsw_limit_in_bytes=actual,
                      meaning='Combined charged memory+swap <=1GiB. This is NOT a standalone zero-swap control.')
    return result

def own_caps(action):
    need(action in {'build','probe'},'candidate_action_required')
    before=memberships(Path('/proc/self/cgroup').read_text(),action)
    mountinfo=Path('/proc/self/mountinfo').read_text()
    bindings=mount_bindings(mountinfo,before)
    paths={key:value['path'] for key,value in bindings.items()}
    parents={};leaf_ids={};node_ids={}
    def unchanged():
        need(memberships(Path('/proc/self/cgroup').read_text(),action)==before,
             'own_v1_membership_changed')
        need(Path('/proc/self/mountinfo').read_text()==mountinfo,'own_v1_mount_topology_changed')
    def control(path,flags):
        unchanged()
        key=next((k for k,v in paths.items() if path.parent==v),None)
        need(key is not None and path.name in {
             'memory.limit_in_bytes','cpu.cfs_quota_us','cpu.cfs_period_us','pids.max',
             'memory.memsw.limit_in_bytes','memory.swappiness'},'only_owned_controls_required')
        binding=bindings[key]
        current=open_directory(path.parent)
        try:need(fd_identity(current,binding,True)==leaf_ids[key],'own_leaf_path_identity_changed')
        finally:os.close(current)
        need(fd_identity(parents[key],binding,True)==leaf_ids[key],'own_leaf_fd_identity_changed')
        try:
            node=os.open(path.name,flags|os.O_NOFOLLOW,dir_fd=parents[key])
        except FileNotFoundError as exc:
            if not (exc.errno==errno.ENOENT and key=='memory' and
                    path.name=='memory.memsw.limit_in_bytes' and flags==os.O_RDONLY):
                raise
            unchanged()
            raise MemswNodeAbsent(str(path)) from exc
        try:
            identity=fd_identity(node,binding)
            need(path not in node_ids or node_ids[path]==identity,'own_control_identity_changed')
            node_ids[path]=identity
            unchanged()
            return node
        except BaseException:os.close(node);raise
    def reader(path):
        fd=control(path,os.O_RDONLY)
        try:
            raw=os.read(fd,4097);need(len(raw)<=4096,'small_cgroup_control_read_required')
            unchanged()
            return raw.decode().strip()
        finally:os.close(fd)
    def set_own_memsw(directory,value):
        need(directory==paths['memory'],'only_own_memory_leaf_may_be_written')
        node=control(directory/'memory.memsw.limit_in_bytes',os.O_WRONLY)
        try:
            unchanged()
            data=(str(value)+'\n').encode()
            need(os.write(node,data)==len(data),'owned_memsw_write_incomplete')
            unchanged()
        finally:os.close(node)
    try:
        for key,binding in bindings.items():
            parents[key]=open_directory(binding['path'])
            leaf_ids[key]=fd_identity(parents[key],binding,True)
        result=caps_v1(paths,reader,set_own_memsw)
        unchanged()
        result['opened_kernel_bindings']={key:{'mount_id':value[2],'device':value[0],'inode':value[1],
                                              'fstype':'cgroup'} for key,value in leaf_ids.items()}
    finally:
        for fd in parents.values():os.close(fd)
    meminfo={line.split(':',1)[0]:int(line.split()[1])*1024 for line in Path('/proc/meminfo').read_text().splitlines()
             if line.startswith(('SwapTotal:','SwapFree:'))}
    result.update(host_swap_observation=meminfo,global_cgroup_or_swap_changed=False,per_unit_memsw_effect_only=True)
    return result
