#!/usr/bin/env python3
"""Stage-A layout tooling for the directory migration (#1220, docs/DIRECTORY_MAP.md).

One reviewed map turns old repository paths into new ones:
  plan   list every old -> new path at a commit, refusing ambiguous or colliding maps
  apply  `git mv` the planned paths in the working tree (pure renames, no content edits)
  view   restore old paths and mapped test imports without loading any test modules
  blob   read a regular source blob by its stable name from the actual Git commit
  prove  show that a commit is a pure rename of its parent under the map:
         every path, mode, type and blob of the parent equals the inverse-mapped commit
         ("equal"), and every planned rename actually happened ("complete")

The map is JSON: {"schema": 1, "rules": [{"from": "executor/", "to": "qf/execution/"}, ...]}.
A rule ending in "/" maps a directory prefix; otherwise it maps one file. The longest
matching "from" wins. Prevents: a move that silently overwrites, drops or edits a file,
and a reviewer having to read hundreds of renamed files one by one.
"""
import argparse
import ast
import json
import os
import subprocess
import sys
from pathlib import Path


class LayoutError(Exception):
    pass


def git(repo, *args, data=None):
    r = subprocess.run(['git', '-C', str(repo), '--no-replace-objects', *args],
                       input=data, capture_output=True, timeout=30)
    if r.returncode:
        raise LayoutError(f"git {' '.join(args)}: {r.stderr.decode(errors='replace').strip()}")
    return r.stdout


class _PreparedRules(list):
    """Carry the reviewed source identities through both source readers."""

    def __init__(self, prepared):
        super().__init__()
        self.prepared = prepared


def _source_tree(repo, rules, commit):
    entries = tree(repo, commit)
    for row in getattr(rules, 'prepared', ()):
        old, new = row['from'], row['to']
        if (old in entries) == (new in entries):
            raise LayoutError(f'expected exactly one source for {old}')
        if entries.get(old, entries.get(new)) != (row['mode'], 'blob', row['blob']):
            raise LayoutError(f'prepared source identity changed: {old}')
    return entries


def load_map(path):
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    if doc.get('schema') != 1 or not isinstance(doc.get('rules'), list) or not doc['rules']:
        raise LayoutError('map: need {"schema": 1, "rules": [...]}')
    prepared = doc.get('prepared_moves', [])
    if isinstance(prepared, dict):
        if not prepared:
            raise LayoutError('map: empty prepared directory map')
        rows = []
        for directory, group in prepared.items():
            if (not directory or '/' in directory or not isinstance(group, list)
                    or any(not isinstance(row, dict) or not isinstance(row.get('from'), str)
                           or not row['from'].startswith(directory + '/') for row in group)):
                raise LayoutError('map: invalid prepared directory')
            rows.extend(group)
        prepared = rows
    if not isinstance(prepared, list):
        raise LayoutError('map: prepared moves must be a list')
    for row in prepared:
        if (not isinstance(row, dict) or set(row) != {'from', 'to', 'mode', 'blob'}
                or row['mode'] not in ('100644', '100755')
                or not isinstance(row['blob'], str) or len(row['blob']) != 40
                or any(c not in '0123456789abcdef' for c in row['blob'])
                or any(not isinstance(p, str) or not p or '\\' in p
                       or any(part in ('', '.', '..') for part in p.split('/'))
                       for p in (row['from'], row['to']))):
            raise LayoutError('map: invalid prepared file identity')
    rules = _PreparedRules(prepared) if prepared else []
    seen_from, seen_to = set(), set()
    for r in doc['rules'] + prepared:
        a, b = r.get('from'), r.get('to')
        if not (isinstance(a, str) and isinstance(b, str) and a and b):
            raise LayoutError(f'map: bad rule {r!r}')
        if a.endswith('/') != b.endswith('/'):
            raise LayoutError(f'map: directory and file mixed in {a} -> {b}')
        if a.startswith('/') or b.startswith('/') or '..' in a.split('/') + b.split('/'):
            raise LayoutError(f'map: paths must be repository-relative: {a} -> {b}')
        if a in seen_from or b in seen_to:
            raise LayoutError(f'map: duplicate rule {a} -> {b}')
        seen_from.add(a)
        seen_to.add(b)
        rules.append((a, b))
    if prepared and seen_from & seen_to:
        raise LayoutError('map: prepared rename chain')
    return rules


