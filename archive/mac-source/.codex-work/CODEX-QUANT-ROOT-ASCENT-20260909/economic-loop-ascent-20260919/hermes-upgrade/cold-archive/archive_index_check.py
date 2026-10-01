"""Reject unsafe extraction paths and unsupported entry types; does not extract."""
import json
from pathlib import PurePosixPath
import sys
import tarfile


def check(path, prefix):
    assert prefix in ('hermes-agent-v0.21.0-20260902T003000+0800',
                      'hermes-agent-v0.21.1-2237be355906-20260909')
    members = {}
    with tarfile.open(path, 'r:gz') as archive:
        for member in archive:
            name = PurePosixPath(member.name)
            assert not name.is_absolute() and '..' not in name.parts
            assert name.parts and name.parts[0] == prefix
            assert str(name) not in members, 'Duplicate archive member'
            assert member.isfile() or member.isdir() or member.issym() or member.islnk(), 'Special file'
            if member.islnk():
                target = PurePosixPath(member.linkname)
                assert not target.is_absolute() and '..' not in target.parts and target.parts[0] == prefix
            members[str(name)] = member
    for name, member in members.items():
        for ancestor in PurePosixPath(name).parents:
            if str(ancestor) in members:
                assert members[str(ancestor)].isdir(), 'Entry underneath non-directory/link'
        if member.islnk():
            seen = {name}
            target_name = str(PurePosixPath(member.linkname))
            while True:
                assert target_name not in seen, 'Hardlink cycle'
                seen.add(target_name)
                target = members.get(target_name)
                assert target and (target.isfile() or target.islnk()), 'Missing hardlink target'
                if target.isfile():
                    break
                target_name = str(PurePosixPath(target.linkname))
    return {'safe_index': True, 'members': len(members), 'symlinks': sum(m.issym() for m in members.values()),
            'note': 'Symlink targets retained, not followed; external runtime remains a retained dependency'}


if __name__ == '__main__':
    print(json.dumps(check(sys.argv[1], sys.argv[2])))
