"""Narrow fixed-board artifact delivery on the original authenticated GET."""
import asyncio
import ast
import hashlib
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
REPO = Path(os.environ.get("QF_BOARD_REPO", ROOT))
BASE = Path(os.environ.get("QF_BOARD_BASE", ROOT))
sys.path[:0] = [str(REPO), str(REPO / "tests")]
def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec); spec.loader.exec_module(value)
    return value
read = module("board_delivery_read_candidate", BASE / "executor/read_projection_v1.py")
from test_read_projection_v1 import Fixtures, FastAPI, Ed25519PrivateKey, NOW, COMMIT, http
api = module("board_delivery_api_candidate", BASE / "executor/api_v1.py") if FastAPI is not None else None
from producer.contract_v1 import ContractError

BOARD_ROOT = "core" if (BASE / "core").is_dir() else "producer/windows_runtime"
BOARD = {"board.py": BOARD_ROOT + "/dashboard/board.py",
         "view_contract.py": BOARD_ROOT + "/dashboard/view_contract.py",
         "board_release_v1.json": "board_release_v1.json"}

def explicit_a0_preparation():
    return (os.environ.get("QF_BOARD_A0_PREPARATION") == "1"
            and not (BASE / "core").exists()
            and not (BASE / "core").is_symlink()
            and hashlib.sha256((BASE / "executor/api_v1.py").read_bytes()).hexdigest()
            == "6400d926f0142a2c9cba8182fdfbf08483ae70af688ecffc7af1f2ada00976d8")

class FixedBoardNames(unittest.TestCase):
    def test_exact_three_names_no_private_or_arbitrary_path(self):
        self.assertEqual(len(read.ARTIFACT_NAMES), 39)
        self.assertTrue({"outbox_fairness_v1.zip", "outbox_fairness_v1.json"} <= read.ARTIFACT_NAMES)
        self.assertIn("cost_quote_runtime_v2.zip", read.ARTIFACT_NAMES)
        self.assertIn("l0_downstream_runtime_v1.zip", read.ARTIFACT_NAMES)
        self.assertIn("state_runtime_v1.zip", read.ARTIFACT_NAMES)
        self.assertIn("cost_runtime_v1.zip", read.ARTIFACT_NAMES)
        self.assertIn("l0_runtime_component_v1.zip", read.ARTIFACT_NAMES)
        self.assertIn("continuing_runtime_component_v1.zip", read.ARTIFACT_NAMES)
        self.assertIn("history_runtime_component_v1.zip", read.ARTIFACT_NAMES)
        self.assertIn("feedback_state_component_v1.zip", read.ARTIFACT_NAMES)
        self.assertIn("r41_runtime_policy_v1.json", read.ARTIFACT_NAMES)
        self.assertTrue(set(BOARD) <= read.ARTIFACT_NAMES)
        self.assertTrue({"PIPELINE.md", "producer_core_v1.zip"} <= read.ARTIFACT_NAMES)
        self.assertFalse({"board_config.json", "board_state.json", "keys", "../board.py"} & read.ARTIFACT_NAMES)

    def test_mapping_is_fixed_paths_behind_separate_opt_in(self):
        tree = ast.parse((BASE / "executor/api_v1.py").read_bytes())
        blocks = [n for n in ast.walk(tree) if isinstance(n, ast.If)
                  and "QF_READONLY_BOARD_DELIVERY_V1" in ast.unparse(n.test)]
        self.assertEqual(len(blocks), 1)
        update = blocks[0].body[0].value
        helpers = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_board_artifacts"]
        if not helpers:
            self.assertTrue(explicit_a0_preparation(), "terminal_board_helper_required")
            # Only the explicitly selected, exact A0 preparation source qualifies.
            names = [ast.literal_eval(k) for k in update.args[0].keys]
            self.assertEqual(set(names), set(BOARD))
            paths = [ast.unparse(v) for v in update.args[0].values]
            self.assertEqual(paths, ["release / " + repr(v) for v in BOARD.values()])
            return
        self.assertEqual(len(blocks[0].body), 2)
        selection, update_statement = blocks[0].body
        self.assertEqual(ast.unparse(selection), "board_artifacts = _board_artifacts(release)")
        self.assertEqual(ast.unparse(update_statement.value.func), "artifacts.update")
        mapping = update_statement.value.args[0]
        self.assertIsInstance(mapping, ast.Dict)
        self.assertEqual({ast.literal_eval(k): ast.unparse(v) for k, v in zip(mapping.keys, mapping.values)},
                         {name: "board_artifacts[" + repr(name) + "]" for name in BOARD})
        namespace = {"Path": Path}
        exec(compile(ast.Module(body=helpers, type_ignores=[]), "fixed-board-helper", "exec"), namespace)
        select = namespace["_board_artifacts"]
        with tempfile.TemporaryDirectory() as directory:
            release = Path(directory)
            with self.assertRaisesRegex(ValueError, "layout"):
                select(release)
            for layout in ("core", "producer/windows_runtime"):
                root = release / layout
                (root / "dashboard").mkdir(parents=True)
                board = root / "dashboard/board.py"
                view = root / "dashboard/view_contract.py"
                board.write_bytes(b"SYNTHETIC-board")
                with self.assertRaisesRegex(ValueError, "file"):
                    select(release)
                view.write_bytes(b"SYNTHETIC-view")
                result = select(release)
                self.assertEqual(result, {"board.py": board, "view_contract.py": view,
                    "board_release_v1.json": release / "board_release_v1.json"})
                view.unlink(); view.symlink_to(board)
                with self.assertRaisesRegex(ValueError, "symlink"):
                    select(release)
                view.unlink(); view.write_bytes(b"SYNTHETIC-view")
                other = release / ("producer/windows_runtime" if layout == "core" else "core")
                other.mkdir(parents=True)
                with self.assertRaisesRegex(ValueError, "layout"):
                    select(release)
                other.rmdir()
                view.unlink(); board.unlink(); (root / "dashboard").rmdir(); root.rmdir()
            (release / "core").symlink_to(release / "producer/windows_runtime", target_is_directory=True)
            with self.assertRaisesRegex(ValueError, "symlink"):
                select(release)


