"""Real Ed25519 + actual Hub Intake, with only an ephemeral synthetic identity.

QF_HUB_SOURCE must point to the existing repository; no production API is called.
"""
import io
import json
import os
from pathlib import Path
import sys
import zipfile
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_windows_supply_core import CoreTests,synthetic_analysis_contract,put
import pack_new as P
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from executor.intake_v1 import Intake
    from producer.contract_v1 import validate_manifest, verify, identity_hash, ContractError
    case = CoreTests()
    case.setUp()
    try:
        job, result = case.make_result()
        synthetic_analysis_contract(case.root,result)
        put(case.root/'items'/job['item']/'result.json',result)
        key = Ed25519PrivateKey.generate()
        row = P.package(case.root, job["item"], job["param_id"], key)
        raw = Path(row["zip"]).read_bytes()
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            manifest = json.loads(z.read("manifest.json"))
        pub = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        validate_manifest(manifest)
        verify(manifest, pub)
        hub = Intake((case.root / "private-hub").resolve())
        hub.register("test-producer", pub, manifest, trusted_receipt_sha256="0"*64, receiver="Main")
        first, again = hub.package(raw), hub.package(raw)
        assert first["status"] == "VERIFIED" and again["duplicate"]
        assert first["receipt_id"] == again["receipt_id"]
        wrong = Ed25519PrivateKey.generate().public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        for candidate, public in ((manifest, wrong), (dict(manifest, signature="0"*128), pub)):
            try:
                verify(candidate, public)
            except ContractError:
                continue
            raise AssertionError("invalid_signature_accepted")
        report = {"suite": "synthetic_private_hub_real_ed25519", "tests": 5, "passed": 5,
                  "package_bytes": len(raw), "manifest_sha256": identity_hash(manifest),
                  "receipt_status": first["status"], "duplicate_same_receipt": True,
                  "production_effect": False, "windows_runtime_verified": False}
        print(json.dumps(report, sort_keys=True))
        return report
    finally:
        case.tearDown()


if __name__ == "__main__":
    main()
