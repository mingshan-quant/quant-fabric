"""Offline construction from the exact supplied original; no installed writes."""
from pathlib import Path
import hashlib
import difflib

HERE = Path(__file__).resolve().parent
raw = (HERE/'inputs/original_installer.py').read_bytes()
assert len(raw) == 13000 and hashlib.sha256(raw).hexdigest() == '17c0c87117fda353f0b86f18d912c9b2d40b84bba7b21f4d04f02ed9a366d8c2'
text = raw.decode()


def change(old, new, count=1):
    global text
    assert text.count(old) == count, old
    text = text.replace(old, new)


change('import argparse\n', 'import argparse\nfrom contextlib import contextmanager, nullcontext\nimport stat\n')
helper = '''
LEGACY_ID = '7fa4a7f26b189fd6116a961d6ef105072864d29569ef0b655b81d4349e1cb6df'
LEGACY_BEFORE = b'{\\n  "feedback_commit": "3e308181412368d82b26752e755cc10e8fc7dc3f"\\n}\\n'
LEGACY_AFTER = b'{\\n  "feedback_commit": "01ade16e2c0dbc35ea394fbd54357f66ad989ccc"\\n}\\n'


@contextmanager
def install_lock(lock_path, lock_file=None):
    # A caller retaining BOTH existing locks can lend the SAME inner FD.
    with (nullcontext(lock_file) if lock_file is not None else Path(lock_path).open('a')) as lock:
        info = os.fstat(lock.fileno())
        named = Path(lock_path).stat()
        if (not stat.S_ISREG(info.st_mode) or
                (info.st_dev, info.st_ino) != (named.st_dev, named.st_ino)):
            raise ValueError('INSTALL_LOCK_FD_MISMATCH')
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield lock


def marker_metadata(path):
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError('MARKER_NOT_REGULAR')
    return {key: getattr(info, 'st_'+key) for key in
            ('dev', 'ino', 'mode', 'uid', 'gid', 'size', 'atime_ns', 'mtime_ns', 'ctime_ns')}


def marker_cas(path, raw, metadata):
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('SYMLINK_PATH')
    current = marker_metadata(path)
    # Reading may update atime. Preserve its original observation, not a CAS gate.
    if any(current[key] != value for key, value in metadata.items() if key != 'atime_ns') or path.read_bytes() != raw:
        raise ValueError('MARKER_CAS_MISMATCH')


def known_marker_metadata(path, raw, metadata, strict_preimage=True):
    current = marker_metadata(path)
    keys = ('mode', 'uid', 'gid', 'size', 'mtime_ns')
    if strict_preimage and raw == LEGACY_BEFORE:
        keys += ('dev', 'ino', 'ctime_ns')
    return all(current[key] == metadata[key] for key in keys)


def atomic_marker(path, raw, metadata):
    # Preserve original mode/owner/timestamps; inode/ctime cannot survive rename.
    # Their observed originals remain in the transaction. Never claim identical inode.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        try:
            out.write(raw)
            out.flush()
            info = os.fstat(out.fileno())
            if (info.st_uid, info.st_gid) != (metadata['uid'], metadata['gid']):
                os.fchown(out.fileno(), metadata['uid'], metadata['gid'])
            os.fchmod(out.fileno(), stat.S_IMODE(metadata['mode']))
            os.utime(out.fileno(), ns=(metadata['atime_ns'], metadata['mtime_ns']))
            os.fsync(out.fileno())
            os.replace(tmp, path)
            fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            if tmp.exists():
                tmp.unlink()


def fixed_marker_plan(root, plan):
    # Private transaction extension has ONE path and TWO exact byte states.
    path = Path(root)/'11_packages/github-delivery/published'/(LEGACY_ID+'.json')
    if (set(plan) != {'path', 'before', 'after', 'metadata', 'evidence'} or
            plan['path'] != path or plan['before'] != LEGACY_BEFORE or plan['after'] != LEGACY_AFTER):
        raise ValueError('FIXED_LEGACY_MARKER_ONLY')
    marker_cas(path, plan['before'], plan['metadata'])
    return path


def pinned_input(path, expected):
    if expected is None:
        return path.read_bytes()  # Original API semantics for other legacy callers.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > 65536:
            raise ValueError('INSTALL_INPUT_NOT_BOUNDED_REGULAR')
        raw = stream.read(65537)
        after = os.fstat(stream.fileno())
        if ((info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns) !=
                (after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns) or
                sha(raw) != expected):
            raise ValueError('INSTALL_INPUT_PIN_MISMATCH')
        return raw

'''
change('\ndef install(root, source, config, expected, lock_path, expected_receiver=None):',
       '\n'+helper+'\ndef install(root, source, config, expected, lock_path, expected_receiver=None, *, lock_file=None, marker_plan=None, expected_source_sha256=None, expected_config_sha256=None):')
change('        script_raw = source.read_bytes()', '        script_raw = pinned_input(source, expected_source_sha256)')
change('        config_raw = config.read_bytes()', '        config_raw = pinned_input(config, expected_config_sha256)')
change("    with Path(lock_path).open('a') as lock:\n        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)",
       '    with install_lock(lock_path, lock_file):', 2)
