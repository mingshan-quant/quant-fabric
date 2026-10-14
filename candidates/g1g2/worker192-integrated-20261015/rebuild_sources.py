"""Reconstruct the exact inspected source tree; never install or execute it."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import stat
import zipfile

HERE = Path(__file__).resolve().parent
BASE_ZIP = 'd3debc17e6cfbbfb49ce1fa8379137e6fd320e053e795742ef8737b9d7bfae6f'
BASE_MANIFEST = '81791df5d0329b4c46c9eb70b0e1e965e9e4b9232e4da6ac4cc67c407b96140f'
FINAL_MANIFEST = 'c586d3bb67d94a9c387e3149eda8026a6444e4aaf23d8aa01f29754b7342367c'
LIMIT = 16 * 1024 * 1024


def need(ok, code):
    if not ok:
        raise ValueError(code)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path, limit):
    before = path.lstat()
    need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
         and before.st_size <= limit, 'plain_bounded_input')
    raw = path.read_bytes()
    after = path.lstat()
    shape = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    need(shape(before) == shape(after) and len(raw) == before.st_size, 'input_changed')
    return raw


def inventory(raw):
    value = json.loads(raw)
    rows = value['files']
    names = [row['path'] for row in rows]
    need(len(names) == len(set(names)) == len({s.casefold() for s in names}),
         'unique_inventory')
    for name in names:
        p = PurePosixPath(name)
        need(name and not p.is_absolute() and '\\' not in name and ':' not in name
             and p.as_posix() == name and '..' not in p.parts and '.' not in p.parts,
             'plain_relative_member')
    return {row['path']: row for row in rows}


def reconstruct(base_zip, output):
    old_raw = read(HERE / 'BASE190_MANIFEST.json', 1024 * 1024)
    new_raw = read(HERE / 'ADOPTED_MANIFEST.json', 1024 * 1024)
    need(sha(old_raw) == BASE_MANIFEST and sha(new_raw) == FINAL_MANIFEST,
         'fixed_manifest_identity')
    old, new = inventory(old_raw), inventory(new_raw)
    blob = read(base_zip, 8 * 1024 * 1024)
    need(sha(blob) == BASE_ZIP, 'fixed_base_archive')
    need(not os.path.lexists(output) and output.parent.resolve() == output.parent,
         'new_physical_output_only')
    delta = {name for name, row in new.items()
             if name not in old or row['sha256'] != old[name]['sha256']}
    index = json.loads(read(HERE / 'SOURCE_INDEX.json', 1024 * 1024))
    indexed = {r['path'][7:]: r for r in index['members']
               if r['path'].startswith('source/')}
    need(set(indexed) == delta and set(old) <= set(new), 'exact_delta_no_deletions')
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        need(len(archive.namelist()) == len(old)
             and set(archive.namelist()) == set(old), 'exact_old_archive_inventory')
        need(sum(i.file_size for i in archive.infolist()) <= LIMIT,
             'bounded_old_expansion')
        files = {}
        for name, row in old.items():
            info = archive.getinfo(name)
            need(not info.is_dir() and not stat.S_ISLNK(info.external_attr >> 16)
                 and info.file_size <= 1024 * 1024, 'bounded_regular_archive_member')
            raw = archive.read(name)
            need(len(raw) == row['size_bytes'] and sha(raw) == row['sha256'],
                 'old_member_identity')
            files[name] = raw
    for name in sorted(delta):
        raw = read(HERE / 'source' / name, 1024 * 1024)
        need(sha(raw) == indexed[name]['sha256']
             and len(raw) == indexed[name]['bytes'], 'delta_identity')
        files[name] = raw
    need(set(files) == set(new) and sum(map(len, files.values())) <= LIMIT,
         'bounded_exact_final_inventory')
    for name, raw in files.items():
        need(len(raw) == new[name]['size_bytes'] and sha(raw) == new[name]['sha256'],
             'final_member_identity')
    output.mkdir(mode=0o700)
    for name, raw in sorted(files.items()):
        target = output.joinpath(*PurePosixPath(name).parts)
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with target.open('xb') as stream:
            stream.write(raw)
    return dict(source_only=True, files=len(files), changed_files=len(delta),
                source_hash=sha(files['local_worker_client.py']),
                manifest_sha256=FINAL_MANIFEST, installed=False,
                archive_byte_reproduction_claimed=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-zip', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(reconstruct(args.base_zip.absolute(), args.output.absolute())))
