"""Pinned IANA fallback for Shanghai when system/installed tzdata is absent.

The official wheel is data-only here: no zipimport, sys.path/TZPATH mutation,
installer or network. Preserve the ordinary ZoneInfo source when available.
"""
import hashlib
import io
import os
from pathlib import Path
import stat
import zipfile
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

WHEEL_NAME = 'tzdata-2026.4-py2.py3-none-any.whl'
WHEEL_BYTES = 347494
WHEEL_SHA256 = 'c2169a8b0a7a5e9674da5a135ccdfb2b3e671b333ed9fed17b41f73c34476e81'
MEMBER = 'tzdata/zoneinfo/Asia/Shanghai'
MEMBER_BYTES = 393
MEMBER_SHA256 = 'bf8b7ed82fe6e63e6d98f8cea934eeac901cd16aba85eb5755ce3f8b4289ea8a'


def require(ok, code):
    if not ok:
        raise ValueError(code)


def bundled_shanghai():
    path = Path(__file__).absolute().with_name(WHEEL_NAME)
    for part in [*reversed(path.parents), path]:
        info = part.lstat()
        require(not stat.S_ISLNK(info.st_mode)
                and not getattr(info, 'st_file_attributes', 0) & 0x400,
                'tzdata_reparse_or_symlink')
        require(not stat.S_ISREG(info.st_mode) or info.st_nlink == 1, 'tzdata_hardlink')
    before = path.stat()
    require(stat.S_ISREG(before.st_mode) and before.st_size == WHEEL_BYTES, 'tzdata_size')
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        require((opened.st_dev, opened.st_ino, opened.st_size) ==
                (before.st_dev, before.st_ino, WHEEL_BYTES), 'tzdata_open_changed')
        raw = stream.read(WHEEL_BYTES)
        after = os.fstat(stream.fileno())
    current = path.stat()
    signature = lambda item: (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns, item.st_ctime_ns)
    require(signature(before) == signature(opened) == signature(after) == signature(current),
            'tzdata_changed_during_read')
    require(len(raw) == WHEEL_BYTES and hashlib.sha256(raw).hexdigest() == WHEEL_SHA256,
            'tzdata_wheel_hash')
    # The archive hash is checked before parsing/decompression; only one fixed
    # official member is read, with an independent size and byte identity.
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = [info for info in archive.infolist() if info.filename == MEMBER]
        require(len(entries) == 1 and entries[0].file_size == MEMBER_BYTES, 'tzdata_member_shape')
        data = archive.read(entries[0])
    require(hashlib.sha256(data).hexdigest() == MEMBER_SHA256, 'tzdata_member_hash')
    return ZoneInfo.from_file(io.BytesIO(data), key='Asia/Shanghai')


def load_shanghai():
    try:
        return ZoneInfo('Asia/Shanghai')
    except ZoneInfoNotFoundError:
        return bundled_shanghai()
