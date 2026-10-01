"""Pinned mechanical package successor. No dispatch or production mutation."""
import ast
import base64
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile
from context import B, run

P = B / "publication114"
NAME = "local-worker-client_windows_v1"
PREVIOUS = B.parent / "continuation-20260913/publication113"
OLD_PINS = {"archive": "4e468de79ca37a0146ccf833e51e0eded88247fa592d9aa966728cbafb72feb3",
            "manifest": "69863c0a62d6e382f9cb050188cc40448bb545ead9f06f2ec99a56fb66857a73",
            "source": "b5efc8e0f95b043362fa330464706c784f70d79323174570ec5bb6cbda0e3b03"}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def enc(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def freeze(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        assert path.read_bytes() == raw, path
    else:
        with path.open("xb") as handle:
            handle.write(raw)


def collect():
    data = run("PINS=" + repr(OLD_PINS) + r'''
import base64,hashlib,json
from pathlib import Path
P=Path('/opt/quant-fabric/11_packages');n='local-worker-client_windows_v1'
a=(P/(n+'.zip')).read_bytes();m=(P/(n+'_manifest.json')).read_bytes()
assert hashlib.sha256(a).hexdigest()==PINS['archive']
assert hashlib.sha256(m).hexdigest()==PINS['manifest']
manifest=json.loads(m)
for row in manifest['files']:
 assert hashlib.sha256((P/n/row['path']).read_bytes()).hexdigest()==row['sha256']
print(json.dumps({'archive':base64.b64encode(a).decode(),'manifest':base64.b64encode(m).decode()}))
''')
    for kind in ("archive", "manifest"):
        suffix = ".zip" if kind == "archive" else "_manifest.json"
        freeze(P / "worker-v113" / (NAME + "_v113" + suffix), base64.b64decode(data[kind]))
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(data["archive"]))) as archive:
        for name in archive.namelist():
            assert Path(name).name == name
            freeze(P / "worker-v113" / name, archive.read(name))
    print(json.dumps({"fresh_preimage": OLD_PINS}))


