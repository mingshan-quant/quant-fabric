"""Verify that the original isolated script used exact slices of the pinned Git blobs."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

parser = argparse.ArgumentParser()
parser.add_argument("checkout", type=Path, help="quant-fabric at d19c4d11eff2c6fad82e022cd6084dc01be18142")
args = parser.parse_args()
here = Path(__file__).resolve().parent
command = (here / "original_command.sh").read_bytes()
sources = [
    ("tools/research_batch.py", "3aac949f955825f61f1e10b83651f01fe746c1c5", 79, 84),
    ("tools/alpha_factory.py", "f7b5282f2d44d3e37b25173dedea701d178d9f65", 1106, 1112),
    ("tools/vec_panel_screen.py", "1ff370fb97b4bc137cc091e9cdf829a35ed7e5c2", 106, 114),
]
for name, expected, start, end in sources:
    raw = (args.checkout / name).read_bytes()
    blob = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
    if blob != expected:
        raise SystemExit(f"source mismatch: {name} {blob}")
    snippet = b"\n".join(raw.splitlines()[start-1:end])
    if snippet not in command:
        raise SystemExit(f"original command missing frozen lines: {name}:{start}-{end}")
output = subprocess.check_output(["bash", str(here / "original_command.sh")])
if output != (here / "result.json").read_bytes():
    raise SystemExit("business output mismatch")
record = json.loads(output)
for family in ("xs", "alpha"):
    a, b, c = record[family]
    if a == b or a != c:
        raise SystemExit(f"reprice and retry property failed: {family}")
print(f"3 source blobs match; 2 repricing/retry comparisons pass; output SHA256 {hashlib.sha256(output).hexdigest()}")