change("        report.mkdir(parents=True, exist_ok=True)\n        preimage", "        marker_target = fixed_marker_plan(root, marker_plan) if marker_plan is not None else None\n        report.mkdir(parents=True, exist_ok=True)\n        preimage")
change("            if json.loads(pending.read_text()).get('status') == 'PREPARED':", "            if json.loads(pending.read_text()).get('status') in ('PREPARED', 'UNKNOWN'):")
change("        new_bytes[receipt_path] = (json.dumps(receipt, sort_keys=True, indent=2)+'\\n').encode()\n        journal",
       "        new_bytes[receipt_path] = (json.dumps(receipt, sort_keys=True, indent=2)+'\\n').encode()\n        if marker_target is not None:\n            originals[marker_target] = (marker_plan['before'], stat.S_IMODE(marker_plan['metadata']['mode']))\n            atomic(report/('preimage-'+sha(marker_plan['before'])+'.bin'), marker_plan['before'])\n            new_bytes[marker_target] = marker_plan['after']\n        journal")
change("        atomic(journal_path, (json.dumps(journal, sort_keys=True, indent=2)+'\\n').encode())\n        try:\n            for path, raw in new_bytes.items():\n                atomic(path, raw, originals[path][1] if originals[path] else 0o600)",
       "        if marker_target is not None:\n            journal['schema'] = 'quant-fabric/github-receiver-install-transaction/3'\n            journal['marker_evidence'] = marker_plan['evidence']\n            journal['targets'][-1]['preimage_metadata'] = marker_plan['metadata']\n        atomic(journal_path, (json.dumps(journal, sort_keys=True, indent=2)+'\\n').encode())\n        try:\n            for path, raw in new_bytes.items():\n                if path == marker_target:\n                    marker_cas(path, marker_plan['before'], marker_plan['metadata'])\n                    atomic_marker(path, raw, marker_plan['metadata'])\n                else:\n                    atomic(path, raw, originals[path][1] if originals[path] else 0o600)")
change('        except Exception:\n            for path, raw in reversed(list(new_bytes.items())):',
       "        except Exception:\n            if marker_target is not None and (any(\n                    path.is_symlink() or not path.exists() or path.read_bytes() not in (raw, originals[path][0])\n                    for path, raw in new_bytes.items()) or\n                    not known_marker_metadata(marker_target, marker_target.read_bytes(), marker_plan['metadata'])):\n                journal['status'] = 'UNKNOWN'\n                atomic(journal_path, (json.dumps(journal, sort_keys=True, indent=2)+'\\n').encode())\n                raise ValueError('INSTALL_TARGET_DRIFT_UNKNOWN')\n            for path, raw in reversed(list(new_bytes.items())):")
change('                        atomic(path, *originals[path])',
       "                        if path == marker_target:\n                            atomic_marker(path, originals[path][0], marker_plan['metadata'])\n                        else:\n                            atomic(path, *originals[path])")
change('def recover(root, journal_path, lock_path):', 'def recover(root, journal_path, lock_path, *, lock_file=None):')
change("        if journal['status'] != 'PREPARED':", "        if journal['status'] == 'UNKNOWN':\n            raise ValueError('INSTALL_RECOVERY_UNKNOWN')\n        if journal['status'] != 'PREPARED':")
change("        if journal.get('schema') == 'quant-fabric/github-receiver-install-transaction/2':\n            allowed.add(report/'receipt.json')",
       "        if journal.get('schema') == 'quant-fabric/github-receiver-install-transaction/3':\n            allowed.add(report/'receipt.json')\n            allowed.add(root/'11_packages/github-delivery/published'/(LEGACY_ID+'.json'))\n        elif journal.get('schema') == 'quant-fabric/github-receiver-install-transaction/2':\n            allowed.add(report/'receipt.json')")
change("            prepared.append((path, original, row['preimage_mode']))\n        for path, original, mode in reversed(prepared):", "            metadata = row.get('preimage_metadata')\n            if metadata is not None:\n                fixed = root/'11_packages/github-delivery/published'/(LEGACY_ID+'.json')\n                if (path != fixed or original != LEGACY_BEFORE or\n                        row['new_sha256'] != sha(LEGACY_AFTER) or\n                        row['preimage_mode'] != stat.S_IMODE(metadata['mode']) or\n                        not known_marker_metadata(path, path.read_bytes(), metadata, strict_preimage=False)):\n                    raise ValueError('FIXED_LEGACY_RECOVERY_ONLY')\n            elif path == root/'11_packages/github-delivery/published'/(LEGACY_ID+'.json'):\n                raise ValueError('MARKER_METADATA_MISSING')\n            prepared.append((path, original, row['preimage_mode'], metadata))\n        for path, original, mode, metadata in reversed(prepared):")
change('                atomic(path, original, mode)', "                if metadata is not None:\n                    if path.read_bytes() != original:\n                        atomic_marker(path, original, metadata)\n                else:\n                    atomic(path, original, mode)")
compile(text, 'candidate/installer.py', 'exec')
(HERE/'candidate').mkdir(exist_ok=True)
(HERE/'candidate/installer.py').write_text(text)
(HERE/'installer_delta.patch').write_text(''.join(difflib.unified_diff(raw.decode().splitlines(True),text.splitlines(True),fromfile='supplied-original-installer.py',tofile='candidate/installer.py')))
print(len(text.encode()), hashlib.sha256(text.encode()).hexdigest())
