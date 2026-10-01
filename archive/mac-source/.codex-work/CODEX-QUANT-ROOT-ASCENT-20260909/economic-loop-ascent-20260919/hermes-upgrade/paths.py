"""Non-active final target, never the active symlink."""
import os
from pathlib import Path
B=Path(__file__).resolve().parent
FINAL=Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.3-345cd2b057a45-20260919')

def allocated_bytes():
    seen=set();total=0
    for base in (B,FINAL):
        for root,_,files in os.walk(base,followlinks=False):
            for name in files:
                try:s=(Path(root)/name).lstat()
                except FileNotFoundError:continue
                key=(s.st_dev,s.st_ino)
                if key not in seen:seen.add(key);total+=s.st_blocks*512
    return total
