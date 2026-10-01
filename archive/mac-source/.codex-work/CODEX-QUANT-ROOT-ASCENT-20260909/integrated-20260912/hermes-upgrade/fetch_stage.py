"""Pinned official archive plus real shallow commit metadata; stage writes only."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
import urllib.request
from inspect_hub import identity

BASE=Path(__file__).resolve().parent
COMMIT='939e45c91d751fadd94dcd1b873ac3cb44846213'
def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'QuantFabric-stable-upgrade'}),timeout=90) as r:
        return json.load(r)

if __name__=='__main__':
    identity(); os.umask(0o077)
    assert str(BASE)=='/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/integrated-20260912/hermes-upgrade'
    release=fetch('https://api.github.com/repos/NousResearch/hermes-agent/releases/latest')
    assert release['tag_name']=='v2026.9.11' and not release['prerelease'] and not release['draft']
    commit=fetch('https://api.github.com/repos/NousResearch/hermes-agent/commits/v2026.9.11')
    assert commit['sha']==COMMIT
    archive=BASE/'source.tar.gz'
    assert not archive.exists()
    url='https://codeload.github.com/NousResearch/hermes-agent/tar.gz/'+COMMIT
    subprocess.run(['curl','--fail','--location','--silent','--show-error','--max-time','180','-o',str(archive),url],check=True)
    source=BASE/'candidate'
    assert not source.exists()
    source.mkdir()
    with tarfile.open(archive) as tf:
        total=0
        for m in tf.getmembers():
            parts=Path(m.name).parts
            assert parts[0]=='hermes-agent-'+COMMIT and '..' not in parts
            total+=m.size
            assert total<400_000_000
            if len(parts)==1:continue
            target=source.joinpath(*parts[1:])
            if m.isdir():target.mkdir(parents=True,exist_ok=True)
            elif m.isfile():
                target.parent.mkdir(parents=True,exist_ok=True)
                with tf.extractfile(m) as inp, target.open('xb') as out:
                    while b:=inp.read(1024*1024):out.write(b)
                target.chmod(m.mode & 0o777)
            else:raise RuntimeError('Unexpected non-regular source member: '+m.name)
    env=dict(os.environ,GIT_TERMINAL_PROMPT='0',GIT_CONFIG_NOSYSTEM='1')
    def git(*a):return subprocess.check_output(['git','-C',str(source),*a],text=True,env=env,timeout=120).strip()
    git('init','-q','--initial-branch=codex/hermes-v0.21.2-pinned')
    git('remote','add','origin','https://github.com/NousResearch/hermes-agent.git')
    git('-c','fetch.parallel=1','fetch','--depth=1','--filter=blob:none','--no-tags','origin',COMMIT)
    assert git('rev-parse','FETCH_HEAD')==COMMIT
    git('update-ref','--no-deref','HEAD',COMMIT);git('read-tree','HEAD')
    assert not git('status','--porcelain=v1')
    files={n:hashlib.sha256((source/n).read_bytes()).hexdigest() for n in git('ls-files','-z').split('\0') if n}
    (BASE/'provenance.json').write_text(json.dumps(dict(utc=datetime.now(timezone.utc).isoformat(),release=release,
        commit=COMMIT,archive_url=url,archive_sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),source_files=files),indent=2)+'\n')
    print(json.dumps(dict(commit=COMMIT,files=len(files),source_bytes=total,source_status='official_git_tree_clean')))
