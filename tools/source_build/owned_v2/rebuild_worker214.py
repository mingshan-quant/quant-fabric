"""Create-only SDK214 Source overlay/compiler inputs; no release or runtime calls."""
import argparse
import ast
import hashlib
import json
from pathlib import Path, PurePosixPath
import stat

FORWARD = 'evidence/worker214-source-forward.json'
FORWARD_PIN = {'bytes': 56354, 'sha256': 'cfc5693edc03a3a12bcad2915f14c8ef38cd38d689c422b7a22f51643f022841'}
OVERRIDES = 'tools/source_build/owned_v2/worker214/overrides/'


def need(ok, code):
    if not ok:
        raise ValueError('SDK214_Source:' + code)


def pin(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def safe(name):
    need(type(name) is str and '\\' not in name and ':' not in name and
         not PurePosixPath(name).is_absolute() and name and
         all(part not in ('', '.', '..') for part in name.split('/')), 'RELATIVE_SOURCE')
    return name


def archived_input(root,name):
    import importlib.util
    p=Path(__file__).with_name('archived_recovery_inputs_v1.py')
    spec=importlib.util.spec_from_file_location('_fixed_recovery_inputs',p)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module.read_archived(root,name)

def required_bytes(root,name):
    # Test/rebuild fixtures retain original paths and bytes. A present bad input
    # is never replaced from archive; normal make_plan still validates all pins.
    import os
    path=Path(root)/name
    return path.read_bytes()if os.path.lexists(path)else archived_input(root,name)

def checked(root, ref, cap=262144):
    path = root / safe(ref['path'])
    import os
    if not os.path.lexists(path):
        raw=archived_input(root,ref['path'])
        need(pin(raw)=={k:ref[k]for k in('bytes','sha256')},'WHOLE_SOURCE:'+ref['path'])
        return raw
    before = path.lstat()
    ident = lambda s: (s.st_dev, s.st_ino, s.st_mode, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    need(path.resolve(strict=True) == path and stat.S_ISREG(before.st_mode) and
         0 < before.st_size <= cap, 'PHYSICAL_BOUNDED_SOURCE')
    raw = path.read_bytes()
    need(ident(before) == ident(path.lstat()) and
         pin(raw) == {k: ref[k] for k in ('bytes', 'sha256')}, 'WHOLE_SOURCE:' + ref['path'])
    return raw


def unbind_qualified(raw):
    text = raw.decode()
    rows = [n for n in ast.parse(raw).body if isinstance(n, ast.Assign) and
            any(isinstance(t, ast.Name) and t.id == 'FACTS_REF' for t in n.targets)]
    need(len(rows) == 1 and isinstance(ast.literal_eval(rows[0].value), dict), 'OLD_QUALIFIED_ANCHOR')
    fragment = ast.get_source_segment(text, rows[0])
    need(text.count(fragment) == 1, 'ONE_QUALIFIED_ANCHOR')
    return text.replace(fragment, 'FACTS_REF = None', 1).encode()


def make_plan(root):
    root = Path(root).resolve(strict=True)
    f = json.loads(checked(root, dict(path=FORWARD, **FORWARD_PIN)))
    need(f['schema'] == 'qf.worker214-source-forward.v1' and f['version'] == '1.1.23.214' and
         f['archive_performs_release_build_or_adoption'] is False and
         f['actual_Root_facts_required_separately'] is True,
         'SOURCE_NOT_RELEASE')
    required = {FORWARD}
    refs = f['refs']
    raw_refs = {}
    for label, ref in refs.items():
        raw_refs[label] = checked(root, ref)
        required.add(ref['path'])
    reviewed = json.loads(raw_refs['source_review'])
    overlays = [row for row in reviewed['files']
                if PurePosixPath(row['path']).name == 'SOURCE_OVERLAY_MANIFEST.json']
    need(len(overlays) == 1 and {k: overlays[0][k] for k in ('bytes', 'sha256')} ==
         pin(raw_refs['source_overlay']), 'CURRENT_REVIEW_OVERLAY_JOIN')
    need(refs['source_overlay']['sha256'].encode() in raw_refs['union_source'] and
         refs['source_review']['sha256'].encode() in raw_refs['packager_source'] and
         pin(raw_refs['original_compiler']) == {'bytes': 6407, 'sha256':
             '99b9a17d294a1c97ccc75b7d6ebff9d3b25146de89e047a4446ab8ddb5e84fe0'},
         'CURRENT_ORIGINAL_BUILD_TOOL_PINS')
    need(pin(raw_refs['original213_inventory'])['sha256'] ==
         'cb340225066265cd286a4d2014c88a1a87dabc5a0bcd6a1bfaf7d0b081f8c720' and
         pin(raw_refs['old32facts'])['sha256'] ==
         'a2e08fd256ea2fef16d8c27e06512aaccb61b8294c74c494ea965d45d524e3aa',
         'FROZEN213_HISTORY')
    originals = {r['path']: {'bytes': r['size_bytes'], 'sha256': r['sha256']}
                 for r in json.loads(raw_refs['original213_inventory'])['files']}
    overlay, baselines = {}, {}
    for name, row in f['members'].items():
        safe(name)
        baseline = row['baseline']
        if baseline is not None:
            need(baseline['path'] == 'runtime/worker/' + name and
                 {k: baseline[k] for k in ('bytes', 'sha256')} == originals[name], 'ORIGINAL213_JOIN')
            baselines[name] = checked(root, baseline, 2097152)
            required.add(baseline['path'])
        if row['kind'] == 'one_version_literal':
            need(name == 'local_worker_client.py' and baseline is not None and
                 row['before'] == "VERSION = '1.1.23.213'" and
                 row['after'] == "VERSION = '1.1.23.214'" and row['occurrences'] == 1,
                 'EXACT_VERSION_FORWARD_ONLY')
            before, after = row['before'].encode(), row['after'].encode()
            need(baselines[name].count(before) == 1, 'VERSION_LITERAL_COUNT')
            raw = baselines[name].replace(before, after, 1)
        else:
            need(row['kind'] == 'exact_override' and row['source']['path'].startswith(OVERRIDES),
                 'VERSIONED_SOURCE_ONLY')
            raw = checked(root, row['source'])
            required.add(row['source']['path'])
        need(pin(raw) == row['result'], 'EXACT_CURRENT_SOURCE:' + name)
        if name.endswith('.py'):
            compile(raw, '<inert SDK214 Source:' + name + '>', 'exec', dont_inherit=True)
        else:
            need(name.endswith('.json'), 'CODE_OR_SOURCE_INDEX_ONLY')
            json.loads(raw)
        overlay[name] = raw
    need(len(overlay) == f['source_members'] and sum(map(len, overlay.values())) == f['source_bytes'],
         'CLOSED_CURRENT_SOURCE_OVERLAY')
    original_overlay = json.loads(raw_refs['source_overlay'])
    rows = {r['package_path']: {'bytes': r['bytes'], 'sha256': r['sha256']}
            for r in original_overlay['files']}
    need(rows == {n: pin(raw) for n, raw in overlay.items()}, 'ORIGINAL_FROZEN_OVERLAY_EXACT')
    inputs = {}
    for row in f['compiler_sources']:
        name, module = row['package_path'], row['module']
        safe(name)
        need(module and all(part.isidentifier() for part in module.split('.')), 'MODULE_NAME')
        if name in overlay:
            raw = overlay[name]
        else:
            need(row['source']['path'] == 'runtime/worker/' + name, 'REUSED_WORKER_MAPPING')
            raw = checked(root, row['source'])
            required.add(row['source']['path'])
        need(pin(raw) == row['result'], 'COMPILER_SOURCE_JOIN:' + module)
        if module == 'qf_r19_owned_cli_v2.qualified':
            raw = unbind_qualified(raw)
            need(row['compiled'] is False and pin(raw) == f['unbound_qualified'], 'UNBOUND_SOURCE_ANCHOR')
        else:
            need(row['compiled'] is True, 'COMPILED_SOURCE')
        need(module not in inputs, 'DUPLICATE_MODULE')
        inputs[module] = (raw, row['functions'])
    expected = set(json.loads(raw_refs['old32facts'])['modules']) | {'qf_r19_owned_cli_v2.daily_catalog'}
    need(len(expected) == 33 and set(inputs) == expected | {'qf_r19_owned_cli_v2.qualified'},
         'EXACT33_COMPILER_PLUS_UNBOUND_ANCHOR')
    files = {'overlay/' + name: raw for name, raw in overlay.items()}
    files.update({'compiler-inputs/bound-sources/' + n.replace('.', '/') + '.py': value[0]
                  for n, value in inputs.items()})
    files['compiler-inputs/build_owned_v2_facts.Source.py'] = raw_refs['original_compiler']
    summary = {'version': f['version'], 'Source_members': len(overlay),
               'Source_bytes': sum(map(len, overlay.values())), 'compiler_Source_inputs': 34,
               'compiled_modules_required': 33, 'business_modules_executed': False,
               'actual_Root_facts_or_release_or_runtime_acceptance': False}
    return {'files': files, 'overlay': overlay, 'compiler_sources': inputs,
            'forward': f, 'required_paths': sorted(required), 'summary': summary}


def rebuild(root, output):
    root = Path(root).resolve(strict=True)
    output = Path(output).absolute()
    need(output.parent.resolve(strict=True) == output.parent and not output.exists() and
         not output.is_symlink() and not output.is_relative_to(root), 'CREATE_ONLY_EXTERNAL_OUTPUT')
    plan = make_plan(root)
    output.mkdir(mode=0o700)
    for name, raw in plan['files'].items():
        path = output / safe(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as stream:
            stream.write(raw)
    dependency = {name: {'path': str(output / 'compiler-inputs/bound-sources' /
                                    (name.replace('.', '/') + '.py')), 'functions': functions}
                  for name, (_, functions) in plan['compiler_sources'].items()}
    with (output / 'compiler-inputs/dependency-map.json').open('x') as stream:
        json.dump(dependency, stream, sort_keys=True, indent=2)
        stream.write('\n')
    return plan['summary']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(rebuild(args.root, args.output), sort_keys=True))
