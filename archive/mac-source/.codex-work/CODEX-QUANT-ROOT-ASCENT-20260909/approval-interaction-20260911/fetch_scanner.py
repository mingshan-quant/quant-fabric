"""Acquire a release candidate only, verifying official asset digests before extraction."""
import hashlib,json,pathlib,tarfile,urllib.request
B=pathlib.Path(__file__).resolve().parent/'scanner-candidate';B.mkdir(exist_ok=True)
r=json.load(urllib.request.urlopen('https://api.github.com/repos/sheeki03/tirith/releases/latest',timeout=20))
assert not r['prerelease'] and not r['draft']
assets={a['name']:a for a in r['assets']}
name='tirith-x86_64-unknown-linux-gnu.tar.gz'
for n in ['checksums.txt',name]:
 a=assets[n];data=urllib.request.urlopen(a['browser_download_url'],timeout=60).read()
 assert 'sha256:'+hashlib.sha256(data).hexdigest()==a['digest']
 (B/n).write_bytes(data)
checks={n:h for h,n in (line.split() for line in (B/'checksums.txt').read_text().splitlines())}
assert hashlib.sha256((B/name).read_bytes()).hexdigest()==checks[name]
with tarfile.open(B/name) as tar:
 members=[m for m in tar.getmembers() if pathlib.PurePosixPath(m.name).name=='tirith' and m.isfile()]
 assert len(members)==1
 (B/'tirith').write_bytes(tar.extractfile(members[0]).read())
(B/'tirith').chmod(0o700)
receipt={'release':r['tag_name'],'release_url':r['html_url'],'published_at':r['published_at'],
 'asset':assets[name],'checksums_sha256':hashlib.sha256((B/'checksums.txt').read_bytes()).hexdigest(),
 'binary_sha256':hashlib.sha256((B/'tirith').read_bytes()).hexdigest(),'status':'STAGED_NOT_INSTALLED'}
(B/'release-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
print(json.dumps(receipt))
