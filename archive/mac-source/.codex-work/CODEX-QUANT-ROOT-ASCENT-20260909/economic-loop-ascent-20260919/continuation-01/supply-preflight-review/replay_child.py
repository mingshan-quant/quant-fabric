"""Run the unchanged replay fixture against exact frozen imports, locally."""
from pathlib import Path
import run_review

run_review.bootstrap()
path = run_review.C / "supply-tests/replay_child.py"
exec(compile(path.read_bytes(), str(path), "exec"),
     {"__name__": "__main__", "__file__": str(Path(__file__).resolve())})
