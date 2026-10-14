#!/usr/bin/env python3
"""Source-only fixed actual986 reception. Never imports the collected application."""
import ast
import hashlib
import json
import os
from pathlib import PurePosixPath
import re
import signal
import stat
import symtable
import sys
import time


MAIN_PATH = "/opt/quant-fabric/06_services/cloud-hub-api/main.py"
MAIN_SHA256 = "9861abdc43e0042c0dcbfa2a2923dbef095164f05647ca7153e1dd534cc3beba"
ALLOWED_ROOT = "/opt/quant-fabric"
SOURCE_BOUND = 1048576
OUTPUT_BOUND = 524288
SECONDS = 10.0
MODULE = "deterministic_preengine_snapshot"
FUNCTIONS = ("claim_task_atomically", "renew_worker_task_lease")
CONSTANTS = ("TERMINAL_TASK_STATUSES", "STATE_STALE_TASK_STATUSES")
READER_FUNCTIONS = ("task_snapshot", "node_snapshot")
DEFINITION_PINS = {
    "MAIN_SOURCE_READ_DEFINITION.json": "357b6aa49c3e960346207c2280b10636b4ba214d250fffde0346f7ce6a0b58a6",
    "MAIN_READER_BINDING_READ_DEFINITION.json": "6851e67e9a1b6151fea58ff324c43e3a57b6fdb5a7910c0194db621c134a436f",
}


class Held(Exception):
    def __init__(self, code, **fields):
        self.record = {"code": code, **fields}


def check(deadline):
    if time.monotonic() >= deadline:
        raise Held("COMPLETION_DEADLINE", maximum_seconds=SECONDS)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def identity(st, directory=False):
    result = {"device": st.st_dev, "inode": st.st_ino, "mode": st.st_mode,
              "uid": st.st_uid, "gid": st.st_gid}
    if not directory:
        result.update(size=st.st_size, mtime_ns=st.st_mtime_ns, ctime_ns=st.st_ctime_ns)
    return result


class SourceFile:
    """Open each component relative to held plain-directory FDs; recheck all names."""
    def __init__(self, path, deadline, maximum=SOURCE_BOUND):
        self.path, self.deadline, self.maximum = path, deadline, maximum
        self.fds, self.links = [], []
        self.before = None
        try:
            check(deadline)
            if not path.startswith("/") or any(p in ("", ".", "..") for p in path.split("/")[1:]):
                raise Held("LEXICAL_PATH_INVALID", required_path=path)
            parts = path.split("/")[1:]
            if len(parts) > 64:
                raise Held("PATH_COMPONENT_BOUND", required_path=path)
            parent = os.open("/", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            self.fds.append(parent)
            for i, name in enumerate(parts):
                check(deadline)
                directory = i < len(parts) - 1
                before = os.stat(name, dir_fd=parent, follow_symlinks=False)
                if not (stat.S_ISDIR(before.st_mode) if directory else stat.S_ISREG(before.st_mode)):
                    raise Held("NONPLAIN_PATH_COMPONENT", required_path=path, component_index=i)
                flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                if directory:
                    flags |= os.O_DIRECTORY
                child = os.open(name, flags, dir_fd=parent)
                self.fds.append(child)
                if identity(before, directory) != identity(os.fstat(child), directory):
                    raise Held("OPEN_IDENTITY_CHANGED", required_path=path, component_index=i)
                self.links.append((parent, name, child, identity(before, directory), directory))
                parent = child
            self.fd = parent
            self.before = identity(os.fstat(self.fd))
            if self.before["size"] > maximum:
                raise Held("SOURCE_BYTE_BOUND", required_path=path, observed_bytes=self.before["size"], maximum_bytes=maximum)
            self.raw = self.read()
            self.digest = sha(self.raw)
            self.verify()
        except OSError as error:
            self.close()
            raise Held("SOURCE_IO_HELD", required_path=path, exception_class=type(error).__name__, errno=error.errno)
        except BaseException:
            self.close()
            raise

    def read(self):
        os.lseek(self.fd, 0, os.SEEK_SET)
        chunks, total = [], 0
        while True:
            check(self.deadline)
            part = os.read(self.fd, min(65536, self.maximum + 1 - total))
            if not part:
                break
            total += len(part)
            if total > self.maximum:
                raise Held("SOURCE_BYTE_BOUND", required_path=self.path, maximum_bytes=self.maximum)
            chunks.append(part)
        check(self.deadline)
        return b"".join(chunks)

    def verify(self):
        check(self.deadline)
        for i, (parent, name, fd, before, directory) in enumerate(self.links):
            if (identity(os.fstat(fd), directory) != before or
                    identity(os.stat(name, dir_fd=parent, follow_symlinks=False), directory) != before):
                raise Held("SOURCE_PATH_OR_OBJECT_CHANGED", required_path=self.path, component_index=i)
        after_raw = self.read()
        after = identity(os.fstat(self.fd))
        if after != self.before or sha(after_raw) != self.digest:
            raise Held("SOURCE_HASH_OR_STAT_CHANGED", required_path=self.path)
        check(self.deadline)
        return {"path": self.path, "bytes": len(self.raw), "sha256_before": self.digest,
                "sha256_after": sha(after_raw), "stat_before": self.before, "stat_after": after,
                "plain_ancestors_and_leaf": True, "stable": True}

    def close(self):
        for fd in reversed(self.fds):
            os.close(fd)
        self.fds = []


def assigned_names(node):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [node.name]
    if isinstance(node, (ast.Assign, ast.AnnAssign)):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        return [n.id for t in targets for n in ast.walk(t) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)]
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return [a.asname or (a.name.split(".")[0] if isinstance(node, ast.Import) else a.name) for a in node.names]
    return []


