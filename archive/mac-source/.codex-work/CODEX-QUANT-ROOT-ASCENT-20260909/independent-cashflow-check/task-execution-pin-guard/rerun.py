"""Preserve first harness results; supply inert route registration and fresh fixtures."""
import ast
from pathlib import Path
from types import SimpleNamespace
base = Path(__file__).resolve().parent
own = base / 'attempt2'
own.mkdir(exist_ok=False)
tree = ast.parse((base / 'probe.py').read_text())
tree.body = [n for n in tree.body if not (isinstance(n, ast.Assign) and any(
    isinstance(t, ast.Name) and t.id in {'OWN', 'SNAP', 'V4'} for t in n.targets))]
namespace = {'__file__': str(base / 'probe.py'), '__name__': '__main__',
    'OWN': own, 'SNAP': base / 'snapshot', 'V4': base.parent / 'activation-followup-v4/snapshot',
    'app': SimpleNamespace(post=lambda *args, **kwargs: lambda function: function)}
exec(compile(tree, str(base / 'probe.py'), 'exec'), namespace)
