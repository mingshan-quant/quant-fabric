"""Bounded sidecar roots; neither is the active code pointer."""
import os
from pathlib import Path

BASE = Path(__file__).resolve().parent
FINAL = Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.2-939e45c91d75-20260912')
OLD = FINAL.parent/'hermes-agent-v0.21.1-2237be355906-20260909'
COMMIT = '939e45c91d751fadd94dcd1b873ac3cb44846213'


def allocated_bytes():
    seen = set()
    total = 0
    for base in (BASE, FINAL):
        for root, _, files in os.walk(base, followlinks=False):
            for name in files:
                try:
                    stat = (Path(root)/name).lstat()
                except FileNotFoundError:
                    continue
                key = (stat.st_dev, stat.st_ino)
                if key not in seen:
                    seen.add(key)
                    total += stat.st_blocks*512
    return total