def module_index(tree):
    result = {}
    def visit(node):
        for name in assigned_names(node):
            result.setdefault(name, []).append(node)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            return
        for child in ast.iter_child_nodes(node):
            visit(child)
    for node in tree.body:
        visit(node)
    return result


class SourceAST:
    def __init__(self, raw, deadline):
        check(deadline)
        try:
            self.text = raw.decode("utf-8")
            self.tree = ast.parse(self.text)
            self.symbols = symtable.symtable(self.text, "source-only", "exec")
        except (UnicodeError, SyntaxError, ValueError, RecursionError) as error:
            raise Held("SOURCE_PARSE_HELD", exception_class=type(error).__name__)
        self.raw, self.deadline = raw, deadline
        self.lines = raw.splitlines(keepends=True)
        self.index = module_index(self.tree)
        if sum(1 for _ in ast.walk(self.tree)) > 180000:
            raise Held("AST_NODE_BOUND")
        check(deadline)

    def segment(self, node, raw=True):
        check(self.deadline)
        first = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
        start_col = node.col_offset
        if first != node.lineno:
            start_col = min(d.col_offset - 1 for d in node.decorator_list if d.lineno == first)
        # AST columns are UTF8 byte offsets, not Python string character offsets.
        if first == node.end_lineno:
            part = self.lines[first - 1][start_col:node.end_col_offset]
        else:
            part = (self.lines[first - 1][start_col:] +
                    b"".join(self.lines[first:node.end_lineno - 1]) +
                    self.lines[node.end_lineno - 1][:node.end_col_offset])
        result = {"start_lineno": first, "end_lineno": node.end_lineno,
                  "bytes": len(part), "sha256": sha(part),
                  "ast_sha256": sha(ast.dump(node, include_attributes=False).encode("utf-8"))}
        if raw:
            result["source_utf8"] = part.decode("utf-8")
        return result

    def unique(self, name, kinds):
        nodes = self.index.get(name, [])
        if len(nodes) != 1 or not isinstance(nodes[0], kinds) or nodes[0] not in self.tree.body:
            raise Held("DEFINITION_ABSENT_NONUNIQUE_OR_CONDITIONAL", name=name, occurrences=len(nodes))
        return nodes[0]

    def globals(self, node):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            tables = [t for t in self.symbols.get_children() if t.get_name() == node.name and t.get_lineno() == node.lineno]
            if len(tables) != 1:
                raise Held("SYMBOL_TABLE_BINDING_MISSING", name=node.name)
            names = set()
            def visit(table):
                names.update(s.get_name() for s in table.get_symbols() if s.is_referenced() and s.is_global())
                for child in table.get_children():
                    visit(child)
            visit(tables[0])
            expressions = (list(node.decorator_list) + list(node.args.defaults) +
                           [n for n in node.args.kw_defaults if n is not None] +
                           [a.annotation for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs if a.annotation is not None])
            if node.returns is not None:
                expressions.append(node.returns)
            names.update(n.id for expr in expressions for n in ast.walk(expr) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load))
            return names
        return {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}

    def dependency_index(self, selected):
        names = set().union(*(self.globals(n) for n in selected)) if selected else set()
        result, seen = [], set()
        while names:
            check(self.deadline)
            name = min(names)
            names.remove(name)
            if name in seen:
                continue
            seen.add(name)
            if len(seen) > 1024:
                raise Held("DEPENDENCY_INDEX_BOUND", maximum_entries=1024)
            nodes = self.index.get(name, [])
            result.append({"name": name, "definitions": [self.segment(n, raw=False) for n in nodes]})
            # Follow source-defined helpers statically; never emit their bodies or evaluate them.
            for node in nodes:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    names.update(self.globals(node) - seen)
        return result


def dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = dotted(node.value)
        return base + "." + node.attr if base else ""
    return ""


class PathSyntax:
    """A closed syntax recognizer, not Python evaluation or default-env substitution."""
    def __init__(self, source, physical_path):
        self.source, self.path = source, physical_path
        self.used = set()
        self.stack = set()

    def parse(self, node):
        check(self.source.deadline)
        if isinstance(node, ast.Constant) and isinstance(node.value, (str, int)) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.Name):
            if node.id == "__file__":
                return self.path
            self.used.add(node.id)
            if node.id in self.stack:
                raise Held("READER_PATH_CONSTANT_CYCLE", name=node.id)
            found = self.source.index.get(node.id, [])
            if len(found) != 1 or found[0] not in self.source.tree.body or not isinstance(found[0], (ast.Assign, ast.AnnAssign)):
                raise Held("READER_PATH_CONSTANT_BINDING_MISSING", name=node.id, occurrences=len(found))
            self.stack.add(node.id)
            try:
                return self.parse(found[0].value)
            finally:
                self.stack.remove(node.id)
        if isinstance(node, ast.Call):
            if dotted(node.func) == "str" and len(node.args) == 1 and not node.keywords:
                if self.source.index.get("str"):
                    raise Held("STRING_CONSTRUCTOR_SHADOWED")
                return str(self.parse(node.args[0]))
            if dotted(node.func) in ("Path", "pathlib.Path") and len(node.args) == 1 and not node.keywords:
                # Reject shadowed constructors rather than trusting a name that resembles pathlib.
                name = dotted(node.func).split(".")[0]
                binding = self.source.index.get(name, [])
                valid = len(binding) == 1 and (
                    isinstance(binding[0], ast.ImportFrom) and binding[0].module == "pathlib" and
                    any(a.name == "Path" and (a.asname or a.name) == name for a in binding[0].names) or
                    isinstance(binding[0], ast.Import) and any(a.name == "pathlib" and (a.asname or a.name) == name for a in binding[0].names))
                if not valid:
                    raise Held("PATH_CONSTRUCTOR_BINDING_UNPROVEN", name=name)
                return self.parse(node.args[0])
            if isinstance(node.func, ast.Attribute) and node.func.attr in ("resolve", "absolute") and not node.args and not node.keywords:
                return self.parse(node.func.value)
            raise Held("READER_PATH_DYNAMIC_EXPRESSION", expression_identity=self.source.segment(node, raw=False))
        if isinstance(node, ast.Attribute) and node.attr == "parent":
            value = self.parse(node.value)
            if not isinstance(value, str) or not value.startswith("/"):
                raise Held("READER_PARENT_NOT_ABSOLUTE_PATH")
            return str(PurePosixPath(value).parent)
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute) and node.value.attr == "parents":
            value, index = self.parse(node.value.value), self.parse(node.slice)
            if not isinstance(value, str) or not value.startswith("/") or not isinstance(index, int) or not 0 <= index < min(16, len(PurePosixPath(value).parents)):
                raise Held("READER_PARENT_INDEX_BOUND")
            return str(PurePosixPath(value).parents[index])
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            left, right = self.parse(node.left), self.parse(node.right)
            if not isinstance(left, str) or not isinstance(right, str) or right.startswith("/") or any(p in ("", ".", "..") for p in right.split("/")):
                raise Held("READER_PATH_JOIN_UNPROVEN")
            return str(PurePosixPath(left) / right)
        raise Held("READER_PATH_DYNAMIC_EXPRESSION", expression_identity=self.source.segment(node, raw=False))


