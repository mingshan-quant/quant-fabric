"""Original fresh-process replay fixture, exact selected candidate imports."""
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import qualify
qualify.bootstrap()
original = qualify.B / 'existing-tests/replay_child.py'
exec(compile(original.read_bytes(), str(original), 'exec'),
     {'__name__': '__main__', '__file__': __file__})
