import ast
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import time
import types

TOOLING = Path(__file__).resolve().parent
HERE = (TOOLING.parent/'runtime-r6').resolve(strict=True)
ROOT = Path('/opt/quant-fabric')
sha = lambda b: hashlib.sha256(b).hexdigest()
result = {'schema': 'quant-fabric/actual-r7-construction-qualification/1',
          'started_at_utc': datetime.now(timezone.utc).isoformat(),
          'pid': os.getpid(), 'python': sys.version, 'sqlite': sqlite3.sqlite_version,
          'executable': sys.executable, 'source_mutations': 0,
          'receiver_main_executed': False, 'install_executed': False,
          'production_adoption': False, 'provider_worker_calls': 0}
started = time.monotonic()
phase = 'SOURCE_VERIFICATION'
try:
    manifest = json.loads((HERE/'delivery-manifest.json').read_bytes())
    assert sha((HERE/'delivery-manifest.json').read_bytes()) == 'a8acc5c0799c5e5f3f8f5c13b27be944282178358d0e0c73c249d6e6bfc03579'
    idx = json.loads((HERE/'source-index.json').read_bytes())
    mapping = json.loads((HERE/'runtime-mapping.json').read_bytes())
    verified = {}
    for f in manifest['files']:
        rel = f['path'].split('runtime-state-adoption-r6-20261006/', 1)[1]
        p = HERE/rel
        if rel.startswith('candidate/'):
            raw = p.read_bytes()
            assert not p.is_symlink() and len(raw) == f['size_bytes'] and sha(raw) == f['sha256']
            verified[p.name] = raw
    for f in idx['six_unchanged_runtime_sources']:
        p = HERE/'fixed-external'/Path(f['runtime_target']).name
        raw = p.read_bytes()
        assert not p.is_symlink() and len(raw) == f['size_bytes'] and sha(raw) == f['sha256']
        verified[p.name] = raw
    helper = (HERE/'original-helpers'/'installer.py').read_bytes()
    assert sha(helper) == idx['original_installer_helpers']['installer_sha256']
    tree = ast.parse(helper)
    old_function = ast.literal_eval(next(n.value for n in tree.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'FUNCTION' for t in n.targets)))
    def pure_module(name, expected):
        p = (TOOLING if name == 'prepare_images.py' else HERE)/'candidate'/name
        raw = p.read_bytes(); assert sha(raw) == expected
        m = types.ModuleType('qualification_'+name[:-3]); m.__file__ = str(p)
        exec(compile(raw, str(p), 'exec'), m.__dict__)
        return m
    build = pure_module('prepare_images.py', '4323dbaf1b22b0fa1ab64316e9e6db0077f10f73bab93d705ca89adf48cbb427')
    patch = pure_module('observer_patch.py', '5eda8e009005f76c043b6569c8433b6235c969ce3963de5ebb31b4d92dec1fad')
    phase = 'ACTUAL_PRIVATE_PREIMAGE'
    baseline = idx['actual_baseline']
    paths = {'receiver':'10_scripts/hub_github_delivery.py',
             'config':'09_configs/github-delivery/receiver.json',
             'binding':'04_reports/github_delivery_receiver_install/receipt.json',
             'observer':'10_scripts/hub_cognitive_observer.py'}
    before = {}
    raws = {}
    for role, rel in paths.items():
        p = ROOT/rel; raw = p.read_bytes()
        assert not p.is_symlink() and sha(raw) == baseline[role]
        before[rel] = sha(raw); raws[role] = raw
    journal = ROOT/'04_reports/github_delivery_receiver_install'/('transaction-'+baseline['predecessor_transaction']+'.json')
    jraw = journal.read_bytes()
    assert sha(jraw) == idx['old_d86_journal_sha256'] and json.loads(jraw)['status'] == 'COMMITTED'
    binaries = []
    for entry, expected in (('/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11', build.PARENT_BINDING['sha256']),
                            (build.READER_ENTRY, build.READER_SHA)):
        p = Path(entry); binary = p.resolve(strict=True)
        assert sha(binary.read_bytes()) == expected
        binaries.append({'entry':entry,'resolved':str(binary),'sha256':expected})
    result['actual_binaries'] = binaries
    phase = 'FULL_16_TARGET_PURE_CONSTRUCTION'
    sources = {target: verified[Path(target).name] for target in build.SOURCE_PATHS}
    pins = {name: sha(raw) for name,raw in sources.items()}
    images, image_pins = build.build(ROOT, raws['config'], raws['observer'], sources, pins,
                                   observer_patcher=patch, old_function=old_function)
    assert set(images) == build.FILE_TARGETS and len(images) == 16
    assert images['10_scripts/hub_cognitive_observer.py'] == verified['hub_cognitive_observer.py']
    assert images[build.PREFIX+'/release.json'] == verified['release.json']
    new_config = json.loads(images['09_configs/github-delivery/receiver.json'])
    old_config = json.loads(raws['config'])
    assert all(new_config[k] == v for k,v in old_config.items())
    assert set(new_config)-set(old_config) == {'readonly_state','readonly_parent','readonly_launch'}
    result['private_fields_preserved'] = True
    result['private_config_exported'] = False
    result['sixteen_images'] = {p:{'bytes':len(b),'sha256':sha(b)} for p,b in images.items()}
    result['actual_preimage_hashes'] = before
    after = {rel:sha((ROOT/rel).read_bytes()) for rel in paths.values()}
    assert before == after and sha(journal.read_bytes()) == idx['old_d86_journal_sha256']
    result['protected_preimages_unchanged'] = True
    result['source_namespace_currently_exists'] = (ROOT/build.PREFIX).exists()
    result['status'] = 'ACTUAL_BINARY_AND_PRIVATE_PREIMAGE_CONSTRUCTION_PASS_NOT_ADOPTED'
    result['remaining'] = ['full real parent/child/45s/50s live chain', 'applicable independent qualification', 'production CAS install and natural state feedback', 'Hermes governance resource and new research']
except Exception as error:
    result['status'] = 'QUALIFICATION_FAILED_KEEP_BASELINE'
    result['phase'] = phase; result['error_class'] = type(error).__name__
finally:
    result['elapsed_seconds'] = time.monotonic()-started
    result['finished_at_utc'] = datetime.now(timezone.utc).isoformat()
    print(json.dumps(result, sort_keys=True))
sys.exit(0 if result['status'].endswith('PASS_NOT_ADOPTED') else 2)