def build():
    base, target = P / "worker-v113", P / "worker-v114"
    old_manifest = (base / (NAME + "_v113_manifest.json")).read_bytes()
    old_archive = (base / (NAME + "_v113.zip")).read_bytes()
    assert sha(old_manifest) == OLD_PINS["manifest"] and sha(old_archive) == OLD_PINS["archive"]
    with zipfile.ZipFile(io.BytesIO(old_archive)) as archive:
        old = {name: archive.read(name) for name in archive.namelist()}
    new = dict(old)
    client = old["local_worker_client.py"].decode()
    replacements = {
        'VERSION = "1.1.23.113"': 'VERSION = "1.1.23.114"',
        '            "freqtrade_original_export_recovery",':
            '            "freqtrade_original_export_recovery", "research_paired_calibration", "research_paired_result_recovery",',
        '        static_capabilities = [':
            '        static_capabilities = [\n            "research_paired_calibration_v1",',
        '            elif normalized_type == "freqtrade_original_export_recovery":':
            '            elif normalized_type == "research_paired_calibration":\n'
            '                from qf_paired_worker import execute\n'
            '                return execute(self, task)\n'
            '            elif normalized_type == "research_paired_result_recovery":\n'
            '                from qf_paired_worker import recover\n'
            '                return recover(self, task)\n'
            '            elif normalized_type == "freqtrade_original_export_recovery":',
    }
    for before, after in replacements.items():
        assert client.count(before) == 1, before
        client = client.replace(before, after)
    new["local_worker_client.py"] = client.encode()
    for name, path in {
        "deepseek_harness_canary.py": B / "routing/deepseek_harness_canary.py",
        "qf_paired_worker.py": B / "worker/qf_paired_worker.py",
        "qf_paired_calibration.py": B / "paired/qf_paired_calibration.py",
    }.items():
        new[name] = path.read_bytes()
    assert sha(old["deepseek_harness_canary.py"]) == "e55994cd25bed0bbfd25f32d6cbdd67f2fe83a474e9d217763ca7324921ca9db"
    assert len(new) == 24 and set(old) <= set(new)
    changed = {n for n in new if old.get(n) != new[n]}
    assert changed == {"local_worker_client.py", "deepseek_harness_canary.py", "qf_paired_calibration.py", "qf_paired_worker.py"}
    for name, raw in new.items():
        if name.endswith(".py"):
            compile(raw, name, "exec")
        freeze(target / name, raw)
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, raw in sorted(new.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 9, 13, 0, 0, 0))
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o100644 << 16
            archive.writestr(info, raw)
    package = stream.getvalue()
    before = json.loads(old_manifest)
    manifest = dict(before)
    stamp = P / "build-time.json"
    if not stamp.exists():
        freeze(stamp, enc({"generated_at": datetime.now(timezone.utc).isoformat()}))
    generated_at = json.loads(stamp.read_bytes())["generated_at"]
    for key in ("worker_version", "current_worker_version"):
        manifest[key] = "V1.1.23.114"
    manifest.update(manifest_id=NAME + "_V1.1.23.114", generated_at=generated_at, updated_at=generated_at,
        source_hash=sha(new["local_worker_client.py"]), package_hash=sha(package), zip_sha256=sha(package),
        package_size_bytes=len(package), files=[{"path": n, "sha256": sha(raw)} for n, raw in sorted(new.items())],
        based_on_local_release={"version": "1.1.23.113", **OLD_PINS},
        rollback={"scope": "retained 113 via formal updater, no direct Windows mutation", **OLD_PINS})
    for key in ("capabilities", "runtime_capabilities"):
        manifest[key] = sorted(set(before.get(key, [])) | {"research_paired_calibration_v1"})
    raw_manifest = enc(manifest) + b"\n"
    receipt = {"source_sha256": manifest["source_hash"], "package_sha256": sha(package),
               "manifest_sha256": sha(raw_manifest), "manifest_identity_sha256": sha(enc(manifest)),
               "package_members": len(new), "independent_acceptance": False}
    raw_receipt = enc(receipt) + b"\n"
    freeze(target / (NAME + "_v114.zip"), package)
    freeze(target / (NAME + "_v114_manifest.json"), raw_manifest)
    freeze(target / "CAS_RECEIPT.json", raw_receipt)
    pins = {113: OLD_PINS, 114: {"archive": sha(package), "manifest": sha(raw_manifest),
                               "source": manifest["source_hash"]}}
    original = (PREVIOUS / "publish_worker_v113.py").read_text()
    source = original.replace("113", "114").replace("112", "113")
    source = source.replace('== 22, "receipt_member_count"', '== 24, "receipt_member_count"')
    source = source.replace('require(set(current.members) == set(new.members), "unexpected_member_removal")',
        'require(set(new.members) - set(current.members) == {"qf_paired_worker.py", "qf_paired_calibration.py"}\n'
        '                and set(current.members) <= set(new.members), "unexpected_member_delta")')
    tree, lines = ast.parse(source), source.splitlines(keepends=True)
    for node in reversed(tree.body):
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            key = node.targets[0].id
            if key in ("PINS", "RECEIPT_SHA"):
                value = pins if key == "PINS" else sha(raw_receipt)
                lines[node.lineno - 1:node.end_lineno] = [key + " = " + repr(value) + "\n"]
    freeze(P / "publish_worker_v114.py", "".join(lines).encode())
    tests = (PREVIOUS / "test_publication113.py").read_text().replace("113", "114").replace("112", "113")
    tests = tests.replace('result["members"], 22)', 'result["members"], 24)')
    # The legacy main block publishes its own report tree. Keep only its actual
    # unittest fixtures; main integration owns this successor's frozen evidence.
    tests = tests.split('if __name__ == "__main__":', 1)[0]
    freeze(P / "test_publication114.py", tests.encode())
    freeze(P / "build-receipt.json", enc({"base": OLD_PINS, "target": pins[114],
        "publisher_base_sha256": sha(original.encode()), "receipt_sha256": sha(raw_receipt),
        "changed_members": sorted(changed), "published": False}) + b"\n")
    print(json.dumps(receipt))


if __name__ == "__main__":
    {"collect": collect, "build": build}[sys.argv[1]]()
