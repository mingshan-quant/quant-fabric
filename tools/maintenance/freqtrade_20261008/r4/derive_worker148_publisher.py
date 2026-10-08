"""Derive the bounded R4 publisher without changing the publication protocol."""
import hashlib
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent
raw = (BASE / "publish_worker147_old_load_probe.py").read_bytes()
assert hashlib.sha256(raw).hexdigest() == "a7e09e85e95cde8234320d2656f25f4cb1167cbe968b9a9d3f6e89c5a10ec008"
build = json.loads((BASE / "worker148-candidate-build.json").read_bytes())
text = raw.decode()
changes = {
    'NEW_ZIP = "8e66b4dc1d8ce26b15fa1218a351a82f2ab874bffb7223a759caa58f4cf4881d"': 'NEW_ZIP = "' + build["package_sha256"] + '"',
    'NEW_MANIFEST = "d0a4c8efa5384c1f2ff554f6576bb4ec7d33ce95ec8bcfca90834d16e7f8a106"': 'NEW_MANIFEST = "' + build["manifest_sha256"] + '"',
    'NEW_SOURCE = "4ac929a97d5617f154cd62217944472a10b4c38336f4c19403cb51fdcaedf182"': 'NEW_SOURCE = "' + build["source_hash"] + '"',
    'OLD_ZIP = "68b7338a3bd3bc7fa3a3b997f72d649e59565e7f76a333380a8bac6212972058"': 'OLD_ZIP = "' + build["baseline_package_sha256"] + '"',
    'OLD_MANIFEST = "9a090f801163ca09c9df7af13f881335c09f01ed1c4f304431b225a84b1ca624"': 'OLD_MANIFEST = "' + build["baseline_manifest_sha256"] + '"',
    'OLD_SOURCE = "8232e27a082a5e904cf2e545950dbae85363b4064f4d9eac519e8ffa6aa8a4fc"': 'OLD_SOURCE = "4ac929a97d5617f154cd62217944472a10b4c38336f4c19403cb51fdcaedf182"',
    "QUALIFIED_147_OLD_LOAD_PROBE_PACKAGE_AND_PUBLISHER": "QUALIFIED_148_WINDOWS_R4_PACKAGE_AND_PUBLISHER",
    'state["worker_version"] == "1.1.23.146"': 'state["worker_version"] == "1.1.23.147"',
    "local-worker-client_windows_v1.1.23.147": "local-worker-client_windows_v1.1.23.148",
    "worker147-package-review-r1": "worker148-package-review-r1",
    "worker147-publication": "worker148-publication",
    "worker146-package-prepublication-147": "worker147-package-prepublication-148",
    "worker146-manifest-prepublication-147": "worker147-manifest-prepublication-148",
    "qf147-next": "qf148-next",
    "current146_preimage_drift": "current147_preimage_drift",
    "current146_generation_missing": "current147_generation_missing",
    "named147_already_exists": "named148_already_exists",
    "fixed_old_C_load_probe_engineering_successor_only": "fixed_windows_metadata_R4_engineering_successor_only",
    "conditional old-load-probe147": "conditional Windows-R4-148",
    '"known_P2_retained": "Cloud child-cleanup first cancellation identity; no false success observed"': '"prior_P2": "Cloud R4 source fixes retained; actual Windows scope still requires native evidence"',
}
for old, new in changes.items():
    assert old in text, old
    text = text.replace(old, new)
path = BASE / "publish_worker148_windows_core.py"
assert not path.exists()
compile(text, str(path), "exec")
with path.open("xb") as stream:
    stream.write(text.encode())
print(hashlib.sha256(path.read_bytes()).hexdigest())