def _apply_rules(rules, path, inverse=False):
    best = None
    for a, b in rules:
        src, dst = (b, a) if inverse else (a, b)
        hit = path == src if not src.endswith('/') else path.startswith(src)
        if hit and (best is None or len(src) > len(best[0])):
            best = (src, dst)
    if best is None:
        return path
    src, dst = best
    return dst if not src.endswith('/') else dst + path[len(src):]


def tree(repo, commit):
    """path -> (mode, type, blob) for every entry of a commit, recursively."""
    out = {}
    for line in git(repo, 'ls-tree', '-r', '-z', '--full-tree', commit).split(b'\0'):
        if not line:
            continue
        meta, path = line.split(b'\t', 1)
        mode, typ, obj = meta.decode().split(' ')
        out[path.decode()] = (mode, typ, obj)
    return out


class GitSource:
    """Read regular Git blobs using stable source names and return physical paths."""

    def __init__(self, repo, commit, rules):
        self.repo = Path(repo).resolve()
        self.commit = commit
        if (not isinstance(commit, str) or len(commit) != 40
                or any(ch not in '0123456789abcdef' for ch in commit)
                or git(self.repo, 'cat-file', '-t', commit).strip() != b'commit'):
            raise LayoutError('Git source requires a full commit SHA')
        self._entries = {}
        for path, entry in _source_tree(self.repo, rules, commit).items():
            name = _apply_rules(rules, path, inverse=True)
            if name in self._entries:
                raise LayoutError(f'two physical paths for source {name}')
            self._entries[name] = path, *entry

    def names(self):
        return self._entries.keys()

    def _regular_entry(self, name):
        try:
            path, mode, kind, blob = self._entries[name]
        except KeyError as error:
            raise LayoutError(f'no Git source for {name}') from error
        if kind != 'blob' or mode not in ('100644', '100755'):
            raise LayoutError(f'Git source is not a regular file: {name}')
        return path, mode, blob

    def position(self, name):
        path, mode, _ = self._regular_entry(name)
        return path, mode

    def read(self, name, *, max_bytes=None):
        _, _, blob = self._regular_entry(name)
        if max_bytes is not None:
            size = int(git(self.repo, 'cat-file', '-s', blob))
            if size > max_bytes:
                raise LayoutError(f'Git source exceeds {max_bytes} bytes: {name}')
        return git(self.repo, 'cat-file', 'blob', blob)


def plan(repo, rules, commit):
    old = tree(repo, commit)
    moves = {p: _apply_rules(rules, p) for p in old}
    moves = {a: b for a, b in moves.items() if a != b}
    targets = {}
    for a, b in moves.items():
        if b in targets:
            raise LayoutError(f'collision: {targets[b]} and {a} both map to {b}')
        targets[b] = a
    staying = set(old) - set(moves)
    clash = sorted(staying & set(targets))
    if clash:
        raise LayoutError(f'collision with an unmoved path: {clash[0]}')
    for a, b in moves.items():
        if _apply_rules(rules, b, inverse=True) != a:
            raise LayoutError(f'map is not reversible at {a} -> {b}')
    for p in staying:
        if _apply_rules(rules, p, inverse=True) != p:
            raise LayoutError(f'unmoved path sits under a target and would map back: {p}')
    final = staying | set(targets)
    dirs = {q[:i] for q in final for i in range(len(q)) if q[i] == '/'}
    clash = sorted(final & dirs)
    if clash:
        raise LayoutError(f'file and directory collide at {clash[0]}')
    unused = [a for a, _ in rules if not any(p == a or (a.endswith('/') and p.startswith(a)) for p in old)]
    if unused:
        raise LayoutError(f'rule matches nothing at {commit}: {unused[0]}')
    # The final tree being valid is not enough: apply runs one `git mv` at a time against the
    # current tree, so a target must not exist there in any form. Rename chains (b->x, x->y) and
    # targets that are, or sit under, a path of the old tree are refused rather than ordered.
    old_dirs = {q[:i] for q in old for i in range(len(q)) if q[i] == '/'}
    for a, b in sorted(moves.items()):
        if b in old:
            raise LayoutError(f'target is itself a moved source (rename chain unsupported): {a} -> {b}')
        if b in old_dirs:
            raise LayoutError(f'target is an existing directory: {a} -> {b}')
        parents = [b[:i] for i in range(len(b)) if b[i] == '/']
        hit = next((d for d in parents if d in old), None)
        if hit:
            raise LayoutError(f'target parent is an existing file: {a} -> {b} (under {hit})')
    return dict(sorted(moves.items()))


