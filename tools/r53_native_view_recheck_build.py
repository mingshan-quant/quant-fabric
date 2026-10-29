"""Offline deterministic builder, no Root/SSH/service use and no secrets."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parents[1]
SPEC = HERE / 'docs/RELEASES/r53-native-view-recheck-spec.json'
RUNTIME = HERE / 'tools/r53_native_view_recheck.py'


def c(v):
    return json.dumps(v, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def pin(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def assets(spec):
    """Metadata is deliberately not a whole-HEAD deployment claim."""
    manifest = c({'schema_version': 1, 'release_kind': 'R53_ACTUAL27_ONE_FILE_CONTROLLER_FORWARD',
                  'target_source_commit_label': spec['release_label'], 'whole_HEAD_claimed': False,
                  'files': spec['candidate_files'], 'changed_from_actual27': ['executor/account_native_root.py'],
                  'fixed_view_recheck_commit': spec['fix_commit'],
                  'actual27_origin_receipt_sha256': spec['mixed_origin_receipt_sha256'],
                  'original_controller_manifest': spec['old_manifest'],
                  'original_execution_manifest': spec['execution_manifest']}) + b'\n'
    custody = c({'schema': 'qf.r53.controller-forward-custody.v1',
                 'manifest': pin(manifest), 'label': spec['release_label'],
                 'actual_old_source_preserved': True, 'bot_source_changed': False,
                 'whole_HEAD_claimed': False, 'installed_or_runtime_health_asserted': False}) + b'\n'
    sources = [(spec['old_controller_release'], spec['old_manifest'], spec['old_custody']),
               (spec['execution_release'], spec['execution_manifest'], spec['execution_custody']),
               (spec['new_release'], pin(manifest), pin(custody))]
    # Only fixed hash-checked sources. It does not run any intake constructor.
    wrapper = '''from pathlib import Path
import hashlib,json,os,stat
SOURCES = %r
MEMBERS = %r
CONFIG_PIN = %r
NEW = %r
def need(ok, why):
 if not ok: raise RuntimeError(why)
def read(p, pin):
 p=Path(p);need(p.resolve(strict=True)==p,'parent_physical_source')
 fd=os.open(str(p),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
 try:
  s=os.fstat(fd);need(stat.S_ISREG(s.st_mode) and s.st_uid==0 and s.st_nlink==1 and not s.st_mode&0o022 and s.st_size==pin['bytes'] and s.st_size<=100000,'parent_source_identity')
  raw=b''
  while len(raw)<=pin['bytes']:
   b=os.read(fd,min(65536,pin['bytes']+1-len(raw)))
   if not b:break
   raw+=b
  identity=lambda x:(x.st_dev,x.st_ino,x.st_mode,x.st_uid,x.st_gid,x.st_nlink,x.st_size,x.st_mtime_ns,x.st_ctime_ns)
  need(identity(s)==identity(os.fstat(fd))==identity(p.lstat()) and len(raw)==pin['bytes'] and hashlib.sha256(raw).hexdigest()==pin['sha256'],'parent_source_changed')
  return raw
 finally:os.close(fd)
for root,mp,cp in SOURCES:
 root=Path(root);m=json.loads(read(root/'SOURCE_MANIFEST.json',mp));read(root/'SOURCE_CUSTODY_RECEIPT.json',cp)
 need(set(m['files'])==set(MEMBERS),'parent_exact27')
 for name,p in m['files'].items():read(root/name,p)
read('/opt/quant-fabric/09_configs/research_executor_v1/native_runtime.json',CONFIG_PIN)
os.execve('/opt/quant-fabric/06_services/freqtrade/venv/bin/python',['/opt/quant-fabric/06_services/freqtrade/venv/bin/python','-B','-m','executor.freqtrade_native_supervisor','--supervise-fixed'],{'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','PYTHONDONTWRITEBYTECODE':'1','PYTHONPATH':NEW})
''' % (sources, sorted(spec['candidate_files']),
       {k: spec['config'][k] for k in ('bytes', 'sha256')}, spec['new_release'])
    raw = wrapper.encode()
    compile(raw, 'fixed-parent-candidate', 'exec')
    return {'SOURCE_MANIFEST.json': manifest, 'SOURCE_CUSTODY_RECEIPT.json': custody, 'PARENT.py': raw}


def metadata(spec):
    result = {name: pin(raw) for name, raw in assets(spec).items()}
    result.update(spec['candidate_files'])
    return c({'files': result}) + b'\n'


def verify_sources(source, spec):
    source = Path(source)
    actual = {str(x.relative_to(source)) for x in source.rglob('*') if not x.is_dir()}
    if actual != set(spec['candidate_files']):
        raise ValueError('candidate27_extra_or_missing')
    values = {}
    for rel, expected in spec['candidate_files'].items():
        p = source / rel
        if p.is_symlink() or not p.is_file() or p.resolve() != p:
            raise ValueError('candidate27_not_physical')
        raw = p.read_bytes()
        if pin(raw) != expected:
            raise ValueError('candidate27_hash_changed')
        values[rel] = raw
    return values


def build(source, output):
    spec_raw = SPEC.read_bytes()
    spec = json.loads(spec_raw)
    sp = importlib.util.spec_from_file_location('fixed_forward_runtime', RUNTIME)
    runtime = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(runtime)
    if pin(spec_raw)['sha256'] != runtime.SPEC_SHA256 or pin(metadata(spec))['sha256'] != runtime.DELIVERY_SHA256:
        raise ValueError('reviewed_spec_or_delivery_not_pinned')
    values = verify_sources(source, spec)
    values.update(assets(spec))
    output = Path(output)
    output.mkdir(mode=0o700)  # Refuse every existing output, including a prior incomplete build.
    def write(rel, raw):
        p = output / rel
        p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, 'wb', closefd=False) as stream:
                stream.write(raw);stream.flush();os.fsync(stream.fileno())
        finally:
            os.close(fd)
        if p.read_bytes() != raw:
            raise ValueError('build_readback_changed')
    write('SPEC.json', spec_raw)
    write('DELIVERY.json', metadata(spec))
    write('controller.py', RUNTIME.read_bytes())
    write('operation.lock', b'\n')
    for rel, raw in values.items():
        write('payload/' + rel, raw)
    receipt = {'scope': 'OFFLINE_FIXED_DELIVERY_ONLY_NOT_INSTALLED',
               'files': {str(x.relative_to(output)): pin(x.read_bytes()) for x in output.rglob('*') if x.is_file()},
               'source27': 27, 'changed_actual27': ['executor/account_native_root.py'],
               'Root_or_network_actions': False, 'runtime_health_asserted': False}
    write('BUILD_RECEIPT.json', c(receipt) + b'\n')
    return receipt


if __name__ == '__main__':
    if len(sys.argv) != 4 or sys.argv[1] != '--build':
        raise SystemExit('fixed usage: --build candidate27 new-local-output')
    print(json.dumps(build(sys.argv[2], sys.argv[3]), sort_keys=True))
