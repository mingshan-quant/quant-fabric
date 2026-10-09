#!/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11
"""Exact two-generation dispatcher, no installation or repair fallback."""
import hashlib,json,os,subprocess,sys
from pathlib import Path
B=Path(__file__).resolve().parent
POINTER=Path('/opt/quant-fabric/06_services/hermes/hermes-agent')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def select(pointer=POINTER,pins=None):
    pins=pins if pins is not None else json.loads((B/'hermes-generation-bindings.json').read_text())
    if not pointer.is_symlink():raise RuntimeError('STABLE_POINTER_NOT_SYMLINK')
    root=pointer.resolve(strict=True)
    matches=[(v,r) for v,r in pins['generations'].items() if Path(r['source'])==root]
    if len(matches)!=1:raise RuntimeError('UNREVIEWED_GENERATION')
    version,row=matches[0];identity=row['identity']
    if identity['kind']=='git-head':
        commit=subprocess.check_output(['/usr/bin/git','-C',str(root),'rev-parse','HEAD'],env={'PATH':'/usr/bin:/bin'},text=True,timeout=10).strip()
        if commit!=identity['commit']:raise RuntimeError('GIT_GENERATION_DRIFT')
    elif identity['kind']=='install-stamp':
        stamp=Path(identity['path'])
        if stamp!=root/'install-stamp.json' or sha(stamp)!=identity['sha256'] or json.loads(stamp.read_text())['commit']!=identity['commit']:raise RuntimeError('STAMP_GENERATION_DRIFT')
    else:raise RuntimeError('UNSUPPORTED_DISTRIBUTION_IDENTITY')
    launcher=Path(row['launcher'])
    if not launcher.is_relative_to(root) or sha(launcher)!=row['launcher_sha256']:raise RuntimeError('LAUNCHER_DRIFT')
    if sha(root/'gateway/platforms/qqbot/adapter.py')!=row['qq_adapter_sha256']:raise RuntimeError('QQ_ADAPTER_DRIFT')
    return version,row
def main():
    version,row=select()
    if sys.argv[1:]==['--verify-selection']:
        print(json.dumps({'version':version,'source':row['source'],'commit':row['identity']['commit'],'launcher':row['launcher']}));return
    env=dict(os.environ);env.setdefault('HERMES_HOME','/opt/quant-fabric/09_configs/hermes')
    os.execve(row['launcher'],[row['launcher'],*sys.argv[1:]],env)
if __name__=='__main__':main()