def apply(repo, rules):
    moves = plan(repo, rules, 'HEAD')
    if git(repo, 'status', '--porcelain'):
        raise LayoutError('working tree not clean')
    root = Path(repo)
    for a, b in moves.items():
        if os.path.lexists(root / b):
            raise LayoutError(f'target already exists in the working tree: {a} -> {b}')
        hit = next((d for d in (b[:i] for i in range(len(b)) if b[i] == '/')
                    if os.path.lexists(root / d) and not (root / d).is_dir()), None)
        if hit:
            raise LayoutError(f'target parent is not a directory in the working tree: {a} -> {b} (at {hit})')
    for a, b in moves.items():
        (Path(repo) / b).parent.mkdir(parents=True, exist_ok=True)
        git(repo, 'mv', '--', a, b)
    return moves


def _test_modules(rules, entries):
    """Map exact regular Python files only. Never resolve names through imports."""
    def module(path):
        parts = path[:-3].split('/')
        if path.endswith('.py') and parts[-1] != '__init__' and all(p.isidentifier() for p in parts):
            return '.'.join(parts)

    names = {}
    for old, new in rules:
        if new not in entries or entries[new][0] not in ('100644', '100755'):
            continue
        src, dst = module(new), module(old)
        if src and dst and src != dst:
            names[src] = dst
    return names


def _restore_import(stmt, names):
    if isinstance(stmt, ast.Import):
        changed = False
        for item in stmt.names:
            if item.name in names:
                if not item.asname:
                    raise LayoutError('mapped import needs an explicit local name')
                item.name = names[item.name]
                changed = True
        return changed
    if not isinstance(stmt, ast.ImportFrom) or stmt.level:
        return False
    if stmt.module in names:
        stmt.module = names[stmt.module]
        return True
    targets = [names.get(stmt.module + '.' + item.name) for item in stmt.names]
    if not any(targets):
        return False
    parents = {target.rpartition('.')[0] for target in targets if target}
    if None in targets or len(parents) != 1 or '' in parents:
        raise LayoutError('split mixed mapped imports before restoring a test')
    stmt.module = parents.pop()
    for item, target in zip(stmt.names, targets):
        name = target.rsplit('.', 1)[1]
        if item.name != name:
            item.asname = item.asname or item.name
            item.name = name
    return True


