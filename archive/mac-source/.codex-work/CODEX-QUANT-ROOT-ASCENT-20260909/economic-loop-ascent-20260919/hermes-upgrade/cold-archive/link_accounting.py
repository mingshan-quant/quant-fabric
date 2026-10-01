"""Deletion-set block estimate, without locating or touching outside links."""
import json
from pathlib import Path

import control
from common import EXPECTED

B = Path(__file__).resolve().parent

CODE = r'''
import datetime,hashlib,json,os,stat,subprocess,time
from pathlib import Path
B=Path(DEST);root=Path('/opt/quant-fabric/06_services/hermes')
os.nice(19);os.sched_setaffinity(0,{max(os.sched_getaffinity(0))})
subprocess.run(['ionice','-c','3','-p',str(os.getpid())],check=True)
for name in NAMES:
 assert json.loads((B/name/'completion.json').read_text())['exit']==0
 assert not (B/name/'scratch').exists()
 assert (root/name).is_dir() and not (root/name).is_symlink()

def scan():
 entries=[];inodes={};per_source={}
 for name in NAMES:
  source=root/name;device=source.stat().st_dev
  blocks=0;seen=set();count=0
  for base,dirs,files in os.walk(source,followlinks=False):
   dirs.sort()
   paths=[Path(base)]+[Path(base)/n for n in sorted(files)]+[Path(base)/n for n in dirs if (Path(base)/n).is_symlink()]
   for path in paths:
    s=path.lstat();assert s.st_dev==device
    kind='directory' if stat.S_ISDIR(s.st_mode) else 'file' if stat.S_ISREG(s.st_mode) else 'symlink' if stat.S_ISLNK(s.st_mode) else None
    assert kind is not None
    key=(s.st_dev,s.st_ino);size=s.st_blocks*512;count+=1
    entries.append([name,str(path.relative_to(source)),s.st_dev,s.st_ino,s.st_nlink,size,s.st_size,s.st_mtime_ns,s.st_ctime_ns,kind])
    if key not in seen:blocks+=size;seen.add(key)
    if key not in inodes:
     inodes[key]={'kind':kind,'nlink':s.st_nlink,'allocated':size,'selected_links':0,'by_source':{}}
    item=inodes[key]
    assert item['kind']==kind and item['nlink']==s.st_nlink and item['allocated']==size
    item['selected_links']+=1;item['by_source'][name]=item['by_source'].get(name,0)+1
  per_source[name]={'entries':count,'independent_allocated_bytes':blocks}
  expected=json.loads((B/name/'result.json').read_text())['counters']
  assert blocks==expected['source_allocated_bytes'] and count==expected['entries']
 entries.sort()
 return inodes,per_source,hashlib.sha256(json.dumps(entries,separators=(',',':')).encode()).hexdigest()

first,per_source,fingerprint=scan()
second,per_source2,fingerprint2=scan()
assert fingerprint==fingerprint2 and per_source==per_source2 and first==second
total=sum(v['allocated'] for v in first.values())
outside_bytes=exclusive_data=directories=outside_inodes=exclusive_inodes=cross_source_inodes=cross_source_bytes=0
outside_link_refs=0
for item in first.values():
 if len(item['by_source'])>1:
  cross_source_inodes+=1;cross_source_bytes+=item['allocated']
 if item['kind']=='directory':
  assert item['selected_links']==1
  directories+=item['allocated'];continue
 assert item['nlink']>=item['selected_links']
 outside=item['nlink']-item['selected_links']
 if outside:
  outside_bytes+=item['allocated'];outside_inodes+=1;outside_link_refs+=outside
 else:
  exclusive_data+=item['allocated'];exclusive_inodes+=1
exclusive=exclusive_data+directories
assert total==exclusive+outside_bytes
archives={}
for name in NAMES:
 p=B/name/'release.tar.gz'
 receipt=json.loads((B/name/'archive.json').read_text())
 assert p.stat().st_size==receipt['bytes'] and p.stat().st_blocks*512==receipt['allocated_bytes']
 archives[name]={'logical_bytes':p.stat().st_size,'allocated_bytes':p.stat().st_blocks*512,'sha256':receipt['sha256']}
 # Removing this release alone does not free links owned by the other selected release.
 alone=sum(v['allocated'] for v in first.values() if name in v['by_source'] and
           (v['kind']=='directory' or v['nlink']==v['by_source'][name]))
 per_source[name]['exclusive_freeable_if_alone_bytes']=alone
 per_source[name]['outside_retained_if_alone_bytes']=per_source[name]['independent_allocated_bytes']-alone
 per_source[name]['archive_allocated_bytes']=archives[name]['allocated_bytes']
 per_source[name]['prospective_alone_net_vs_archive_bytes']=alone-archives[name]['allocated_bytes']
archive_bytes=sum(v['allocated_bytes'] for v in archives.values())
retained=int(subprocess.check_output(['du','-sxB1',str(B)],text=True).split()[0])
fs=os.statvfs(B);free=fs.f_bavail*fs.f_frsize
initial=json.loads((B/NAMES[0]/'admission.json').read_text())['free_bytes']
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'scope':'Two original release trees only; no outside-link search or production DB access',
 'deletion_set':NAMES,'source_metadata_two_pass_stable':True,'source_inode_metadata_sha256':fingerprint,
 'selected_entries':sum(v['entries'] for v in per_source.values()),'selected_unique_inodes':len(first),
 'source_independent_du_sum':sum(v['independent_allocated_bytes'] for v in per_source.values()),
 'deletion_set_unique_allocated_bytes':total,'inodes_shared_across_selected_sources':cross_source_inodes,
 'blocks_shared_across_selected_sources_bytes':cross_source_bytes,
 'outside_link_retained_inodes':outside_inodes,'outside_link_refs':outside_link_refs,
 'outside_link_retained_bytes_EXCLUDED_from_reclaim':outside_bytes,
 'exclusive_nondirectory_inodes':exclusive_inodes,'exclusive_nondirectory_bytes':exclusive_data,
 'directory_allocated_bytes':directories,'estimated_exclusive_freeable_upper_bytes':exclusive,
 'retained_archives_allocated_bytes':archive_bytes,'prospective_net_vs_archives_bytes':exclusive-archive_bytes,
 'own_retained_bytes_at_measurement_before_final_seal':retained,
 'prospective_net_vs_current_all_retained_bytes':exclusive-retained,
 'actual_source_deletion_bytes':0,'actual_current_own_added_allocation_bytes':retained,
 'observed_filesystem_free_change_since_first_admission':free-initial,'available_bytes':free,
 'free_delta_caveat':'Filesystem delta includes concurrent live writers; own du is measured separately',
 'reclaim_estimate_caveat':'Upper estimate only after authorized removal; future links/open handles/filesystem overhead can retain more blocks',
 'per_source':per_source,'archives':archives,
 'deletion_recommendation':'NONE; main acceptance and custody adoption required, and economics must be weighed',
 'negative_archive_economics':exclusive<=archive_bytes}
print(json.dumps(out))
'''

result = control.context.run('DEST=' + repr(control.REMOTE) + '\nNAMES=' + repr(list(EXPECTED)) + '\n' + CODE, 120)
(B / 'link-accounting.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result, indent=2))