def path_constant_safe(node):
    sensitive = re.compile(r"secret|password|credential|token|private[_-]?key", re.I)
    for part in ast.walk(node):
        if isinstance(part, ast.Name) and sensitive.search(part.id):
            return False
        if isinstance(part, ast.Constant) and isinstance(part.value, str) and sensitive.search(part.value):
            return False
    return True


def reader_binding(source, main_path, allowed_root):
    imports = [n for n in ast.walk(source.tree) if isinstance(n, ast.ImportFrom) and n.module == MODULE]
    setups = [n for n in ast.walk(source.tree) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)
              and dotted(n.value.func) in ("sys.path.insert", "sys.path.append", "sys.path.extend")]
    result = {"import_segments": [source.segment(n) for n in imports],
              "search_path_segments": [source.segment(n) for n in setups],
              "path_or_pin_constant_segments": [], "dependency_index": source.dependency_index(imports + setups),
              "actual_loaded_reader_identity": "UNVERIFIED_DISK_SOURCE_CANNOT_PROVE_IMPORT",
              "installation_source_acceptance_index_row": {"status": "MISSING", "code": "NO_STATIC_EXACT_INDEX_ROW_BINDING_REQUESTED_OR_OBSERVED"}}
    resolver = PathSyntax(source, main_path)
    missing = None
    try:
        if not imports or any(n.level != 0 or any(a.name not in READER_FUNCTIONS for a in n.names) for n in imports):
            raise Held("READER_IMPORT_BINDING_MISSING_OR_UNSUPPORTED", occurrences=len(imports))
        # Only unconditional source-owned front insertion establishes this source-path reconstruction.
        if len(setups) != 1 or setups[0] not in source.tree.body:
            raise Held("READER_SEARCH_PATH_NONUNIQUE_OR_CONDITIONAL", occurrences=len(setups))
        call = setups[0].value
        if dotted(call.func) != "sys.path.insert" or len(call.args) != 2 or call.keywords or not isinstance(call.args[0], ast.Constant) or call.args[0].value != 0:
            raise Held("READER_SEARCH_PATH_NOT_OWNED_FRONT_INSERTION")
        sys_binding = source.index.get("sys", [])
        if len(sys_binding) != 1 or not isinstance(sys_binding[0], ast.Import) or not any(a.name == "sys" and not a.asname for a in sys_binding[0].names):
            raise Held("SYS_MODULE_BINDING_UNPROVEN")
        if any(n.lineno < setups[0].lineno for n in imports):
            raise Held("READER_IMPORT_PRECEDES_PATH_SELECTION")
        root = resolver.parse(call.args[1])
        if not isinstance(root, str) or not root.startswith("/") or any(p in ("", ".", "..") for p in root.split("/")[1:]):
            raise Held("READER_PATH_NOT_STATIC_ABSOLUTE")
        path = root + "/" + MODULE + ".py"
        if not PurePosixPath(path).is_relative_to(PurePosixPath(allowed_root)):
            raise Held("READER_PATH_OUTSIDE_SOURCE_TREE", required_path=path)
        # Rebinding sys.path/sys.modules makes even this reconstruction ambiguous.
        for node in ast.walk(source.tree):
            if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.Delete)):
                targets = getattr(node, "targets", [getattr(node, "target", None)])
                if any(dotted(t).startswith(("sys.path", "sys.modules", "sys.meta_path")) or
                       isinstance(t, ast.Subscript) and dotted(t.value).startswith(("sys.path", "sys.modules", "sys.meta_path")) for t in targets if t is not None):
                    raise Held("READER_IMPORT_SELECTION_MUTATED")
        result.update(selected_source_path=path, qualification="STATIC_SOURCE_PATH_RECONSTRUCTION_ONLY_NOT_LOADED")
    except Held as error:
        missing = error.record
    # Export only the relevant source-owned defining expressions, never a generic global RHS.
    relevant = set(resolver.used)
    for name, nodes in source.index.items():
        if re.search(r"(?:preengine|reader|snapshot).*(?:path|sha|hash|pin)|(?:path|sha|hash|pin).*(?:preengine|reader|snapshot)", name, re.I):
            relevant.add(name)
        if any(isinstance(n, (ast.Assign, ast.AnnAssign)) and any(
                isinstance(v, ast.Constant) and isinstance(v.value, str) and MODULE in v.value
                for v in ast.walk(n.value)) for n in nodes if not isinstance(n, ast.AnnAssign) or n.value is not None):
            relevant.add(name)
    pending = set(relevant)
    seen = set()
    while pending:
        name = min(pending)
        pending.remove(name)
        if name in seen:
            continue
        seen.add(name)
        if len(seen) > 64:
            raise Held("PATH_CONSTANT_INDEX_BOUND")
        for node in source.index.get(name, []):
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                if path_constant_safe(node):
                    result["path_or_pin_constant_segments"].append({"name": name, **source.segment(node)})
                else:
                    result["path_or_pin_constant_segments"].append({"name": name, "raw_source_withheld": True, **source.segment(node, raw=False)})
                if node.value is not None:
                    pending.update(n.id for n in ast.walk(node.value) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in source.index)
    result["source_owned_guard_expression_segments"] = []
    for node in ast.walk(source.tree):
        if isinstance(node, (ast.If, ast.Assert)):
            expression = node.test
            names = {n.id for n in ast.walk(expression) if isinstance(n, ast.Name)}
            if names & relevant:
                result["source_owned_guard_expression_segments"].append(source.segment(expression, raw=path_constant_safe(expression)))
    if missing:
        result["explicit_missing_binding"] = missing
    return result


