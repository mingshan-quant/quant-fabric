"""Isolated-interpreter import binding for the unchanged original CLI."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent/'upgrade'))
import closure_upgrade

if __name__ == '__main__':
    closure_upgrade.main()
