"""Copy exact tagged Source bytes into the original union helper's manifest layout."""
import argparse
import importlib.util
import json
from pathlib import Path


def stage(source_root, output):
    root = Path(source_root).resolve(strict=True)
    spec = importlib.util.spec_from_file_location('_tagged_SDK214_Source',
        root / 'tools/source_build/owned_v2/rebuild_worker214.py')
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    plan = b.make_plan(root)
    ref = plan['forward']['refs']['source_overlay']
    raw = b.checked(root, ref)
    manifest = json.loads(raw)
    output = Path(output).absolute()
    b.need(output.parent.resolve(strict=True) == output.parent and not output.exists() and
           not output.is_symlink() and not output.is_relative_to(root), 'CREATE_ONLY_LAYOUT_OUTPUT')
    files = {'SOURCE_OVERLAY_MANIFEST.json': raw}
    for row in manifest['files']:
        name = b.safe(row['path'])
        b.need(name not in files, 'UNIQUE_ORIGINAL_LAYOUT_PATH')
        data = plan['overlay'][row['package_path']]
        b.need(b.pin(data) == {k: row[k] for k in ('bytes', 'sha256')}, 'EXACT_ORIGINAL_LAYOUT_SOURCE')
        files[name] = data
    b.need(len(files) == 15, 'FOURTEEN_SOURCE_PLUS_ORIGINAL_MANIFEST')
    output.mkdir(mode=0o700)
    for name, data in files.items():
        target = output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as stream:
            stream.write(data)
    return {'source_files': 14, 'layout_files': 15, 'Source_bytes_changed': 0,
            'runtime_or_Root_or_release_action': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(stage(args.source_root, args.output), sort_keys=True))