def collect(main_path, expected_sha, allowed_root, deadline):
    # Direct arguments are an author-fixture seam. The executable CLI has no overrides.
    packet = {"schema": "actual986_source_only_reception_r1", "status": "HELD",
              "definition_pins": DEFINITION_PINS, "actual_loaded_api_identity": "UNVERIFIED",
              "effects": {"application_import": False, "evaluation": False, "database_read": False,
                          "endpoint": False, "environment_read": False, "production_write": False},
              "missing": []}
    files = []
    try:
        main = SourceFile(main_path, deadline)
        files.append(main)
        packet["main_source"] = main.verify()
        packet["main_source"]["expected_sha256"] = expected_sha
        packet["main_source"]["source_match"] = main.digest == expected_sha
        if main.digest != expected_sha:
            raise Held("MAIN_SOURCE_PIN_MISMATCH", required_path=main_path)
        source = SourceAST(main.raw, deadline)
        selected = []
        packet["definitions"] = {}
        for name in FUNCTIONS + CONSTANTS:
            try:
                kinds = (ast.FunctionDef, ast.AsyncFunctionDef) if name in FUNCTIONS else (ast.Assign, ast.AnnAssign)
                node = source.unique(name, kinds)
                selected.append(node)
                packet["definitions"][name] = source.segment(node)
            except Held as error:
                packet["missing"].append(error.record)
        packet["dependency_index"] = source.dependency_index(selected)
        binding = reader_binding(source, main_path, allowed_root)
        packet["reader_binding"] = binding
        if "explicit_missing_binding" in binding:
            packet["missing"].append(binding["explicit_missing_binding"])
        else:
            reader = SourceFile(binding["selected_source_path"], deadline)
            files.append(reader)
            packet["reader_source"] = reader.verify()
            reader_ast = SourceAST(reader.raw, deadline)
            reader_selected = []
            packet["reader_definitions"] = {}
            for name in READER_FUNCTIONS:
                try:
                    node = reader_ast.unique(name, (ast.FunctionDef, ast.AsyncFunctionDef))
                    reader_selected.append(node)
                    packet["reader_definitions"][name] = reader_ast.segment(node)
                except Held as error:
                    packet["missing"].append(error.record)
            packet["reader_helper_identity_index"] = reader_ast.dependency_index(reader_selected)
        for opened in files:
            receipt = opened.verify()
            packet["main_source" if opened is main else "reader_source"].update(receipt)
        check(deadline)
        packet["status"] = "SOURCE_PACKET_WITH_EXPLICIT_MISSING" if packet["missing"] else "SOURCE_PACKET_ONLY_NOT_LOADED_IDENTITY_OR_AUTHORITY"
    except Held as error:
        packet["missing"].append(error.record)
    except OSError as error:
        packet["missing"].append({"code": "SOURCE_IO_HELD", "exception_class": type(error).__name__, "errno": error.errno,
                                  "required_path": getattr(error, "filename", None) or main_path})
    except (TypeError, ValueError, RecursionError) as error:
        packet["missing"].append({"code": "STATIC_PROJECTION_HELD", "exception_class": type(error).__name__})
    finally:
        for opened in reversed(files):
            opened.close()
    return packet


