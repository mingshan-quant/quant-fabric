"""Seven immutable recovery inputs only; no network or fallback to moving sources."""
from pathlib import Path
import subprocess,hashlib,os,stat
COMMIT='953039b6d9741f0029e42eed7b3328ba97aabf25'
TAG='archive-20261025'
PINS={'evidence/native12-c298-source-forward.json': {'bytes': 6868, 'sha256': '740268756689b18189363417e506070ca04bb1790b4026f53ea8dc94320118ea'}, 'evidence/native12/owners.original.json': {'bytes': 345, 'sha256': 'e8a77625f2f9e4e5aa9bbac32c24e2b2b3722d4caa0191a96a0ee3394b1ad66e'}, 'evidence/native12/publication.original.json': {'bytes': 1566, 'sha256': 'c7e72795359eb5b6b5ea1850ab85d2fce712a53d0809856ca8549fb92e9c9b72'}, 'evidence/worker213-source-inventory.original.json': {'bytes': 72364, 'sha256': 'cb340225066265cd286a4d2014c88a1a87dabc5a0bcd6a1bfaf7d0b081f8c720'}, 'evidence/worker214-source-forward.json': {'bytes': 56354, 'sha256': 'cfc5693edc03a3a12bcad2915f14c8ef38cd38d689c422b7a22f51643f022841'}, 'evidence/worker214/source-overlay.original.json': {'bytes': 6684, 'sha256': '9e3a8b1818ec725e81b6659654aa529f8f642eac23b3e7920df8e9ae8e6f7543'}, 'evidence/worker214/source-review.original.json': {'bytes': 5513, 'sha256': '67c6ce46f29558a083fbfb8689e350c03a2c3f5b34530418abbcafca22e5fe8d'}}
def read_archived(root,name):
 if name not in PINS:raise ValueError('ARCHIVED_RECOVERY_PATH_NOT_ALLOWED')
 root=Path(root).resolve(strict=True);path=root/name
 if any(p.is_symlink()for p in(path,*path.parents)):raise ValueError('ARCHIVED_RECOVERY_SYMLINK')
 if os.path.lexists(path):raise ValueError('ARCHIVED_RECOVERY_PRESENT_SOURCE_NOT_BYPASSED')
 def git(*args):return subprocess.check_output(['git','-C',str(root),'--no-replace-objects',*args],stderr=subprocess.PIPE,timeout=10,env={'PATH':os.environ.get('PATH','/usr/bin:/bin'),'LANG':'C.UTF-8'})
 if git('rev-parse','refs/tags/'+TAG+'^{commit}').strip().decode()!=COMMIT:raise ValueError('ARCHIVED_RECOVERY_TAG_MISMATCH')
 row=git('ls-tree','-z',COMMIT,'--',name).split(b'\0')
 if len(row)!=2 or not row[0].startswith((b'100644 blob ',b'100755 blob ')):raise ValueError('ARCHIVED_RECOVERY_REGULAR_BLOB')
 size=int(git('cat-file','-s',COMMIT+':'+name));expected=PINS[name]
 if size!=expected['bytes']or not 0<size<=262144:raise ValueError('ARCHIVED_RECOVERY_BYTE_BOUND')
 raw=git('show',COMMIT+':'+name)
 if len(raw)!=size or hashlib.sha256(raw).hexdigest()!=expected['sha256']:raise ValueError('ARCHIVED_RECOVERY_WHOLE_HASH')
 return raw
