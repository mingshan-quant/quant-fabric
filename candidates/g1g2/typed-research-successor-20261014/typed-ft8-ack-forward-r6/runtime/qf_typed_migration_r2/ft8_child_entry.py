"""Fixed private FT8 readonly child entry; no DIO/grant/CP authority in child.

Main installs this source through the original package publisher. The original
parent grants no extra arguments or side effects: the retained handshake,
readonly barrier, parser/ctor/data/cache refusals and binary framing still run.
"""
from pathlib import Path
import sys

# This executable source has no task-supplied import path. Parent source custody
# pins the exact entry image and package before the original suspended launch.
if __package__ in (None,''):
    runtime=Path(__file__).absolute().parents[1]
    sys.path.insert(0,str(runtime))
from qf_typed_migration_r2 import ft8_private

def main():
    child=ft8_private.load('qf_d_ft2026_8_child_restricted')
    ft8_private.recheck_all()
    return child.main()

if __name__=='__main__':main()
