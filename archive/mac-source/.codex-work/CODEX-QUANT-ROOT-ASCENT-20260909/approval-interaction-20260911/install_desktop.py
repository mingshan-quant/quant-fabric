"""Replace only the existing desktop symlink; never opens Terminal or starts a review."""
import datetime,hashlib,json,os,subprocess
from pathlib import Path
B=Path(__file__).resolve().parent
link=Path.home()/'Desktop/Hub-Hermes-验收入口.command'
old=B.parent/'approval-visible-20260911-061405/Open_Hub_Hermes.command'
new=B/'Open_Hub_Hermes_R1.command'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert link.is_symlink() and link.resolve()==old.resolve(),'DESKTOP_TARGET_CHANGED'
assert sha(new)=='066be73cd3467e7b688b26254305b64c29e0778c92147d8c3f185eae07dcfb06'
subprocess.run(['zsh','-n',str(new)],check=True)
record={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'path':str(link),'before_target':os.readlink(link),'before_sha256':sha(old),
 'after_target':str(new),'after_sha256':sha(new),'terminal_opened':False,'native_review_started':False,
 'rollback':'Restore before_target symlink only if current target still equals after_target. Previous launcher remains stopped and must not revive its attempt.'}
with (B/'desktop-install-preimage.json').open('x') as f:json.dump(record,f,indent=2)
new.chmod(0o700)
temporary=link.with_name(link.name+'.next')
assert not temporary.exists() and not temporary.is_symlink()
temporary.symlink_to(new);os.replace(temporary,link)
assert link.resolve()==new
record['readback_sha256']=sha(link)
with (B/'desktop-install-receipt.json').open('x') as f:json.dump(record,f,indent=2)
print(json.dumps(record,ensure_ascii=False))
