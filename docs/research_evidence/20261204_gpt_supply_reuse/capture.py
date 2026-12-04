"""Run the unchanged experiment and retain all three isolated synthetic roots."""
import argparse, json, runpy, shutil, sys, tempfile
from pathlib import Path
from unittest.mock import patch

p = argparse.ArgumentParser()
p.add_argument("checkout", type=Path)
p.add_argument("out", type=Path)
args = p.parse_args()
repro = Path(__file__).with_name("repro.py")
args.out.mkdir(parents=True, exist_ok=False)
names = iter(("none", "valid", "cycle"))
clean = tempfile.TemporaryDirectory.cleanup
def capture(self):
    path = Path(self.name)
    if (path / "freeze/native_generated_campaign.json").is_file():
        dst = args.out / next(names)
        shutil.copytree(path, dst)
        (dst / "_simulation_original_root.txt").write_text(str(path)+"\n")
    clean(self)
sys.argv = [str(repro), str(args.checkout)]
with patch.object(tempfile.TemporaryDirectory, "cleanup", capture):
    runpy.run_path(str(repro), run_name="__main__")