def _legacy_test(data, names):
    """Rewrite only direct absolute imports. Leave conditional readers and strings alone."""
    if not names:
        return data
    lines = data.split(b'\n')
    changes = []
    for owner in ast.walk(ast.parse(data.decode('utf-8'))):
        if not isinstance(owner, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for stmt in owner.body:
            if _restore_import(stmt, names):
                if stmt.end_lineno != stmt.lineno:
                    raise LayoutError('mapped imports must fit on a single line')
                changes.append((stmt.lineno - 1, stmt.col_offset, stmt.end_col_offset, ast.unparse(stmt)))
    for i, start, end, replacement in sorted(changes, reverse=True):
        lines[i] = lines[i][:start] + replacement.encode() + lines[i][end:]
    return b'\n'.join(lines)


def view(repo, rules, commit, out):
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise LayoutError(f'{out} is not empty')
    entries = _source_tree(repo, rules, commit)
    names = _test_modules(rules, entries)
    old = {}
    for p, meta in entries.items():
        q = _apply_rules(rules, p, inverse=True)
        if q in old:
            raise LayoutError(f'view collision at {q}')
        old[q] = (p, meta)
    for q, (p, (mode, typ, obj)) in old.items():
        dest = out / q
        dest.parent.mkdir(parents=True, exist_ok=True)
        if typ == 'commit':
            dest.mkdir(exist_ok=True)
            continue
        data = git(repo, 'cat-file', 'blob', obj)
        if mode == '120000':
            os.symlink(data.decode(), dest)
        else:
            if (p.startswith('tests/') and q.startswith('tests/') and p.endswith('.py')
                    and Path(p).name.startswith('test_')
                    and not any(part.endswith('fixtures') for part in Path(p).parts[:-1])):
                data = _legacy_test(data, names)
            dest.write_bytes(data)
            if mode == '100755':
                dest.chmod(0o755)
    return len(old)


def prove(repo, rules, parent, commit):
    before, after = tree(repo, parent), tree(repo, commit)
    back = {}
    for p, meta in after.items():
        q = _apply_rules(rules, p, inverse=True)
        if q in back:
            raise LayoutError(f'two paths map back to {q}')
        back[q] = meta
    missing = sorted(set(before) - set(back))
    extra = sorted(set(back) - set(before))
    changed = sorted(p for p in set(before) & set(back) if before[p] != back[p])
    planned = {p: _apply_rules(rules, p) for p in before if _apply_rules(rules, p) != p}
    not_moved = sorted(p for p, q in planned.items() if q not in after)
    return {'parent': git(repo, 'rev-parse', parent).decode().strip(),
            'commit': git(repo, 'rev-parse', commit).decode().strip(),
            'paths': len(before), 'planned': len(planned), 'moved': len(planned) - len(not_moved),
            'not_moved': not_moved, 'missing': missing, 'extra': extra, 'changed': changed,
            'equal': not (missing or extra or changed), 'complete': not not_moved}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--repo', default='.')
    ap.add_argument('--map', required=True)
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('plan'); s.add_argument('--commit', default='HEAD')
    sub.add_parser('apply')
    s = sub.add_parser('view'); s.add_argument('--commit', default='HEAD'); s.add_argument('--out', required=True)
    s = sub.add_parser('blob'); s.add_argument('--commit', required=True); s.add_argument('name')
    s = sub.add_parser('prove'); s.add_argument('--parent', required=True); s.add_argument('--commit', default='HEAD')
    a = ap.parse_args(argv)
    try:
        rules = load_map(a.map)
        if a.cmd == 'plan':
            result = plan(a.repo, rules, a.commit)
        elif a.cmd == 'apply':
            result = apply(a.repo, rules)
        elif a.cmd == 'view':
            result = {'files': view(a.repo, rules, a.commit, a.out)}
        elif a.cmd == 'blob':
            sys.stdout.buffer.write(GitSource(a.repo, a.commit, rules).read(a.name))
            return 0
        else:
            result = prove(a.repo, rules, a.parent, a.commit)
    except (LayoutError, json.JSONDecodeError, OSError, subprocess.TimeoutExpired) as e:
        print(json.dumps({'ok': False, 'error': str(e)}, ensure_ascii=False),
              file=sys.stderr if a.cmd == 'blob' else sys.stdout)
        return 1
    print(json.dumps({'ok': True, 'result': result}, ensure_ascii=False, indent=1))
    return 0 if a.cmd != 'prove' or (result['equal'] and result['complete']) else 2


if __name__ == '__main__':
    sys.exit(main())
