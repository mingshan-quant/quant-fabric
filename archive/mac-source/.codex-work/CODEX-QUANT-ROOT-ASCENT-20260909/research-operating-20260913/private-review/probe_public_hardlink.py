"""Exact public endpoint body, isolated synthetic hardlink, no live API."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "private-artifact/candidate/06_services/cloud-hub-api/main.py"


class HTTPException(Exception):
    def __init__(self, status_code, detail):
        self.status_code, self.detail = status_code, detail


def main():
    source = SOURCE.read_bytes()
    node = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef)
                and n.name == "research_artifact_download")
    node.decorator_list = []
    tree = ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[]))
    with tempfile.TemporaryDirectory(prefix="synthetic-hardlink-", dir=HERE) as temp:
        root = Path(temp)
        private = root / "private" / ("a" * 64)
        private.mkdir(parents=True)
        original = private / "qf_research_artifact_synthetic_private.json"
        content = b'{"fixture":"SYNTHETIC_PRIVATE_NO_MARKET_DATA"}\n'
        original.write_bytes(content)
        public = root / "qf_research_artifact_public_alias.json"
        os.link(original, public)
        env = dict(Path=Path, re=re, hashlib=hashlib, HTTPException=HTTPException,
                   Response=lambda **kwargs: SimpleNamespace(**kwargs), RESEARCH_ARTIFACT_DIR=root)
        exec(compile(tree, str(SOURCE), "exec"), env)
        try:
            response = env["research_artifact_download"](public.name)
            leaked = response.content == content
            status = 200
        except HTTPException as exc:
            leaked, status = False, exc.status_code
        print(json.dumps({"source": str(SOURCE), "source_sha256": hashlib.sha256(source).hexdigest(),
                          "probe": "exact_public_function_body_not_ASGI", "status_code": status,
                          "private_hardlink_bytes_returned_unauthenticated": leaked,
                          "nlink": original.stat().st_nlink, "synthetic_only": True,
                          "production_writes": False, "real_credentials": False}))
        return int(leaked)


if __name__ == "__main__":
    raise SystemExit(main())
