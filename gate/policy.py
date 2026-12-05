"""Read policy only from protected main, and compare actual per-case results."""
import ast
from collections import defaultdict
from fnmatch import fnmatchcase
import json
from pathlib import PurePosixPath
import re


TEST = re.compile(r"test_[A-Za-z0-9_]+\.py\Z")
PASSIVE_MARKDOWN = re.compile(r"(?:[A-Za-z0-9][A-Za-z0-9_-]*/)*README\.md\Z")
OUTCOMES = {
    "passed", "failed", "error", "skipped", "expected_failure", "unexpected_success"
}


def read_policy(raw):
    data = json.loads(raw)
    if set(data) != {"version", "suites", "test_roots", "protected", "passive"} or data["version"] not in (1, 2):
        raise ValueError("unsupported protected policy")
    for key in ("suites", "test_roots", "protected", "passive"):
        values = data[key]
        if (not isinstance(values, list) or not values or len(values) != len(set(values))
                or not all(isinstance(value, str) and len(value) <= 240 for value in values)):
            raise ValueError("invalid protected policy sequence")
    if not all(value.startswith(("tests/", "gate/")) and TEST.fullmatch(PurePosixPath(value).name)
               for value in data["suites"]):
        raise ValueError("invalid protected test module")
    return data


def is_test_source(policy, path):
    return path.split("/")[0] in policy["test_roots"]


def test_modules(policy, files):
    return {path for path in files
            if is_test_source(policy, path) and TEST.fullmatch(PurePosixPath(path).name)}


def choose_tests(policy, base_files, head_files, changed):
    old = test_modules(policy, base_files)
    new = test_modules(policy, head_files)
    direct = {"test_" + PurePosixPath(path).stem + ".py"
              for path in changed if path.endswith(".py") and not is_test_source(policy, path)}
    references = {path.encode() for path in changed if "/" in path and not is_test_source(policy, path)}
    associated = {path for path in old if PurePosixPath(path).name in direct
                  or any(reference in base_files[path] for reference in references)}
    if policy["version"] == 2:
        associated |= affected_test_modules(base_files, changed) & old
    frozen = set(policy["suites"]) | associated | (old & changed)
    if not frozen <= old:
        raise ValueError("protected suite absent from baseline")
    candidate = (frozen & new) | (new & changed)
    if policy["version"] == 1 and len(frozen | candidate) > 40:
        raise ValueError("too many test modules for the bounded gate")
    return sorted(frozen), sorted(candidate)


def module_name(path):
    parts = PurePosixPath(path).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def imports_for(tree, module, is_package):
    package = module.split(".") if is_package else module.split(".")[:-1]
    for item in ast.walk(tree):
        if isinstance(item, ast.Import):
            for name in item.names:
                yield name.name
        elif isinstance(item, ast.ImportFrom):
            if item.level:
                if item.level > len(package):
                    continue
                prefix = package[:len(package) + 1 - item.level]
                name = ".".join(prefix + ([item.module] if item.module else []))
            else:
                name = item.module or ""
            if name:
                yield name
                for alias in item.names:
                    yield f"{name}.{alias.name}"
        elif isinstance(item, ast.Constant) and isinstance(item.value, str):
            literal = item.value
            if len(literal) < 240 and re.fullmatch(r"[A-Za-z_]\w*(?:[./][A-Za-z_]\w*)+(?:\.py)?", literal):
                yield literal.removesuffix(".py").replace("/", ".")


def affected_test_modules(files, changed):
    """Find tests that import a changed module, including transitive imports."""
    modules, names = defaultdict(set), {}
    for path in files:
        if not path.endswith(".py") or path.startswith("third_party/"):
            continue
        name = module_name(path)
        names[path] = name
        modules[name].add(path)
        modules[name.rpartition(".")[2]].add(path)
    reverse = defaultdict(set)
    for path, name in names.items():
        try:
            tree = ast.parse(files[path], filename=path)
        except (SyntaxError, ValueError):
            continue
        for imported in imports_for(tree, name, path.endswith("/__init__.py")):
            while imported:
                for target in modules[imported]:
                    if target != path:
                        reverse[target].add(path)
                imported = imported.rpartition(".")[0]
    pending, visited = list(changed), set(changed)
    while pending:
        for importer in reverse[pending.pop()] - visited:
            visited.add(importer)
            pending.append(importer)
    return {path for path in visited if path.startswith("tests/") and
            TEST.fullmatch(PurePosixPath(path).name)}


def dependencies(files, protected):
    """Resolve ordinary, relative, literal late imports and old flat PYTHONPATH aliases."""
    modules = defaultdict(set)
    by_file = {}
    for path in files:
        if path.endswith(".py") and not path.startswith(("tests/", "third_party/")):
            name = module_name(path)
            by_file[path] = name
            modules[name].add(path)
            modules[name.rpartition(".")[2]].add(path)

    visited = set()
    pending = list(protected & by_file.keys())
    while pending:
        path = pending.pop()
        if path in visited:
            continue
        visited.add(path)
        try:
            tree = ast.parse(files[path], filename=path)
        except SyntaxError as error:
            raise ValueError(f"could not inspect protected Python dependency {path}") from error
        for name in imports_for(tree, by_file[path], path.endswith("/__init__.py")):
            while name:
                pending.extend(modules[name] - visited)
                name = name.rpartition(".")[0]
    return visited


