"""Select from the base reader. Unclassified changes run the matrix."""
from pathlib import Path
import ast
import json
import re
import subprocess
import sys
import tempfile


def git(*args):
    return subprocess.check_output(["git", *args])


def documentation(path):
    return path in {"AGENTS.md", "README.md", "CLAUDE.md", "ROLES_SCOREBOARD.md",
                    "PIPELINE.md", "GOALS.md", "SOP.md"} or (
        path.startswith("docs/") and path.endswith(".md"))


def independent(view, text):
    """Skip heavy jobs only for an isolated test with simple, resolved imports."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return False
    pure = {"math", "decimal", "fractions", "statistics", "unittest", "itertools", "collections"}
    indirect = {"__builtins__", "__import__", "import_module", "exec", "eval", "compile",
                "globals", "locals", "getattr", "open", "load_module", "exec_module"}
    if re.search(r"\bqf[./](execution|ledger|risk|runtime)\b|from\s+qf\s+import", text):
        return False
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            args = node.args
            if (args.vararg or args.kwarg or
                    any(a.arg not in ("self", "cls") for a in args.posonlyargs + args.args + args.kwonlyargs)):
                return False
        if isinstance(node, ast.Name) and node.id in indirect:
            return False
        if isinstance(node, ast.Attribute) and node.attr in indirect:
            return False
        if isinstance(node, ast.ImportFrom):
            if node.level or not node.module or any(item.name == "*" for item in node.names):
                return False
            names = [node.module]
        elif isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        else:
            continue
        for name in names:
            if name not in pure or (view / name).exists() or (view / (name + ".py")).exists():
                return False
    return True


def tests_in_scope(names, views, reaches):
    seen = set()
    for view, reverse in views:
        # A test module can double as a fixture for another test.
        others = tuple(view.joinpath("tests").rglob("*.py"))
        for path in names:
            file = view / reverse.get(path, path)
            referenced = re.compile(r"(?<!\w)" + re.escape(file.stem) + r"(?!\w)")
            if file.is_symlink():
                return True
            for reader in others:
                if reader.is_symlink():
                    return True
                if reader != file and referenced.search(reader.read_text(encoding="utf-8", errors="replace")):
                    return True
            if file.is_file():
                seen.add(path)
                if not independent(view, file.read_text(encoding="utf-8")) or reaches(view, file):
                    return True
    return seen != names


def impacted(base, head):
    try:
        return classify(base, head)
    except (ImportError, OSError, KeyError, ValueError, SyntaxError, RecursionError,
            subprocess.CalledProcessError):
        print("Scope unavailable. Running the full money-path matrix.", file=sys.stderr)
        return True


def classify(base, head):
    paths = set(git("diff", "--no-renames", "--name-only", "-z", base, head).decode().split("\0")) - {""}
    paths = {p for p in paths if not documentation(p)}
    if not paths:
        return False
    for name in paths:
        p = Path(name)
        if (not name.startswith("tests/") or not p.name.startswith("test_")
                or p.suffix != ".py" or name.startswith(("tests/risk/", "tests/ledger/",
                                                         "tests/execution/", "tests/runtime/"))):
            return True
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import money_path_ci
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        mapper = root / "layout.py"
        mapper.write_bytes(git("show", base + ":tools/repository_layout.py"))
        config = root / "map.json"
        config.write_bytes(git("show", base + ":deploy/layout_map.json"))
        reverse = {r["to"]: r["from"] for r in json.loads(config.read_bytes())["rules"]}
        views = []
        for n, ref in enumerate((base, head)):
            view = root / str(n)
            subprocess.run([sys.executable, "-I", str(mapper), "--map", str(config), "view",
                            "--commit", ref, "--out", str(view)], check=True, stdout=subprocess.DEVNULL)
            views.append((view, reverse))
        return tests_in_scope(paths, views, money_path_ci.reaches_money_path)


if __name__ == "__main__":
    print("true" if impacted(*sys.argv[1:]) else "false")