@unittest.skipIf(FastAPI is None or Ed25519PrivateKey is None,
                 "UNVERIFIED: existing FastAPI/crypto required for actual GET")
class FixedBoardGET(Fixtures, unittest.TestCase):
    def setUp(self):
        self.setup_fixture()
        target = self.root / "14_ledgers/research_intake_v1/intake.sqlite3"
        target.parent.mkdir(parents=True); self.db.rename(target); self.db = target
        with sqlite3.connect(target) as conn:
            conn.execute("UPDATE producers SET producer='local-01-qfthin'")
        self.seen = []

    def tearDown(self): self.tmp.cleanup()

    def envelope(self, *args, **changes):
        changes.setdefault("generated_at", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        return super().envelope(*args, **changes)

    def app(self, enabled):
        app = FastAPI()
        def frozen(path):
            self.seen.append(Path(path))
            if Path(path).name == "source_file_policy.json":
                return json.dumps({"schema_version": 1, "policy_state": "AWAITING_INVENTORY",
                    "producer_id": "local-01-qfthin", "source_commit": COMMIT,
                    "inventory_sha256": "", "generated_at": "2026-10-23T11:00:00Z",
                    "expires_at": "2026-10-24T11:00:00Z", "files": {}, "entrypoints": []}).encode()
            return ("SYNTHETIC-fixed:" + Path(path).name).encode()
        env = {"QF_RESEARCH_READ_V1": "1", "QF_RESEARCH_ENGINEERING_V1": "1",
               "QF_PRODUCER_CORE_DELIVERY_V1": "1", "QF_RESEARCH_READ_SOURCE_COMMIT": COMMIT,
               "QF_READONLY_BOARD_DELIVERY_V1": "1" if enabled else "0"}
        with patch.dict(os.environ, env), patch.dict(sys.modules, {"executor.read_projection_v1": read}), \
                patch.object(read, "_file_snapshot", side_effect=frozen):
            # Only fixed-artifact IO is replaced. Actual API/routers, SQLite,
            # Ed25519 signature checks and ASGI responses execute unchanged.
            api.attach(app, self.root)
        return app

    def test_r41_policy_keeps_board_separate_and_adds_only_three_board_gets(self):
        for enabled in (False, True):
            app = self.app(enabled)
            code, raw, _ = asyncio.run(http(app, "/api/research/artifacts"))
            self.assertEqual(code, 200)
            index = json.loads(raw)
            # The bounded R41 Core policy is not a fourth board file.
            self.assertEqual(len(index["files"]), 29 if enabled else 26)
            self.assertIn("r41_runtime_policy_v1.json", index["files"])
            self.assertEqual(set(index["files"]) & set(BOARD), set(BOARD) if enabled else set())
            for name in BOARD if enabled else ():
                row = index["files"][name]
                self.assertEqual(asyncio.run(http(app, row["url"]))[0], 401)
                envelope = self.envelope(path=row["url"], producer_id="local-01-qfthin")
                code, body, _ = asyncio.run(http(app, row["url"], envelope=envelope))
                self.assertEqual((code, body), (200, ("SYNTHETIC-fixed:" + Path(BOARD[name]).name).encode()))
            rejected = "/api/research/artifacts/" + COMMIT + "/board_config.json"
            self.assertEqual(asyncio.run(http(app, rejected, envelope=self.envelope(
                path=rejected, producer_id="local-01-qfthin")))[0], 404)

    def test_new_name_keeps_original_50kb_and_exact_allowlist_boundaries(self):
        big = self.root / "board.py"; big.write_bytes(b"x" * 50_001)
        with self.assertRaisesRegex(ContractError, "file_boundary"):
            read.attach_read_routes(FastAPI(), self.db, producer_id="local-01-qfthin",
                artifact_files={"board.py": big}, source_commit=COMMIT)
        with self.assertRaisesRegex(ContractError, "allowlist"):
            read.attach_read_routes(FastAPI(), self.db, producer_id="local-01-qfthin",
                artifact_files={"board_config.json": big}, source_commit=COMMIT)

    def test_actual_signed_get_reads_each_fixed_release_layout_and_rejects_dual(self):
        if not hasattr(api, "_board_artifacts"):
            if explicit_a0_preparation():
                self.skipTest("explicit A0 preparation: selector belongs to the second layer")
            self.fail("terminal_board_helper_required")
        snapshot = read._file_snapshot
        for layout in ("core", "producer/windows_runtime"):
            with self.subTest(layout=layout):
                release = self.root / ("release-" + layout.replace("/", "-"))
                sources = {"board.py": release / layout / "dashboard/board.py",
                    "view_contract.py": release / layout / "dashboard/view_contract.py",
                    "board_release_v1.json": release / "board_release_v1.json"}
                expected = {name: ("SYNTHETIC-real-fixed:" + layout + ":" + name).encode()
                            for name in sources}
                for name, path in sources.items():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(expected[name])
                env = {"QF_RESEARCH_READ_V1": "1", "QF_RESEARCH_ENGINEERING_V1": "0",
                    "QF_PRODUCER_CORE_DELIVERY_V1": "0", "QF_RESEARCH_READ_SOURCE_COMMIT": COMMIT,
                    "QF_READONLY_BOARD_DELIVERY_V1": "1"}
                def frozen(path):
                    return snapshot(path) if Path(path) in sources.values() else b"SYNTHETIC-other-fixed"
                def attach():
                    app = FastAPI()
                    with patch.dict(os.environ, env), patch.dict(sys.modules, {"executor.read_projection_v1": read}), \
                            patch.object(api, "__file__", str(release / "executor/api_v1.py")), \
                            patch.object(read, "_file_snapshot", side_effect=frozen):
                        api.attach(app, self.root)
                    return app
                app = attach()
                self.assertEqual(app.state.research_read_status, "READY")
                code, raw, _ = asyncio.run(http(app, "/api/research/artifacts"))
                self.assertEqual(code, 200)
                index = json.loads(raw)
                self.assertEqual(set(index["files"]) & set(BOARD), set(BOARD))
                for name in sources:
                    url = index["files"][name]["url"]
                    self.assertEqual(asyncio.run(http(app, url))[0], 401)
                    signed = self.envelope(path=url, producer_id="local-01-qfthin")
                    code, raw, _ = asyncio.run(http(app, url, envelope=signed))
                    self.assertEqual((code, raw), (200, expected[name]))
                other = release / ("producer/windows_runtime" if layout == "core" else "core")
                other.mkdir(parents=True)
                rejected = attach()
                self.assertEqual(rejected.state.research_read_status, "UNAVAILABLE_CHECK_FIXED_RELEASE")
                self.assertEqual(asyncio.run(http(rejected, "/api/research/artifacts"))[0], 404)


if os.environ.get("QF_REQUIRE_ASGI") == "1" and (FastAPI is None or Ed25519PrivateKey is None):
    raise RuntimeError("required_ASGI_runtime_unavailable")
if __name__ == "__main__": unittest.main()