def encode(packet):
    raw = (json.dumps(packet, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
    if len(raw) > OUTPUT_BOUND:
        packet["status"] = "HELD"
        raw = (json.dumps({"schema": packet["schema"], "status": "HELD", "missing": [{"code": "OUTPUT_BYTE_BOUND", "required_bytes": len(raw), "maximum_bytes": OUTPUT_BOUND}],
                           "source_segments_exported": False, "actual_loaded_api_identity": "UNVERIFIED"}, separators=(",", ":")) + "\n").encode("ascii")
    return raw


def main():
    if len(sys.argv) != 1:
        sys.stdout.buffer.write(encode({"schema": "actual986_source_only_reception_r1", "status": "HELD", "missing": [{"code": "CLI_OVERRIDES_FORBIDDEN"}]}))
        return 2
    started = time.monotonic()
    deadline = started + SECONDS
    def timeout(_signum, _frame):
        raise Held("COMPLETION_DEADLINE", maximum_seconds=SECONDS)
    signal.signal(signal.SIGALRM, timeout)
    signal.setitimer(signal.ITIMER_REAL, SECONDS)
    try:
        packet = collect(MAIN_PATH, MAIN_SHA256, ALLOWED_ROOT, deadline)
        check(deadline)
        packet["elapsed_seconds"] = round(time.monotonic() - started, 6)
        raw = encode(packet)
        check(deadline)
    except Held as error:
        packet = {"schema": "actual986_source_only_reception_r1", "status": "HELD", "missing": [error.record], "actual_loaded_api_identity": "UNVERIFIED"}
        raw = encode(packet)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    sys.stdout.buffer.write(raw)
    return 0 if packet["status"].startswith("SOURCE_PACKET") else 2


if __name__ == "__main__":
    raise SystemExit(main())