def test_change_may_weaken(path, before, after):
    """Only prove append-only Python test additions; never infer deletion is harmless."""
    if before is None:
        return False
    if after is None or not path.endswith(".py"):
        return before != after
    try:
        old = ast.parse(before, filename=path).body
        new = ast.parse(after, filename=path).body
    except (SyntaxError, ValueError, TypeError):
        return True
    if len(new) < len(old):
        return True
    if any(ast.dump(a, include_attributes=False) != ast.dump(b, include_attributes=False)
           for a, b in zip(old, new)):
        return True
    names = {node.name for node in old if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    for node in new[len(old):]:
        if (not isinstance(node, ast.ClassDef) or not node.name.startswith("Test")
                or node.name in names or node.decorator_list or node.keywords
                or len(node.bases) != 1
                or ast.dump(node.bases[0], include_attributes=False)
                != ast.dump(ast.parse("unittest.TestCase", mode="eval").body, include_attributes=False)
                or not node.body):
            return True
        if any(not isinstance(method, ast.FunctionDef) or not method.name.startswith("test_")
               or method.decorator_list or method.args.defaults or any(method.args.kw_defaults)
               for method in node.body):
            return True
        names.add(node.name)
    return False


def review_reasons(policy, base_files, head_files, changed, *, base_modes, head_modes):
    reasons = []
    declared = {path for path in base_files.keys() | head_files.keys()
                if any(fnmatchcase(path, pattern) for pattern in policy["protected"])}
    explicit = changed & declared
    if explicit:
        reasons.append("protected paths: " + ", ".join(sorted(explicit)))
    dependency_paths = dependencies(base_files, declared) | dependencies(head_files, declared)
    indirect = (changed & dependency_paths) - explicit
    if indirect:
        reasons.append("protected Python dependencies: " + ", ".join(sorted(indirect)))
    tests = {path for path in changed if is_test_source(policy, path)}
    if policy["version"] == 1:
        if tests:
            reasons.append("test sources or fixtures changed: " + ", ".join(sorted(tests)))
        unclassified = {path for path in changed - declared - dependency_paths - tests
                        if not (PASSIVE_MARKDOWN.fullmatch(path)
                                and any(fnmatchcase(path, rule) for rule in policy["passive"])
                                and base_modes.get(path) == head_modes.get(path) == 0o444)}
        if unclassified:
            reasons.append("outside passive Markdown edits: " + ", ".join(sorted(unclassified)))
        return reasons
    weakened = {path for path in tests if test_change_may_weaken(
        path, base_files.get(path), head_files.get(path))}
    if weakened:
        reasons.append("existing tests or fixtures may be weakened: " + ", ".join(sorted(weakened)))
    mode_changes = {path for path in changed if path in base_files and path in head_files
                    and base_modes.get(path) != head_modes.get(path)}
    if mode_changes:
        reasons.append("existing file permissions changed: " + ", ".join(sorted(mode_changes)))
    return reasons


def parse_results(payload, jobs):
    if (set(payload) != {"cases"} or not isinstance(payload["cases"], dict)
            or set(payload["cases"]) != set(jobs)):
        raise ValueError("runner result does not cover the required suites")
    cases = {}
    for job in jobs:
        report = payload["cases"][job]
        if not isinstance(report, dict) or not report:
            raise ValueError(f"required suite executed zero cases: {job}")
        for case, verdict in report.items():
            if (not isinstance(case, str) or len(case) > 400 or not case.isprintable()
                    or verdict not in OUTCOMES):
                raise ValueError("invalid case result")
            key = f"{job}:{case}"
            cases[key] = verdict
    return cases


def compare_results(base, primary, candidate, altered_tests, reviewed):
    if not base or not primary:
        raise ValueError("baseline or candidate executed zero comparable tests")
    failures = []
    for case in sorted(base.keys() | primary.keys()):
        old, new = base.get(case), primary.get(case)
        if new is None:
            failures.append(f"{case}: protected case missing")
        elif old is None and new != "passed":
            failures.append(f"{case}: added protected case {new}")
        elif old != new and new != "passed":
            failures.append(f"{case}: {old} -> {new}")
    for case, result in sorted(candidate.items()):
        path = case.split(":", 1)[0]
        if case in base and path not in altered_tests:
            continue
        if result != "passed":
            failures.append(f"{case}: new or changed test {result}")
    removed = sorted(base.keys() - candidate.keys())
    if removed and not reviewed:
        failures.append("candidate removed protected cases without review")
    return failures, removed
