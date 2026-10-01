"""One-shot exact prune that retains historical locators and uncovered unique files."""
import hashlib
import os
from pathlib import Path
import stat
from exact_purge import DIRECTORY_FLAGS, identity_matches, parent_fd


def retained_closure(keep):
    result = {'.'}
    for relative in keep:
        p = Path(relative)
        if p.is_absolute() or '..' in p.parts or str(p) == '.':
            raise ValueError('unsafe_retained_path')
        result.add(str(p))
        result.update(str(parent) for parent in p.parents)
    return result


def qualify_shared(proof, retained_registry_paths, registry_path, custody_path, allowed_unknowns):
    """Do not relabel the generic root proof SAFE; qualify only the retained-locator prune."""
    consumers = proof['consumers']
    if proof.get('protected_reasons') or not proof['target_snapshot'].get('exists'):
        raise ValueError('protected_or_absent_target')
    if any(consumers.get(key) for key in ('imports','symlinks','processes','open_files')):
        raise ValueError('active_consumer_blocks_prune')
    if set(consumers.get('text',[])) - {registry_path,custody_path}:
        raise ValueError('unclassified_text_consumer')
    if not retained_registry_paths:
        raise ValueError('registry_locator_proof_missing')
    unknowns = {(row.get('origin'),row.get('path')) for row in proof.get('unknowns',[])}
    if unknowns - set(allowed_unknowns):
        raise ValueError('unclassified_unknown_blocks_prune')
    if any('utf-8' not in row.get('reason','').lower() for row in proof.get('unknowns',[])):
        raise ValueError('unexpected_unknown_reason')
    return {'status':'QUALIFIED_PRUNE_WITH_RETAINED_LOCATORS',
            'generic_whole_root_status':proof['status'],
            'retained_registry_paths':sorted(retained_registry_paths),
            'typed_data_only_unknowns':len(unknowns),
            'whole_root_deletion_authorized':False}


def prune_exact(base, rows, keep, progress):
    base = Path(base)
    expected = {row['relative']:row for row in rows}
    retained = retained_closure(keep)
    if len(expected) != len(rows) or not retained <= set(expected):
        raise ValueError('manifest_or_retained_shape')
    fd_root = os.open(base, DIRECTORY_FLAGS)
    try:
        if not identity_matches(os.fstat(fd_root), expected['.']['stage']):
            raise ValueError('root_identity_changed')
        for relative,row in sorted(expected.items()):
            before = row['stage']
            if relative in retained or stat.S_ISDIR(before['mode']):
                continue
            fd,name = parent_fd(fd_root,relative)
            try:
                actual = os.stat(name,dir_fd=fd,follow_symlinks=False)
                if not identity_matches(actual,before):
                    raise ValueError('preunlink_identity_changed:'+relative)
                if stat.S_ISREG(actual.st_mode):
                    handle = os.open(name,os.O_RDONLY|os.O_NOFOLLOW,dir_fd=fd)
                    try:
                        if not identity_matches(os.fstat(handle),before):
                            raise ValueError('opened_identity_changed:'+relative)
                        digest = hashlib.sha256()
                        with os.fdopen(os.dup(handle),'rb') as stream:
                            for block in iter(lambda:stream.read(1024**2),b''):
                                digest.update(block)
                        if digest.hexdigest()!=row['stage_sha256'] or not identity_matches(os.fstat(handle),before):
                            raise ValueError('preunlink_hash_changed:'+relative)
                    finally:
                        os.close(handle)
                elif stat.S_ISLNK(actual.st_mode):
                    if os.readlink(name,dir_fd=fd)!=before['link']:
                        raise ValueError('link_changed:'+relative)
                else:
                    raise ValueError('special_file_refused')
                if not identity_matches(os.stat(name,dir_fd=fd,follow_symlinks=False),before):
                    raise ValueError('final_identity_changed:'+relative)
                os.unlink(name,dir_fd=fd)
                progress['removed_files'] += 1
            finally:
                os.close(fd)
        directories = [r for r in expected if r not in retained and stat.S_ISDIR(expected[r]['stage']['mode'])]
        for relative in sorted(directories,key=lambda p:len(Path(p).parts),reverse=True):
            fd,name = parent_fd(fd_root,relative)
            try:
                actual = os.stat(name,dir_fd=fd,follow_symlinks=False)
                before = expected[relative]['stage']
                if not stat.S_ISDIR(actual.st_mode) or (actual.st_dev,actual.st_ino)!=(before['dev'],before['ino']):
                    raise ValueError('directory_identity_changed:'+relative)
                os.rmdir(name,dir_fd=fd)
                progress['removed_directories'] += 1
            finally:
                os.close(fd)
    finally:
        os.close(fd_root)
    return dict(status='PRUNED_KEEPING_HISTORY_AND_UNIQUE_FILES',retained_entries=len(retained),**progress)
