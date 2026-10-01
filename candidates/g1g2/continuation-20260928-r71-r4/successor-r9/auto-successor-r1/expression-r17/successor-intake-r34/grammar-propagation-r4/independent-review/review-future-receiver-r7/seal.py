"""Seal only reviewer artifacts; do not modify candidate or source inventory."""
import hashlib
from pathlib import Path

import review_driver as D

def main():
    D.hashes()
    files = sorted(p for p in D.HERE.iterdir() if p.is_file() and p.name != 'REVIEW_SHA256SUMS')
    rows = [hashlib.sha256(p.read_bytes()).hexdigest() + '  ' + p.name for p in files]
    (D.HERE / 'REVIEW_SHA256SUMS').write_text('\n'.join(rows) + '\n')
    for line in rows:
        digest, name = line.split('  ', 1)
        assert hashlib.sha256((D.HERE / name).read_bytes()).hexdigest() == digest
    print('Reviewer artifacts sealed:', len(files))
    print('REVIEW_SHA256SUMS SHA256:', hashlib.sha256((D.HERE / 'REVIEW_SHA256SUMS').read_bytes()).hexdigest())

if __name__ == '__main__':
    main()
